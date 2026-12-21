"""Use sites are (user, operand position). None identifies the return."""

from .model import Function, verify


def uses(function: Function) -> tuple[tuple[tuple[int | None, int], ...], ...]:
    verify(function)
    sites = [[] for _ in function.operations]
    for user, op in enumerate(function.operations):
        for position, operand in enumerate(op.operands):
            sites[operand].append((user, position))
    sites[function.result].append((None, 0))
    return tuple(tuple(group) for group in sites)
