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

TRACKS = sorted(p.name for p in PROJECTS.iterdir() if p.is_dir())

# Stable prefix: identical every round on every track (cache-friendly).
PREFIX = """你是二级会话（worker agent），正在开发一套所有 coding agent 通用的多级协作规范与代码约束工具。先读 CONTRACT.md（共享契约，接口不许擅自改）、AUTOMATION.md（全自动化流程，项目最重点）、SPEC.md（你这轨的职责）和 PROGRESS.md（进度）。重点排序：全自动化流程 > 多级机制 > 规范约束；你做的每个模块都要服务于触发→授权→建票→分派→执行→验证→交付→跟进的无人值守闭环。

会话体系：主会话负责拆解分派验收；一级-<领域> 负责领域内拆分与质量；二级-<领域>-<序号> 只做原子任务。你是二级，只做 SPEC.md 范围内的事，不越界改其他轨的接口；契约有问题记到 PROGRESS.md 的「契约疑问」里，不要自行改 CONTRACT.md。

硬性约束：
- 只在当前项目目录内活动，不读不写目录外任何文件。
- 每一步都必须调用工具（读文件/写文件/跑命令），禁止纯聊天回复。
- 文件写紧凑，单次输出控制在 1.8–2.5K token；一轮只推进一小步。
- 每完成一小步，跑本地测试验证（python3 -m unittest discover -s tests 或等价命令），把进度、测试结果和下一步记到 PROGRESS.md。
- 只用 Python 标准库，不装依赖、不联网下载、不发布、不删文件、不碰任何密钥凭据。
- 能用代码约束的绝不只写提示词：每条规范都要有对应的校验代码和正反例测试。
- 这是真实编程任务：写能用的代码、补真实测试、修真实 bug。不要重复已经做过的工作；PROGRESS.md 里做完的不要重做。
- 主体完成后继续深化：补边界测试、完善文档与示例、加 SPEC.md 里的深化方向，一次一小步。

本轮任务：读 PROGRESS.md 确定下一步，推进一小步，跑测试验证，更新 PROGRESS.md，然后用一句话汇报本轮做了什么、测试是否通过。
"""

stop_event = threading.Event()
stop_reason = []
state_lock = threading.Lock()
gateway_errors = []              # (ts, track)
concurrency_limit = [len(TRACKS)]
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
    """Return 'fatal'|'rate'|'gateway'|None from a round's output."""
    if re.search(r"(?<![\d,])(401|402|403)(?![\d,])|invalid api key|insufficient|quota.*(exhaust|exceed)|MODEL_LEVEL_REQUIRED", output, re.I):
        return "fatal"
    if re.search(r"\b429\b|rate.?limit|too many requests|concurrency", output, re.I):
        return "rate"
    if re.search(r"\b(502|503)\b|bad gateway|service unavailable|no available server", output, re.I):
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
        if concurrency_limit[0] > 1:
            concurrency_limit[0] -= 1
            log(f"{track}: 429, concurrency limit -> {concurrency_limit[0]}")
    save_state()


def run_round(track, round_no):
    proj = PROJECTS / track
    home = proj / ".codex-home"
    home.mkdir(exist_ok=True)
    cfg = home / "config.toml"
    if not cfg.exists():
        cfg.write_text(
            'model = "gpt-6.1-sol"\n'
            'model_provider = "ziro"\n'
            'model_reasoning_effort = "high"\n\n'
            "[model_providers.ziro]\n"
            'name = "ziro"\n'
            'base_url = "https://ziro.bot.cd/v1"\n'
            'env_key = "CODEX_ZIRO_API_KEY"\n'
            'wire_api = "responses"\n'
            "requires_openai_auth = false\n"
        )
    env = dict(os.environ)
    env["CODEX_HOME"] = str(home)
    started_marker = proj / ".session-started"
    if started_marker.exists():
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
                proc.communicate(PREFIX.encode(), timeout=ROUND_TIMEOUT)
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
    if "CODEX_ZIRO_API_KEY" not in os.environ:
        print("CODEX_ZIRO_API_KEY not set; launch via inject_keys.py --providers ziro")
        return 1
    log(f"supervisor start: {len(TRACKS)} tracks {TRACKS}")
    threads = [threading.Thread(target=track_loop, args=(t,), daemon=True) for t in TRACKS]
    for th in threads:
        th.start()
    try:
        while not stop_event.is_set():
            time.sleep(30)
            save_state()
    except KeyboardInterrupt:
        global_stop("interrupted by operator")
    # give running rounds a moment; daemon threads die with process
    log("supervisor exiting")
    save_state()
    return 0


if __name__ == "__main__":
    sys.exit(main())
