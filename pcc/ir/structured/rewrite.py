"""Forward rewrites over a verified function, including every exit use.

Blocks, edges and parameters stay as they are. Definitions are visited in
layout order, where they precede their uses. Edge arguments are remapped once
every definition is known, because a loop passes a later value backwards.
"""

from collections.abc import Callable, Sequence
from dataclasses import replace

from pcc.ir.optimization.integer_fold_contract import (
    FOLD_CONSTANT, fold_llvm_integer_binary, fold_llvm_integer_compare,
)

from .effects import permits
from .model import COMPARISONS, Block, Edge, Function, Operation, WIDTHS, verify


# A rule sees already remapped operands. It may redirect the result to a
# preceding value, supply a replacement definition or decline with None.
Pattern = Callable[[Operation, Sequence[Operation]], int | Operation | None]


def rewrite(function: Function, pattern: Pattern) -> Function:
    verify(function)
    definitions: list[Operation] = []
    remap: list[int] = []
    # The new index of the first definition at or after each old index.
    starts: list[int] = []
    for source in function.operations:
        starts.append(len(definitions))
        op = replace(source, operands=tuple(remap[x] for x in source.operands))
        change = pattern(op, definitions) if permits("erase", op.opcode) else None
        if type(change) is int:
            if not 0 <= change < len(definitions) or definitions[change].dtype != op.dtype:
                raise ValueError("replacement requires a preceding value of the same type")
            remap.append(change)
            continue
        if change is not None:
            if (not isinstance(change, Operation) or change.dtype != op.dtype
                    or not permits("duplicate", change.opcode)):
                raise ValueError("replacement must preserve type and effects")
            op = change
        remap.append(len(definitions))
        definitions.append(op)
    starts.append(len(definitions))
    if function.blocks:
        result = Function(tuple(definitions), None, tuple(
            Block(
                starts[block.end],
                None if block.value is None else remap[block.value],
                tuple(
                    Edge(edge.target, tuple(remap[value] for value in edge.arguments))
                    for edge in block.edges
                ),
            )
            for block in function.blocks
        ))
    else:
        result = Function(tuple(definitions), remap[function.result])
    verify(result)
    return result


def identities(op: Operation, definitions: Sequence[Operation]) -> int | None:
    if op.opcode in ("add", "sub", "mul"):
        left, right = op.operands
        neutral = 1 if op.opcode == "mul" else 0
        if definitions[right].value == neutral:
            return left
        if op.opcode != "sub" and definitions[left].value == neutral:
            return right
    return None


def fold_constants(op: Operation, definitions: Sequence[Operation]) -> Operation | None:
    compares = op.opcode in COMPARISONS
    if not compares and op.opcode not in ("add", "sub", "mul"):
        return None
    left, right = (definitions[index].value for index in op.operands)
    if left is None or right is None:
        return None
    fold = fold_llvm_integer_compare if compares else fold_llvm_integer_binary
    status, bits = fold(op.opcode, WIDTHS[definitions[op.operands[0]].dtype], left, right)
    if status != FOLD_CONSTANT:
        raise ValueError(f"cannot fold {op.opcode} with status {status}")
    return Operation("const", op.dtype, value=int(bits))
