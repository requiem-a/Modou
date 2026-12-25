"""Run explicitly supplied project-local Modou components."""

import argparse
import importlib.util
from pathlib import Path
import sys

from .agentspec import (
    _invoke_cli, _resolve_cli_entrypoint, _validate_entrypoint, assemble,
)


ROLES = ("core", "cli", "blackboard", "gate")
PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_component(role, path):
    name = f"package._component_{role}"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    missing = object()
    previous = sys.modules.get(name, missing)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if previous is missing:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous
        raise
    return module


def main(argv=None):
    parser = argparse.ArgumentParser(prog="modou", allow_abbrev=False)
    for role in ROLES:
        parser.add_argument(f"--{role}", required=True, metavar="FILE.py")
    parser.add_argument("--entrypoint", required=True)
    parser.add_argument("args", nargs=argparse.REMAINDER)
    options = parser.parse_args(argv)
    try:
        _validate_entrypoint(options.entrypoint)
    except ValueError as error:
        parser.error(str(error))
    paths = {}
    for role in ROLES:
        candidate = PROJECT_ROOT / getattr(options, role)
        if ".." in candidate.parts or not candidate.is_relative_to(PROJECT_ROOT):
            parser.error(f"{role} component must be inside the project")
        try:
            path = candidate.resolve(True)
        except FileNotFoundError:
            parser.error(f"{role} component is not an existing .py file")
        except (OSError, RuntimeError, ValueError):
            parser.error(f"{role} component path cannot be resolved")
        if not path.is_relative_to(PROJECT_ROOT):
            parser.error(f"{role} component must be inside the project")
        if path.suffix != ".py":
            parser.error(f"{role} component is not an existing .py file")
        try:
            is_file = path.is_file()
        except OSError:
            parser.error(f"{role} component file cannot be checked")
        if not is_file:
            parser.error(f"{role} component is not an existing .py file")
        paths[role] = path
    missing = object()
    previous = {f"package._component_{role}": sys.modules.get(
        f"package._component_{role}", missing) for role in ROLES}
    try:
        components = assemble(**{role: _load_component(role, path)
                                 for role, path in paths.items()})
        try:
            command = _resolve_cli_entrypoint(components.cli, options.entrypoint)
        except ValueError as error:
            parser.error(str(error))
    except BaseException:
        # Restore only this assembly's four registrations, preserving None.
        for name, module in previous.items():
            if module is missing:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = module
        raise
    args = options.args[1:] if options.args[:1] == ["--"] else options.args
    return _invoke_cli(command, args)


if __name__ == "__main__":
    raise SystemExit(main())
