"""Use sites are (user, operand position).

A user is an operation index. The exit of block ``b`` is ``~b``. Its operands
are the tested or returned value followed by the arguments of each edge. The
return of a function without explicit blocks is None.
"""

from .model import Function, verify


def uses(function: Function) -> tuple[tuple[tuple[int | None, int], ...], ...]:
    verify(function)
    sites = [[] for _ in function.operations]
    for user, op in enumerate(function.operations):
        for position, operand in enumerate(op.operands):
            sites[operand].append((user, position))
    for index, block in enumerate(function.body()):
        user = ~index if function.blocks else None
        for position, operand in enumerate(block.operands()):
            sites[operand].append((user, position))
    return tuple(tuple(group) for group in sites)
