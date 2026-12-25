#!/usr/bin/env python3
"""Ziro programming-task loop supervisor.

Runs N isolated Codex tracks (Responses API via the ziro profile, reasoning
high) on real, non-sensitive programming projects. Each track relays round
after round in the same Codex session (stable prefix -> prompt cache).

Stop rules (user spec, 2026-12-16):
- 401/402/403 anywhere: global stop, no retry, wait for user.
- 429: reduce concurrency, back off.
- 502/503 across >=3 tracks within 5 minutes: global stop, no restart.
- A stuck track (round timeout) is killed and relayed; others keep going.

The API key never appears here: inject_keys.py puts a surrogate in
CODEX_ZIRO_API_KEY and the egress layer swaps in the real key.
"""
import json
import os

SITE_NAME = os.environ.get("SITE_NAME", "ziro")
SITE_MODEL = os.environ.get("SITE_MODEL", "gpt-6.1-sol")
SITE_BASE_URL = os.environ.get("SITE_BASE_URL", "https://ziro.bot.cd/v1")
SITE_ENV_KEY = os.environ.get("SITE_ENV_KEY", "CODEX_ZIRO_API_KEY")
TRACK_MODELS = dict(kv.split("=", 1) for kv in os.environ.get("TRACK_MODELS", "").split(",") if "=" in kv)
TRACK_EFFORTS = dict(kv.split("=", 1) for kv in os.environ.get("TRACK_EFFORTS", "").split(",") if "=" in kv)
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PROJECTS = ROOT / "projects"
LOGS = ROOT / "logs"
STATE = ROOT / "state"
CODEX = Path.home() / "workspace/codex-runner/codex-cli/bin/codex"
ROUND_TIMEOUT = 20 * 60          # kill a stuck round, relay the track
ROUND_PAUSE = 5                  # seconds between rounds on a track
ERROR_WINDOW = 5 * 60
GATEWAY_TRACK_LIMIT = 3          # distinct tracks w/ 502/503 in window -> stop

COORDINATOR = "track0-coordinator"
# 2026-12-20 青木指令: sol 主智能体监控/验收/commit; track1/7 已 READY 真冻结,
# track3 S1-BLOCKED 等集成, 均移出轮换腾并发给主智能体。ACTIVE_TRACKS 可覆盖。
DEFAULT_ACTIVE = [COORDINATOR, "track2-cli-enforce", "track4-blackboard-gate",
                  "track5-integration", "track6-demo", "track8-docs"]
TRACKS = [t for t in os.environ.get("ACTIVE_TRACKS", "").split(",") if t] or DEFAULT_ACTIVE

# Stable prefix: identical every round on every track (cache-friendly).
PREFIX = """你是二级会话（worker agent），正在开发一套所有 coding agent 通用的多级协作规范与代码约束工具。先读 CONTRACT.md（共享契约，接口不许擅自改）、AUTOMATION.md（全自动化流程，项目最重点）、DECISIONS.md（主会话契约裁决，S1 冻结清单）、SPEC.md（你这轨的职责）和 PROGRESS.md（进度）。重点排序：全自动化流程 > 多级机制 > 规范约束；你做的每个模块都要服务于触发→授权→建票→分派→执行→验证→交付→跟进的无人值守闭环。

会话体系：主会话负责拆解分派验收；一级-<领域> 负责领域内拆分与质量；二级-<领域>-<序号> 只做原子任务。你是二级，只做 SPEC.md 范围内的事，不越界改其他轨的接口；契约有问题记到 PROGRESS.md 的「契约疑问」里，不要自行改 CONTRACT.md。

硬性约束：
- 只在当前项目目录内活动，不读不写目录外任何文件。
- 每一步都必须调用工具（读文件/写文件/跑命令），禁止纯聊天回复。
- 工具率硬要求：禁止过程叙述和计划宣讲（不要输出「我先…然后…」这类文本），
  每条回复必须以工具调用为主体；能并行的读/查合并到一次调用里批量执行；
  文档只读 PROGRESS.md 和本轮要改的文件，不要每轮重读全部契约；
  轮末总结只许一句话。
- 文件写紧凑，单次输出控制在 1.8–2.5K token；一轮只推进一小步。
- 每完成一小步，跑本地测试验证（python3 -m unittest discover -s tests 或等价命令），把进度、测试结果和下一步记到 PROGRESS.md。
- 只用 Python 标准库，不装依赖、不联网下载、不发布、不删文件、不碰任何密钥凭据。
- 能用代码约束的绝不只写提示词：每条规范都要有对应的校验代码和正反例测试。
- 这是真实编程任务：写能用的代码、补真实测试、修真实 bug。不要重复已经做过的工作；PROGRESS.md 里做完的不要重做。
- 青木 2026-12-21 指令：垃圾测试不要了。禁止新增边界/微观/静态检查类测试，禁止为凑测试数写测试；已有测试不删但不再扩。只允许：新功能的关键正反例各一、验收谓词对应的测试、真实失败的回归测试。每轮必须推进阶段交付物（功能/集成/演示/文档成稿）。主体完成就写交付摘要并标 READY 停下等验收。

本轮任务：读 PROGRESS.md 确定下一步，推进一小步，跑测试验证，更新 PROGRESS.md，然后用一句话汇报本轮做了什么、测试是否通过。
"""

CLOSEOUT_PREFIX = PREFIX + """
【S1 收口硬约束，最高优先级】你只做 DECISIONS.md 裁决 9-12 中与你这轨相关的收口清单：实现+正反例测试全绿 -> PROGRESS.md 写 S1 交付摘要 -> 顶部标 S1-READY。禁止新增功能、禁止补清单外边界测试、禁止推进新的微观小步。清单已完成就只标 READY 并一句话汇报。
"""

COORDINATOR_PREFIX = """你是 Modou 项目的主智能体（主会话，gpt-6.1-sol），青木 2026-12-20 指令：你监控各轨进度、自己验收、验收完成直接提交代码（git commit，推送不急、不要 push）。Muse 会在你每轮停下后记录你完成了什么。

每轮必做（工具调用为主，禁止过程叙述，轮末一句话）。注意：运行环境约每15分钟回收进程，轮次可能中途被杀，所以先落盘后深挖——第0步：若 STATUS.md 已有验收通过但 HEAD 未含该 commit，先立刻 git add 该轨+coordinator 并 commit，再做其他事。验收跑定向测试即可，全量测试只在标 READY 前跑一次且写明耗时。
1. 读 coordinator/STATUS.md、coordinator/ROUNDS.md 末尾、DECISIONS.md 裁决 9-12、PLAN.md 阶段定义；批量读各轨 projects/*/PROGRESS.md 顶部；git status --porcelain 与 git log --oneline -5。
2. 验收优先：track2 按裁决10/11/12、track4 按裁决9 逐项核对实现与正反例测试，亲自跑该轨测试（python3 -m unittest discover -s projects/<轨>/tests 或该轨等价命令）。验收结论写 coordinator/STATUS.md（逐项 通过/缺失+证据：测试数、文件:行）。
3. 验收通过的轨：确认其 PROGRESS.md 顶部有 S1-READY（没有就由你在顶部补标并注明主智能体验收+日期），git add 该轨目录与 coordinator/，git commit -m "stage(<轨>): S1 验收通过 <测试数> tests" 。只 commit 不 push。绝不提交 logs/ state/ .codex-home/ .session-started/ 密钥/残留临时目录；git add 只加明确路径，禁止 git add -A。
4. 验收不通过：把缺失项以【主智能体指令 <日期>】追加到该轨 AUTOMATION.md 末尾，写清只做哪几项、禁止新增功能与清单外边界测试；已追加过相同指令不重复追加。
5. 推进监控：哪轨 PROGRESS 长时间不变或在磨微观小步，同样追加硬指令纠偏；track1/track7 已 READY 冻结、track3 等集成，不要给它们派新活。track5/6/8 按 S2 集成/S3 演示/文档成稿推进，阶段产物完成同样验收+commit。
6. 更新 coordinator/STATUS.md：当前阶段、每轨状态一行、本轮验收与 commit 号、下轮第一件事。不要改 CONTRACT.md，不要改各轨代码（你只验收、指令、提交；代码由各轨写）。
硬约束：只在本仓库内活动；不联网下载、不装依赖、不删文件、不碰密钥；一轮只完成一个验收或一次纠偏，宁可小步可验证。
本轮任务：按上面顺序执行，验收或纠偏一件事，更新 STATUS.md，一句话汇报本轮验收了什么、commit 号或指令给了谁。
"""

# 2026-12-21 审计修复: 通用 PREFIX 的「只在当前目录活动/不删文件/已有测试不删」
# 与 track5/9/11/12 的 SPEC 直接冲突, 四轨因此长期 BLOCKED 只做 fixture/本地工具。
# 以下 per-track 例外覆盖 PREFIX 的冲突条款(冲突时以本节为准), 其余硬约束不变。
_CROSS_READ = """
【本轨例外授权, 覆盖上文「只在当前项目目录内活动、不读目录外文件」】
你可以只读访问兄弟轨目录(../../projects/track*/ 的公开源码、模板、SPEC/PROGRESS),
把真实文件复制进本轨目录装配/实测, 并在临时目录或新项目目录里运行安装与 check/report。
禁止修改兄弟轨任何文件; 接口冲突记 PROGRESS.md 契约疑问。禁止再用 fixture 代替真实装配证据。
"""
TRACK_OVERRIDES = {
    "track5-integration": _CROSS_READ + "本轮: 加载 track1/2/4 真实模块做最小跨模块闭环, 留真实证据。\n",
    "track9-package": _CROSS_READ + "本轮: 从 track1/2/3/4 真实源码构建分发包, 在新目录跑安装后 init/check/report 闭环。\n",
    "track11-adapters-verify": _CROSS_READ + "本轮: 实测 track3 真实 install.py 四入口(安装/幂等/dry-run/安装后 check), 问题清单交主智能体。\n",
    "track3-adapters": _CROSS_READ + "本轮: 只读 track2 CLI 与 track9 分发包, 接通 spec/CLI 分发与安装后 check, 补齐后标 S1-READY。\n",
    "track10-bootstrap": """
【本轨例外授权, 覆盖上文目录限制】你可以只读各轨 PROGRESS.md, 并在本仓库根目录
../../.agent/ 建立/更新 Modou 自举实例(会话登记、任务卡、黑板); 禁止修改兄弟轨代码。
""",
    "track12-e2e-tests": """
【本轨例外授权, 覆盖上文「只在当前目录活动/不删文件/已有测试不删」】
青木 2026-12-21 指令你专职清理多余测试: 你可以进入其他轨的 tests/ 删除/精简
边界微观、静态文本检查、重复覆盖、凑数类测试; 保留每功能关键正反例、验收谓词测试、
真实失败回归、核心状态机/哈希链测试。一轮只清一轨: 记录删前/删后测试数与耗时、
删除理由分类到本轨 PROGRESS.md, 删后跑该轨剩余测试全绿; 禁止改各轨功能代码,
禁止新增任何测试。目标总测试数砍到三成以内。
""",
}
# 已 READY 的轨真冻结: 不再微观打磨/补边界(2026-12-21 青木: 垃圾测试不要了)
_FROZEN_READY = {"track1-spec-core", "track2-cli-enforce", "track4-blackboard-gate",
                 "track7-control-plane", "track8-docs", "track13-release"}
_FREEZE_NOTE = """
【本轨已 READY, 真冻结】除主智能体在 AUTOMATION.md 末尾追加的明确指令外,
禁止新增功能/测试/微观打磨; 本轮只核对 PROGRESS.md 交付摘要准确, 一句话汇报等待验收/集成。
"""
_COORDINATOR_UPDATE = """
【2026-12-21 编成更新, 覆盖上文过时条款】现为 14 轨。track1/2/4/7/8 已 S1-READY、
track13 已 READY, 真冻结不派新活; 验收队列优先 track7、track13, 然后 track9 真实装配、
track5 S2、track11 四入口实测、track12 逐轨删测证据、track10 自举。
track5/9/11 已获跨轨只读授权、track12 已获跨轨删测授权(见 supervisor TRACK_OVERRIDES),
不要再以目录限制为由退回; 无变化的阻塞轨不要重复复验, 轮换到队列下一项。
"""

def prompt_for(track):
    if track == COORDINATOR:
        return COORDINATOR_PREFIX + _COORDINATOR_UPDATE
    prompt = CLOSEOUT_PREFIX if track in ("track2-cli-enforce", "track4-blackboard-gate") else PREFIX
    if track in TRACK_OVERRIDES:
        prompt += TRACK_OVERRIDES[track]
    if track in _FROZEN_READY:
        prompt += _FREEZE_NOTE
    return prompt

def record_coordinator_round(round_no, result):
    """Muse 机制: 主智能体每轮停下后记录完成了什么。"""
    try:
        head = subprocess.run(["git", "log", "--oneline", "-1"], cwd=ROOT,
                              capture_output=True, text=True, timeout=10).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT,
                               capture_output=True, text=True, timeout=10).stdout
        ready = []
        for proj in sorted(PROJECTS.iterdir()):
            pf = proj / "PROGRESS.md"
            if pf.exists() and "S1-READY" in pf.read_text(errors="replace")[:500]:
                ready.append(proj.name)
        status_head = ""
        sf = ROOT / "coordinator" / "STATUS.md"
        if sf.exists():
            status_head = " / ".join(sf.read_text(errors="replace").splitlines()[1:4])
        with open(ROOT / "coordinator" / "ROUNDS.md", "a") as f:
            f.write(f"- {time.strftime('%F %T')} round {round_no} -> {result}; HEAD {head}; "
                    f"未提交 {len(dirty.splitlines())} 项; S1-READY {ready}; STATUS: {status_head}\n")
    except Exception as e:
        log(f"coordinator round record error {e!r}")


stop_event = threading.Event()
stop_reason = []
state_lock = threading.Lock()
gateway_errors = []              # (ts, track)
import os
concurrency_limit = [max(1, min(len(TRACKS), int(os.environ.get('INITIAL_CONCURRENCY', len(TRACKS)))))]
concurrency_ceiling = concurrency_limit[0]
last_rate_at = [0.0]  # last 429; limit steps back up after a quiet window
active_sem = threading.Semaphore(len(TRACKS))
stats = {t: {"rounds": 0, "ok": 0, "fail": 0, "last": None, "tokens": 0} for t in TRACKS}


def log(msg):
    line = f"[{time.strftime('%F %T')}] {msg}"
    print(line, flush=True)
    with open(LOGS / "supervisor.log", "a") as f:
        f.write(line + "\n")


def save_state():
    with state_lock:
        data = {
            "updated": time.strftime("%F %T"),
            "stopped": stop_event.is_set(),
            "stop_reason": stop_reason[0] if stop_reason else None,
            "concurrency_limit": concurrency_limit[0],
            "tracks": stats,
        }
    tmp = STATE / f"state.json.{threading.get_ident()}.tmp"
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    tmp.replace(STATE / "state.json")


def global_stop(reason):
    if not stop_event.is_set():
        stop_reason.append(reason)
        log(f"GLOBAL STOP: {reason}")
        (STATE / "STOPPED").write_text(f"{time.strftime('%F %T')} {reason}\n")
    stop_event.set()
    save_state()


def classify(output):
    """Return 'fatal'|'rate'|'gateway'|None. Error codes need error context
    on the same line, so file:line refs, hashes and token counts in normal
    tool output never trigger a stop."""
    # Only Codex's own ERROR: lines count; tool output (diffs, code being
    # written about error codes) must never trigger a stop.
    output = "\n".join(l for l in output.splitlines() if l.startswith("ERROR:"))
    ctx = r"(?:http|status|error|failed|unauthorized|forbidden)"
    code = r"(?<![0-9A-Za-z,:])({})(?![0-9A-Za-z,:])"
    def hit(codes):
        pat = ctx + r"[^\n]{0,60}" + code.format(codes) + r"|" + code.format(codes) + r"[^\n]{0,60}" + ctx
        return re.search(pat, output, re.I)
    if hit("401|402|403") or re.search(
            r"invalid api key|insufficient|quota.*(exhaust|exceed)|MODEL_LEVEL_REQUIRED", output, re.I):
        return "fatal"
    if hit("429") or re.search(r"rate.?limit|too many requests", output, re.I):
        return "rate"
    if hit("502|503") or re.search(
            r"bad gateway|service unavailable|no available server", output, re.I):
        return "gateway"
    return None


def on_gateway(track):
    now = time.time()
    with state_lock:
        gateway_errors.append((now, track))
        recent = [(ts, t) for ts, t in gateway_errors if now - ts <= ERROR_WINDOW]
        gateway_errors[:] = recent
        tracks = {t for _, t in recent}
    log(f"{track}: gateway error; {len(tracks)} track(s) failing in 5min window")
    if len(tracks) >= GATEWAY_TRACK_LIMIT:
        global_stop(f"502/503 across {len(tracks)} tracks within 5 minutes")


def on_rate(track):
    with state_lock:
        last_rate_at[0] = time.time()
        if concurrency_limit[0] > 1:
            concurrency_limit[0] -= 1
            log(f"{track}: 429, concurrency limit -> {concurrency_limit[0]}")
    save_state()


def maybe_raise_concurrency():
    """Step the limit back toward the ceiling after 10 quiet minutes."""
    with state_lock:
        if concurrency_limit[0] >= concurrency_ceiling:
            return
        if time.time() - last_rate_at[0] < 600:
            return
        concurrency_limit[0] += 1
        last_rate_at[0] = time.time()  # next step needs its own quiet window
        log(f"no 429 for 10min, concurrency limit -> {concurrency_limit[0]}")
    save_state()


def write_track_config(home, track):
    """Rewrite the generated Codex config from the selected site every round.

    Track homes persist across site switches. Writing only when config.toml is
    absent leaves the previous provider/model/env_key in place, so changing
    SITE_* alone would silently keep calling the old site.
    """
    cfg = home / "config.toml"
    tmp = home / f"config.toml.{threading.get_ident()}.tmp"
    tmp.write_text(
        'sandbox_mode = "workspace-write"\n'
        f'model = "{TRACK_MODELS.get(track, SITE_MODEL)}"\n'
        f'model_provider = "{SITE_NAME}"\n'
        f'model_reasoning_effort = "{TRACK_EFFORTS.get(track, "high")}"\n\n'
        f"[model_providers.{SITE_NAME}]\n"
        f'name = "{SITE_NAME}"\n'
        f'base_url = "{SITE_BASE_URL}"\n'
        f'env_key = "{SITE_ENV_KEY}"\n'
        'wire_api = "responses"\n'
        "requires_openai_auth = false\n"
    )
    if track == COORDINATOR:
        # workspace-write 默认保护 .git, 主智能体要自己 commit 需显式放行
        with open(tmp, "a") as f:
            f.write(f'\n[sandbox_workspace_write]\nwritable_roots = ["{ROOT}/.git"]\n')
    tmp.replace(cfg)


def run_round(track, round_no):
    if track == COORDINATOR:
        proj = ROOT
        home = ROOT / "coordinator" / ".codex-home"
    else:
        proj = PROJECTS / track
        home = proj / ".codex-home"
    home.mkdir(exist_ok=True)
    write_track_config(home, track)
    env = dict(os.environ)
    env["CODEX_HOME"] = str(home)
    started_marker = (ROOT / "coordinator" / ".session-started") if track == COORDINATOR else proj / ".session-started"
    if track == COORDINATOR:
        # 主智能体每轮新会话: 靠 STATUS/ROUNDS 落盘续接, 避免长会话上下文拖慢轮次被15分钟回收打断
        cmd = [str(CODEX), "exec", "--sandbox", "workspace-write", "--skip-git-repo-check", "-C", str(proj), "-"]
    elif started_marker.exists():
        cmd = [str(CODEX), "exec", "resume", "--last", "--skip-git-repo-check", "-c", 'sandbox_mode="workspace-write"', "-"]
    else:
        cmd = [str(CODEX), "exec", "--sandbox", "workspace-write", "--skip-git-repo-check", "-C", str(proj), "-"]
    logfile = LOGS / f"{track}-r{round_no}.log"
    try:
        with open(logfile, "w") as lf:
            proc = subprocess.Popen(
                cmd, cwd=proj, env=env, stdin=subprocess.PIPE,
                stdout=lf, stderr=subprocess.STDOUT, start_new_session=True,
            )
            try:
                proc.communicate(prompt_for(track).encode(), timeout=ROUND_TIMEOUT)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                log(f"{track} round {round_no}: timeout, killed, relaying")
                return "timeout"
    except Exception as e:  # spawn failure etc.
        log(f"{track} round {round_no}: spawn error {e!r}")
        return "fail"
    output = logfile.read_text(errors="replace")[-20000:]
    kind = classify(output)
    if proc.returncode == 0 and kind is None:
        started_marker.touch()
        m = re.findall(r"tokens used[:\s]*([\d,]+)", output, re.I)
        with state_lock:
            stats[track]["ok"] += 1
            if m:
                stats[track]["tokens"] += int(m[-1].replace(",", ""))
        return "ok"
    if kind == "fatal":
        global_stop(f"{track} round {round_no}: 401/402/403-class error, see {logfile.name}")
        return "fatal"
    if kind == "rate":
        on_rate(track)
        return "rate"
    if kind == "gateway":
        on_gateway(track)
        return "gateway"
    log(f"{track} round {round_no}: exit {proc.returncode}, relaying")
    return "fail"


def track_loop(track):
    round_no = stats[track]["rounds"]
    while not stop_event.is_set():
        # respect (possibly reduced) concurrency limit
        while not stop_event.is_set():
            with state_lock:
                limit = concurrency_limit[0]
            running = sum(1 for t in TRACKS if stats[t].get("running"))
            if running < limit or stats[track].get("running"):
                break
            time.sleep(10)
        round_no += 1
        with state_lock:
            stats[track]["rounds"] = round_no
            stats[track]["running"] = True
            stats[track]["last"] = time.strftime("%F %T")
        try:
            save_state()
        except Exception as e:
            log(f"{track}: save_state error {e!r}")
        log(f"{track} round {round_no} start")
        result = run_round(track, round_no)
        with state_lock:
            stats[track]["running"] = False
            if result not in ("ok",):
                stats[track]["fail"] += 1
        save_state()
        log(f"{track} round {round_no} -> {result}")
        if track == COORDINATOR:
            record_coordinator_round(round_no, result)
        if result == "rate":
            time.sleep(90)
        elif result == "gateway":
            time.sleep(60)
        elif result in ("fail", "timeout"):
            time.sleep(30)
        else:
            time.sleep(ROUND_PAUSE)
    log(f"{track} loop exited")


def main():
    if (STATE / "STOPPED").exists():
        print("STOPPED flag present; remove state/STOPPED only on user instruction.")
        return 1
    if SITE_ENV_KEY not in os.environ:
        print(f"{SITE_ENV_KEY} not set; launch via inject_keys.py --providers {SITE_NAME}")
        return 1
    log(f"supervisor start: {len(TRACKS)} tracks {TRACKS}")
    threads = [threading.Thread(target=track_loop, args=(t,), daemon=True) for t in TRACKS]
    for th in threads:
        th.start()
    try:
        while not stop_event.is_set():
            time.sleep(30)
            maybe_raise_concurrency()
            save_state()
    except KeyboardInterrupt:
        global_stop("interrupted by operator")
    # give running rounds a moment; daemon threads die with process
    log("supervisor exiting")
    save_state()
    return 0


if __name__ == "__main__":
    sys.exit(main())
