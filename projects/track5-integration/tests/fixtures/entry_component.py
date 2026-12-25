"""Local integration fixture; no automation policy is implemented here."""

import json


def invoke(argv):
    print(json.dumps(argv, ensure_ascii=False))
    return 7
