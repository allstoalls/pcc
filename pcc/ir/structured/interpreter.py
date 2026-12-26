"""Bounded scalar reference execution. Results are unsigned bit patterns.

``execute`` runs a structured function. ``execute_indexed`` runs the verified
records read by the emitters, including branches, switches and PHIs.
``execute_ir`` checks and parses text before sharing that execution path.
The arithmetic here is independent of the optimizer.

None stands for a value without a determined bit pattern: poison, undef, or
freeze of either. It propagates, and execution stops where a branch, a
division or the result depends on it.
"""

import operator
import re
from functools import partial

from pcc.backend.self_backend_analysis import is_local_value_ref
from pcc.backend.self_backend_ir import ParsedModule
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_parse import parse_self_backend_module
from pcc.backend.self_backend_verify import verify_parsed_function
from pcc.backend.self_backend_wide_int import legalize_wide_integers

from .model import COMPARISONS, Function, WIDTHS, verify

_OVERFLOW = frozenset(("nuw", "nsw"))
_EXACT = frozenset(("exact",))
# The poison flags each integer operation may carry.
_BINARY_FLAGS = {
    "add": _OVERFLOW, "sub": _OVERFLOW, "mul": _OVERFLOW, "shl": _OVERFLOW,
    "udiv": _EXACT, "sdiv": _EXACT, "lshr": _EXACT, "ashr": _EXACT,
    "urem": frozenset(), "srem": frozenset(),
    "and": frozenset(), "or": frozenset(("disjoint",)), "xor": frozenset(),
}
_RELATIONS = {
    "eq": operator.eq, "ne": operator.ne, "lt": operator.lt,
    "le": operator.le, "gt": operator.gt, "ge": operator.ge,
}
_PREDICATES = frozenset(("eq", "ne")) | {
    sign + relation for sign in "us" for relation in ("lt", "le", "gt", "ge")
}
# The parser needs a target. Fixed-width integers do not depend on which one.
_ANY_TARGET = "x86_64-unknown-linux-gnu"
# The parsed records keep no trace of these flags and attributes, so their
# poison would be invisible here.
_UNRECORDED_FLAG = re.compile(
    r"^\s*(?:%.*?=\s*(?:(?:zext|sext|trunc)\s+(?!i\d)|icmp\s+samesign\s)"
    r"|define\b.*?\brange\().*$", re.M
)


def _bits(value, width: int, what: str) -> int:
    if type(value) is not int or not -(1 << (width - 1)) <= value < 1 << width:
        raise ValueError(f"{what} outside i{width}")
    return value & ((1 << width) - 1)


def _signed(bits: int, width: int) -> int:
    return bits - (1 << width) if bits >> (width - 1) else bits


def _binary(opcode, flags, width, left, right):
    if opcode in ("udiv", "sdiv", "urem", "srem"):
        if not right:
            raise ValueError(f"{opcode} by zero or by an undetermined value")
        # The divisor is -1, which only the most negative dividend overflows.
        if opcode[0] == "s" and right == (1 << width) - 1 and left in (None, 1 << (width - 1)):
            raise ValueError(f"{opcode} overflows i{width}")
    if left is None or right is None:
        return None
    signed_left, signed_right = _signed(left, width), _signed(right, width)
    if opcode in ("shl", "lshr", "ashr") and right >= width:
        return None
    if opcode in ("add", "sub", "mul", "shl"):
        if opcode == "add":
            value, signed = left + right, signed_left + signed_right
        elif opcode == "sub":
            value, signed = left - right, signed_left - signed_right
        elif opcode == "mul":
            value, signed = left * right, signed_left * signed_right
        else:
            value, signed = left << right, signed_left << right
        if "nuw" in flags and not 0 <= value < 1 << width:
            return None
        if "nsw" in flags and not -(1 << (width - 1)) <= signed < 1 << (width - 1):
            return None
    elif opcode in ("lshr", "ashr"):
        value = (left if opcode == "lshr" else signed_left) >> right
        if "exact" in flags and left & ((1 << right) - 1):
            return None
    elif opcode in ("udiv", "urem"):
        value, remainder = divmod(left, right)
        if "exact" in flags and remainder:
            return None
        if opcode == "urem":
            value = remainder
    elif opcode in ("sdiv", "srem"):
        # Division truncates toward zero. The remainder has the dividend's sign.
        value, remainder = divmod(abs(signed_left), abs(signed_right))
        if "exact" in flags and remainder:
            return None
        if opcode == "srem":
            value = -remainder if signed_left < 0 else remainder
        elif (signed_left < 0) != (signed_right < 0):
            value = -value
    elif opcode == "and":
        value = left & right
    elif opcode == "or":
        if "disjoint" in flags and left & right:
            return None
        value = left | right
    elif opcode == "xor":
        value = left ^ right
    else:
        raise ValueError(f"no reference execution for {opcode}")
    return value & ((1 << width) - 1)


def _compare(predicate, width, left, right):
    if left is None or right is None:
        return None
    if predicate[0] == "s":
        left, right = _signed(left, width), _signed(right, width)
    return int(_RELATIONS[predicate[-2:]](left, right))


def _select(condition, true_value, false_value):
    if condition is None:
        return None
    return true_value if condition else false_value


def _cast(opcode, source, target, value):
    if value is None:
        return None
    if opcode == "sext":
        value = _signed(value, source)
    return value & ((1 << target) - 1)


def execute(function: Function, arguments: tuple[int, ...], *, budget: int = 4096) -> int:
    """Run a structured function. Each operation and block exit costs one step."""
    verify(function)
    operations, blocks = function.operations, function.body()
    if len(arguments) != sum(op.opcode == "arg" for op in operations):
        raise ValueError("argument count mismatch")
    values = [0] * len(operations)
    incoming: tuple[int, ...] = tuple(
        _bits(argument, WIDTHS[op.dtype], "argument")
        for argument, op in zip(arguments, operations)
    )
    index = 0
    while True:
        block = blocks[index]
        start = blocks[index - 1].end if index else 0
        budget -= block.end - start + 1
        if budget < 0:
            raise ValueError("operation budget exceeded")
        # Arguments and parameters lead their block, in the order supplied.
        values[start:start + len(incoming)] = incoming
        for position in range(start + len(incoming), block.end):
            op = operations[position]
            width = WIDTHS[op.dtype]
            if op.opcode == "const":
                values[position] = _bits(op.value, width, "literal")
                continue
            left, right = op.operands
            if op.opcode in COMPARISONS:
                width = WIDTHS[operations[left].dtype]
                values[position] = _compare(op.opcode, width, values[left], values[right])
            else:
                values[position] = _binary(op.opcode, (), width, values[left], values[right])
        if not block.edges:
            return values[block.value]
        edge = block.edges[0 if block.value is None or values[block.value] else 1]
        incoming = tuple(values[argument] for argument in edge.arguments)
        index = edge.target


def _width(dtype) -> int:
    if not dtype.is_int or not 1 <= dtype.width <= 64:
        raise ValueError(f"no reference execution for type {dtype.describe()}")
    return dtype.width


def _operand(text: str, width: int):
    """A local stays a name. A constant becomes its bits, or None."""
    if is_local_value_ref(text):
        return text
    if text in ("undef", "poison"):
        return None
    if width == 1 and text in ("true", "false"):
        return int(text == "true")
    if not re.fullmatch(r"-?\d+", text):
        raise ValueError(f"no reference execution for constant {text!r}")
    return _bits(int(text), width, f"literal {text}")


def _operation(instruction):
    """Return (destination, evaluation, operands), or refuse the instruction."""
    kind, data = instruction.kind, instruction.data
    if kind == "binop":
        opcode, dest, dtype, left, right = data
        flags, width = instruction.arithmetic_flags, _width(dtype)
        if opcode not in _BINARY_FLAGS or not _BINARY_FLAGS[opcode].issuperset(flags):
            raise ValueError(f"no reference execution for {' '.join((opcode, *flags))}")
        return dest, partial(_binary, opcode, flags, width), (
            _operand(left, width), _operand(right, width))
    if kind == "icmp":
        predicate, dest, dtype, left, right = data
        width = _width(dtype)
        if predicate not in _PREDICATES:
            raise ValueError(f"no reference execution for icmp {predicate}")
        return dest, partial(_compare, predicate, width), (
            _operand(left, width), _operand(right, width))
    if kind == "select":
        dest, dtype, condition, true_value, false_value = data
        width = _width(dtype)
        return dest, _select, (
            _operand(condition, 1), _operand(true_value, width), _operand(false_value, width))
    if kind == "freeze":
        dest, dtype, value = data
        return dest, lambda bits: bits, (_operand(value, _width(dtype)),)
    if kind == "cast" and data[0] in ("zext", "sext", "trunc"):
        opcode, dest, source, value, target = data
        source, target = _width(source), _width(target)
        if source == target or (opcode == "trunc") != (source > target):
            raise ValueError(f"{opcode} cannot convert i{source} to i{target}")
        return dest, partial(_cast, opcode, source, target), (_operand(value, source),)
    detail = f" {data[2]}" if kind == "call" else f" {data[0]}" if kind == "cast" else ""
    raise ValueError(f"no reference execution for {kind}{detail}")


def _terminator(terminator):
    """Return (kind, controlling operand, targets), or refuse the terminator."""
    kind, data = terminator.kind, terminator.data
    if kind == "unreachable":
        return kind, None, None
    if kind == "br":
        return kind, None, data[0]
    if kind == "br_cond":
        return "switch", _operand(data[0], 1), (data[2], {1: data[1]})
    if kind == "switch":
        dtype, value, default, cases = data
        width = _width(dtype)
        targets = {_bits(case, width, "switch case"): target for case, target in cases}
        if len(targets) != len(cases):
            raise ValueError("switch repeats a case value")
        return kind, _operand(value, width), (default, targets)
    if kind == "ret":
        dtype, value = data
        return kind, _operand(value, _width(dtype)), None
    raise ValueError(f"no reference execution for {kind}")


def _block(block):
    phis = []
    for phi in block.phis:
        width = _width(phi.type)
        phis.append((phi.dest, {
            incoming.label: _operand(incoming.value, width) for incoming in phi.incoming
        }))
    return (phis, [_operation(item) for item in block.instructions],
            _terminator(block.terminator))


def execute_ir(
    text: str, arguments: tuple[int, ...], *, budget: int = 4096, name: str | None = None,
) -> int:
    """Run one integer definition: ``name``, or the only one in ``text``.

    The whole definition is checked before the first step, so an unsupported
    call or memory access is refused on every path. Each instruction, PHI and
    terminator costs one step of the budget.
    """
    unrecorded = _UNRECORDED_FLAG.search(text)
    if unrecorded is not None:
        raise ValueError(f"no reference execution for the flags in {unrecorded[0].strip()!r}")
    if legalize_wide_integers(text) != text:
        raise ValueError("no reference execution for integers above i64")
    if re.search(r"^\s*target\s+triple\s*=", text, re.M) is None:
        text = f'target triple = "{_ANY_TARGET}"\n{text}'
    return execute_indexed(parse_self_backend_module(text), arguments, budget=budget, name=name)


def execute_indexed(
    module: ParsedModule, arguments: tuple[int, ...], *, budget: int = 4096, name: str | None = None,
) -> int:
    """Execute one scalar definition from direct or decoded records.

    The input describes the recorded semantics only. Use ``execute_ir`` for
    source text so it can reject attributes lost during parsing. Inline
    error edges transfer control inside a block and cannot be represented
    by the ordinary terminator. Reject them before evaluating any path.
    """
    functions = [item for item in module.functions if name in (None, item.name)]
    if len(functions) != 1:
        raise ValueError(f"expected one definition, found {len(functions)}")
    function = functions[0]
    verify_parsed_function(function)
    kernel = get_indexed_function_kernel(function)
    if len(kernel.error_edge_scalars):
        raise ValueError("no reference execution for inline error edges")
    blocks = {}
    for index, label in enumerate(kernel.block_names):
        blocks[label] = _block(kernel.diagnostic_block(index))
    if function.is_vararg or len(arguments) != len(function.args):
        raise ValueError("argument count mismatch")
    values = {
        parameter.name: _bits(argument, _width(parameter.type), "argument")
        for parameter, argument in zip(function.args, arguments)
    }

    def read(operand):
        return values[operand] if type(operand) is str else operand

    previous, label = None, kernel.block_names[0]
    while True:
        phis, operations, (kind, controlling, targets) = blocks[label]
        budget -= len(phis) + len(operations) + 1
        if budget < 0:
            raise ValueError("operation budget exceeded")
        # Every PHI reads its edge before any of them is written.
        values.update([(dest, read(incoming[previous])) for dest, incoming in phis])
        for dest, evaluate, operands in operations:
            values[dest] = evaluate(*map(read, operands))
        if kind == "unreachable":
            raise ValueError(f"reached unreachable in block {label!r}")
        if kind == "br":
            previous, label = label, targets
            continue
        value = read(controlling)
        if value is None:
            use = "result" if kind == "ret" else "branch"
            raise ValueError(f"the {use} in block {label!r} has no determined value")
        if kind == "ret":
            return value
        previous, label = label, targets[1].get(value, targets[0])
