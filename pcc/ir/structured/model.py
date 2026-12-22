"""A function of basic blocks with one fixed-width result per operation.

An SSA value is its defining operation's index within this function. An edit
publishes a new function. Clients rebuild use sites for the new indices.

Blocks partition the operation sequence in layout order. A value that depends
on the incoming edge is a ``param`` at the start of its block, and every edge
passes one argument per parameter. All arguments of an edge are read before
any parameter changes. A definition precedes its uses in layout order and
dominates them, so one forward traversal sees operands before users. Only
edge arguments can carry a value backwards.

``i1`` is the type of a condition. It can be a literal, a comparison result or
a block parameter, but not a function argument or result.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Schema:
    arity: int
    same_type: bool = False
    literal: bool = False
    effects: frozenset[str] | None = None
    types: tuple[str, ...] = ("i8", "i16", "i32", "i64")
    # The operands share an integer type. The result is a condition.
    compares: bool = False


WIDTHS = {"i1": 1, "i8": 8, "i16": 16, "i32": 32, "i64": 64}
_ANY = tuple(WIDTHS)
_BINARY = Schema(2, same_type=True, effects=frozenset())
_COMPARE = Schema(2, effects=frozenset(), types=("i1",), compares=True)
COMPARISONS = ("eq", "ne", "slt", "sle", "sgt", "sge", "ult", "ule", "ugt", "uge")
SCHEMAS = {
    "arg": Schema(0, effects=frozenset()),
    "param": Schema(0, effects=frozenset(), types=_ANY),
    "const": Schema(0, literal=True, effects=frozenset(), types=_ANY),
    "add": _BINARY,
    "sub": _BINARY,
    "mul": _BINARY,
    **dict.fromkeys(COMPARISONS, _COMPARE),
}


@dataclass(frozen=True)
class Operation:
    opcode: str
    dtype: str
    operands: tuple[int, ...] = ()
    value: int | None = None


@dataclass(frozen=True)
class Edge:
    target: int
    arguments: tuple[int, ...] = ()


@dataclass(frozen=True)
class Block:
    """Operations up to ``end``, then a return, a jump or a branch.

    A return has a value and no edge. A jump has one edge and no value. A
    branch tests an i1 value and takes its first edge when the value is 1.
    """

    end: int
    value: int | None
    edges: tuple[Edge, ...] = ()

    def operands(self) -> tuple[int, ...]:
        """The tested or returned value, then each edge's arguments in order."""
        head = () if self.value is None else (self.value,)
        return head + tuple(value for edge in self.edges for value in edge.arguments)


@dataclass(frozen=True)
class Function:
    """Either one block returning ``result``, or two or more ``blocks``."""

    operations: tuple[Operation, ...]
    result: int | None
    blocks: tuple[Block, ...] = ()

    def body(self) -> tuple[Block, ...]:
        return self.blocks or (Block(len(self.operations), self.result),)


def _require_value(value: int, limit: int) -> None:
    if type(value) is not int or not 0 <= value < limit:
        raise ValueError(f"expected an earlier SSA definition, got {value!r} at {limit}")


def _check(op, definitions, position):
    schema = SCHEMAS.get(op.opcode)
    if schema is None:
        raise ValueError(f"unknown operation {op.opcode!r}")
    if op.dtype not in schema.types:
        raise ValueError(f"{op.opcode} has unsupported scalar type {op.dtype!r}")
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
    expected = op.dtype
    if schema.compares:
        expected = definitions[op.operands[0]].dtype
        if expected == "i1":
            raise ValueError(f"{op.opcode} operand {op.operands[0]} must have an integer type")
    if schema.same_type or schema.compares:
        for operand in op.operands:
            if definitions[operand].dtype != expected:
                raise ValueError(f"{op.opcode} operand {operand} must have type {expected}")


def _dominators(blocks: tuple[Block, ...]) -> list[int]:
    """Bit ``d`` of entry ``b`` is set when block ``d`` dominates block ``b``."""
    predecessors: list[list[int]] = [[] for _ in blocks]
    reached = [False] * len(blocks)
    pending = [0]
    while pending:
        source = pending.pop()
        if reached[source]:
            continue
        reached[source] = True
        for edge in blocks[source].edges:
            predecessors[edge.target].append(source)
            pending.append(edge.target)
    if not all(reached):
        raise ValueError(f"block {reached.index(False)} is unreachable")
    dominators = [1] + [(1 << len(blocks)) - 1] * (len(blocks) - 1)
    changed = True
    while changed:
        changed = False
        for index in range(1, len(blocks)):
            common = -1
            for source in predecessors[index]:
                common &= dominators[source]
            common |= 1 << index
            if common != dominators[index]:
                dominators[index] = common
                changed = True
    return dominators


def _verify_layout(function: Function) -> list[tuple[str, ...]]:
    """Check block extents and return the parameter types of each block."""
    parameters = []
    start = 0
    for index, block in enumerate(function.body()):
        if type(block.end) is not int or not start <= block.end <= len(function.operations):
            raise ValueError(f"block {index} ends outside its operations")
        types = []
        for position in range(start, block.end):
            op = function.operations[position]
            if op.opcode == "arg" and index:
                raise ValueError("arguments belong to the entry block")
            if op.opcode == "param":
                if not index or len(types) != position - start:
                    raise ValueError("parameters must start a block after the entry")
                types.append(op.dtype)
        parameters.append(tuple(types))
        start = block.end
    if start != len(function.operations):
        raise ValueError("operations follow the last block")
    return parameters


def _verify_exit(function: Function, index: int, block: Block, parameters) -> None:
    if type(block.edges) is not tuple or len(block.edges) > 2:
        raise ValueError(f"block {index} needs a return, a jump or a branch")
    if (block.value is None) != (len(block.edges) == 1):
        raise ValueError(f"block {index} has a value that does not fit its exit")
    operands = block.operands()
    for operand in operands:
        _require_value(operand, block.end)
    if block.value is not None:
        condition = function.operations[block.value].dtype == "i1"
        if condition != bool(block.edges):
            what = "test an i1" if block.edges else "return an integer"
            raise ValueError(f"block {index} must {what} value")
    for edge in block.edges:
        # The entry has no edge that could supply its arguments.
        if type(edge.target) is not int or not 0 < edge.target < len(parameters):
            raise ValueError(f"block {index} has invalid target {edge.target!r}")
        types = tuple(function.operations[value].dtype for value in edge.arguments)
        if types != parameters[edge.target]:
            raise ValueError(
                f"edge {index} -> {edge.target} passes {types}, expected {parameters[edge.target]}"
            )
    if len(block.edges) == 2 and block.edges[0].target == block.edges[1].target:
        raise ValueError(f"block {index} branches to one block twice")


def verify(function: Function) -> None:
    if type(function.operations) is not tuple or type(function.blocks) is not tuple:
        raise ValueError("expected an immutable operation sequence")
    for position, op in enumerate(function.operations):
        _check(op, function.operations, position)
    if function.blocks and (len(function.blocks) == 1 or function.result is not None):
        raise ValueError("a single block is written as its result")
    parameters = _verify_layout(function)
    blocks = function.body()
    result_type = None
    for index, block in enumerate(blocks):
        _verify_exit(function, index, block, parameters)
        if not block.edges:
            dtype = function.operations[block.value].dtype
            if result_type not in (None, dtype):
                raise ValueError(f"function returns both {result_type} and {dtype}")
            result_type = dtype
    if result_type is None:
        raise ValueError("function never returns")
    if len(blocks) == 1:
        return
    dominators = _dominators(blocks)
    owners = []
    for index, block in enumerate(blocks):
        start = len(owners)
        owners += [index] * (block.end - start)
        used = [value for op in function.operations[start:block.end] for value in op.operands]
        for value in (*used, *block.operands()):
            if not dominators[index] >> owners[value] & 1:
                raise ValueError(f"value {value} does not dominate its use in block {index}")


class Builder:
    """Append checked definitions. The returned indices belong to this builder.

    Operations go to the block opened last, which is ``block``. Exits can be
    set later and in any order, so an edge never needs a forward declaration.
    """

    def __init__(self):
        self._ops: list[Operation] = []
        self._starts = [0]
        self._exits: dict[int, tuple[int | None, tuple[Edge, ...]]] = {}

    @property
    def block(self) -> int:
        return len(self._starts) - 1

    def emit(self, op: Operation) -> int:
        if op.opcode == "param":
            raise ValueError("begin declares the parameters of a block")
        return self._append(op)

    def _append(self, op: Operation) -> int:
        index = len(self._ops)
        _check(op, self._ops, index)
        if self.block in self._exits:
            raise ValueError(f"block {self.block} already has an exit")
        self._ops.append(op)
        return index

    def argument(self, dtype: str) -> int:
        return self.emit(Operation("arg", dtype))

    def literal(self, dtype: str, value: int) -> int:
        return self.emit(Operation("const", dtype, value=value))

    def binary(self, opcode: str, left: int, right: int) -> int:
        _require_value(left, len(self._ops))
        return self.emit(Operation(opcode, self._ops[left].dtype, (left, right)))

    def compare(self, predicate: str, left: int, right: int) -> int:
        return self.emit(Operation(predicate, "i1", (left, right)))

    def begin(self, *dtypes: str) -> tuple[int, ...]:
        """Open the next block and return its parameters."""
        self._starts.append(len(self._ops))
        return tuple(self._append(Operation("param", dtype)) for dtype in dtypes)

    def _exit(self, block: int, value: int | None, edges: tuple[Edge, ...]) -> None:
        if block in self._exits:
            raise ValueError(f"block {block} already has an exit")
        self._exits[block] = (value, edges)

    def ret(self, block: int, value: int) -> None:
        self._exit(block, value, ())

    def jump(self, block: int, target: int, *arguments: int) -> None:
        self._exit(block, None, (Edge(target, arguments),))

    def branch(self, block: int, condition: int, taken: Edge, otherwise: Edge) -> None:
        self._exit(block, condition, (taken, otherwise))

    def finish(self, result: int | None = None) -> Function:
        """Publish the function. ``result`` returns from the open block."""
        exits = dict(self._exits)
        if result is not None:
            if self.block in exits:
                raise ValueError(f"block {self.block} already has an exit")
            exits[self.block] = (result, ())
        missing = set(range(len(self._starts))).symmetric_difference(exits)
        if missing:
            raise ValueError(f"no exit or no such block: {sorted(missing)}")
        if len(self._starts) == 1 and not exits[0][1]:
            function = Function(tuple(self._ops), exits[0][0])
        else:
            ends = (*self._starts[1:], len(self._ops))
            function = Function(tuple(self._ops), None, tuple(
                Block(end, *exits[index]) for index, end in enumerate(ends)
            ))
        verify(function)
        return function
