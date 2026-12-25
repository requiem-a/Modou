"""Fixture-only verification predicate over actual subprocess evidence."""

CHECKS = []


def verify(task, evidence):
    predicate = task["acceptance"][0]
    allowed = (evidence["cmd"] == predicate["cmd"]
               and evidence["exit"] == predicate["expect_exit"])
    CHECKS.append(allowed)
    return allowed
