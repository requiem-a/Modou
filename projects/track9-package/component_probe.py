"""Exercise the installed real core, gate and blackboard using CLI evidence."""

from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import agentspec
import agentspec_core
import blackboard
import gate


def probe(evidence_path):
    root = Path.cwd()
    runtime = Path(__file__).resolve().parent
    modules = {module.__name__: str(Path(module.__file__).resolve())
               for module in (agentspec, agentspec_core, blackboard, gate)}
    if any(Path(path).parent != runtime for path in modules.values()):
        raise ValueError("component loaded outside the installed distribution")
    if gate.validate_event is not blackboard.validate_event:
        raise ValueError("gate must resolve the installed public blackboard module")
    sessions = json.loads((root / ".agent/sessions.json").read_text(encoding="utf-8"))
    for name in sessions["sessions"]:
        agentspec_core.validate_session_name(name)
    evidence = json.loads(Path(evidence_path).read_text(encoding="utf-8"))
    agentspec_core.validate_passing_test_evidence(evidence["cmd"], evidence["exit"])
    result = gate.check_evidence(
        [{"cmd": evidence["cmd"], "expect_exit": 0,
          "expect_contains": "session_count"}], [evidence])
    if not result["passed"]:
        raise ValueError("real gate rejected CLI check evidence: " + json.dumps(result))
    log = root / ".agent/blackboard.jsonl"
    blackboard.append_event(log, {
        "ts": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "session": "主会话", "type": "note", "task": None,
        "msg": "Modou real distribution: core and gate accepted CLI check evidence"})
    events = blackboard.read_events(log)
    gate.validate_event(events[-1])
    return {"modules": modules, "core_checked_sessions": len(sessions["sessions"]),
            "gate": result, "gate_uses_installed_blackboard": True,
            "blackboard_event_count": len(events)}


if __name__ == "__main__":
    try:
        print(json.dumps(probe(sys.argv[1]), ensure_ascii=False))
    except (OSError, ValueError, KeyError, IndexError) as error:
        print("component verification refused: " + str(error), file=sys.stderr)
        raise SystemExit(2)
