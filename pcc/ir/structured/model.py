"""A straight-line function with one fixed-width integer result per operation.

An SSA value is its defining operation's index within this function. An edit
publishes a new function. Clients rebuild use sites for the new indices.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Schema:
    arity: int
    same_type: bool = False
    literal: bool = False
    effects: frozenset[str] | None = None


WIDTHS = {"i8": 8, "i16": 16, "i32": 32, "i64": 64}
_BINARY = Schema(2, same_type=True, effects=frozenset())
SCHEMAS = {
    "arg": Schema(0, effects=frozenset()),
    "const": Schema(0, literal=True, effects=frozenset()),
    "add": _BINARY,
    "sub": _BINARY,
    "mul": _BINARY,
}


@dataclass(frozen=True)
class Operation:
    opcode: str
    dtype: str
    operands: tuple[int, ...] = ()
    value: int | None = None


@dataclass(frozen=True)
class Function:
    operations: tuple[Operation, ...]
    result: int


def _require_value(value: int, limit: int) -> None:
    if type(value) is not int or not 0 <= value < limit:
        raise ValueError(f"expected an earlier SSA definition, got {value!r} at {limit}")


def _check(op, definitions, position):
    schema = SCHEMAS.get(op.opcode)
    if schema is None:
        raise ValueError(f"unknown operation {op.opcode!r}")
    if op.dtype not in WIDTHS:
        raise ValueError(f"unsupported scalar type {op.dtype!r}")
    if type(op.operands) is not tuple or len(op.operands) != schema.arity:
        raise ValueError(f"{op.opcode} expects {schema.arity} operands")
    if op.opcode == "arg" and position and definitions[position - 1].opcode != "arg":
        raise ValueError("arguments must precede the body")
    if schema.literal:
        width = WIDTHS[op.dtype]
        if type(op.value) is not int or not -(1 << (width - 1)) <= op.value < 1 << width:
            raise ValueError(f"literal {op.value!r} cannot be represented as {op.dtype}")
    elif op.value is not None:
        raise ValueError(f"{op.opcode} does not take a literal")
    for operand in op.operands:
        _require_value(operand, position)
        if schema.same_type and definitions[operand].dtype != op.dtype:
            raise ValueError(f"{op.opcode} operand {operand} must have type {op.dtype}")


def verify(function: Function) -> None:
    if type(function.operations) is not tuple:
        raise ValueError("expected an immutable operation sequence")
    for position, op in enumerate(function.operations):
        _check(op, function.operations, position)
    _require_value(function.result, len(function.operations))


class Builder:
    """Append checked definitions. The returned indices belong to this builder."""

    def __init__(self):
        self._ops: list[Operation] = []

    def emit(self, op: Operation) -> int:
        index = len(self._ops)
        _check(op, self._ops, index)
        self._ops.append(op)
        return index

    def argument(self, dtype: str) -> int:
        return self.emit(Operation("arg", dtype))

    def literal(self, dtype: str, value: int) -> int:
        return self.emit(Operation("const", dtype, value=value))

    def binary(self, opcode: str, left: int, right: int) -> int:
        _require_value(left, len(self._ops))
        return self.emit(Operation(opcode, self._ops[left].dtype, (left, right)))

    def finish(self, result: int) -> Function:
        _require_value(result, len(self._ops))
        return Function(tuple(self._ops), result)
