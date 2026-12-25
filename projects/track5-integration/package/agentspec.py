"""Stable integration entry point for the four Modou modules."""

from dataclasses import dataclass
from types import ModuleType


@dataclass(frozen=True)
class Components:
    """Named module references assembled for a Modou installation."""

    core: ModuleType
    cli: ModuleType
    blackboard: ModuleType
    gate: ModuleType


def assemble(*, core: ModuleType, cli: ModuleType, blackboard: ModuleType, gate: ModuleType) -> Components:
    """Keep the four public modules together without copying their APIs."""
    values = {"core": core, "cli": cli, "blackboard": blackboard, "gate": gate}
    invalid = [name for name, value in values.items() if not isinstance(value, ModuleType)]
    if invalid:
        raise TypeError(f"components must be modules: {', '.join(invalid)}")
    return Components(**values)


def _validate_entrypoint(entrypoint: str) -> None:
    """Validate the entry name before importing executable components."""
    if (not isinstance(entrypoint, str) or not entrypoint.isidentifier()
            or entrypoint.startswith("_")):
        raise ValueError("entrypoint must name a public CLI callable")


def _resolve_cli_entrypoint(cli: ModuleType, entrypoint: str):
    """Check configuration without executing the selected command."""
    _validate_entrypoint(entrypoint)
    command = getattr(cli, entrypoint, None)
    if not callable(command):
        raise ValueError(f"CLI entrypoint is not callable: {entrypoint}")
    return command


def _invoke_cli(command, argv: list[str]) -> int:
    """Execute the already resolved command with isolated arguments."""
    if not isinstance(argv, list) or any(not isinstance(arg, str) for arg in argv):
        raise TypeError("argv must be a list of strings")
    result = command(list(argv))
    if type(result) is not int:
        raise TypeError("CLI entrypoint must return an integer exit code")
    return result


def dispatch_cli(components: Components, argv: list[str], *, entrypoint: str) -> int:
    """Call an explicitly selected CLI entry with a copy of its arguments.

    The selected callable accepts one argument list and returns an integer exit
    code. Its name is supplied by the integrator, not inferred from sibling APIs.
    """
    if not isinstance(components, Components):
        raise TypeError("components must be assembled Components")
    command = _resolve_cli_entrypoint(components.cli, entrypoint)
    return _invoke_cli(command, argv)
