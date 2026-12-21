"""Forward rewrites over a verified SSA sequence, including every return use."""

from collections.abc import Callable, Sequence
from dataclasses import replace

from pcc.ir.optimization.integer_fold_contract import FOLD_CONSTANT, fold_llvm_integer_binary

from .effects import permits
from .model import Function, Operation, WIDTHS, verify


# A rule sees already remapped operands. It may redirect the result to a
# preceding value, supply a replacement definition or decline with None.
Pattern = Callable[[Operation, Sequence[Operation]], int | Operation | None]


def rewrite(function: Function, pattern: Pattern) -> Function:
    verify(function)
    definitions: list[Operation] = []
    remap: list[int] = []
    for source in function.operations:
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
    if op.opcode not in ("add", "sub", "mul"):
        return None
    left, right = (definitions[index].value for index in op.operands)
    if left is None or right is None:
        return None
    status, bits = fold_llvm_integer_binary(op.opcode, WIDTHS[op.dtype], left, right)
    if status != FOLD_CONSTANT:
        raise ValueError(f"cannot fold {op.opcode} with status {status}")
    return Operation("const", op.dtype, value=bits)
