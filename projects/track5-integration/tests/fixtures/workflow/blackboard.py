"""In-memory call trace; not a persisted blackboard event/hash implementation."""

TRACE = []


def record(stage, task=None):
    TRACE.append({"stage": stage, "task": None if task is None else task["id"]})
