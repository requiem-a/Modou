"""Reject repeated resolution to expose inconsistent CLI dispatch."""

import json

lookups = 0
calls = []


def __getattr__(name):
    if name != "invoke":
        raise AttributeError(name)
    global lookups
    lookups += 1
    if lookups != 1:
        raise RuntimeError("entrypoint resolved more than once")

    def command(argv):
        calls.append(list(argv))
        print(json.dumps({"lookups": lookups, "args": argv}))
        argv.append("worker-local")
        return 7

    return command
