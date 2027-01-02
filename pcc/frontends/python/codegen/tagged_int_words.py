"""Operations on small ints without unpacking their words.

A small int x is the word 2x+1, signed, and any other object is an even one.
Two words are small ints exactly where the low bit of their bitwise "and" is
set. ``emit_operation`` computes the word of the result from the words of the
operands: the sum of 2x+1 and 2y is the word of x+y, and it overflows exactly
where x+y is no small int. pcc/proof/small_int_words.py has each operation.
"""
from __future__ import annotations

from pcc.frontends.python.codegen.expr_helper_lowering import emit_python_floordiv_i64_unchecked
from pcc.frontends.python.py_ast import IntLit
from pcc.ir.compat import ir

_I1 = ir.IntType(1)
_I64 = ir.IntType(64)
_CSTR = ir.IntType(8).as_pointer()
_ONE = ir.Constant(_I64, 1)
_ZERO = ir.Constant(_I64, 0)
_OVERFLOWS = {"+": "sadd", "-": "ssub", "*": "smul"}
# 1 << 62 is the highest power of two in a signed word.
_MOST_PLACES = 62
# Operations that give the same with their operands turned round.
EITHER_WAY = ("+", "*", "&", "|", "^")


def note_literal(host, value, number: int) -> None:
    """Note that the object ``value`` is the small int ``number`` of a literal."""
    if not hasattr(host, "_small_int_literals"):
        host._small_int_literals = {}
    host._small_int_literals[value] = number


def number_of(host, value, expr=None) -> int | None:
    """The small int that an operand is if the program spells it, else None."""
    if isinstance(expr, IntLit):
        return expr.value if -(1 << 62) <= expr.value < (1 << 62) else None
    return getattr(host, "_small_int_literals", {}).get(value)


def _is_small(host, bits):
    """Whether the low bit of ``bits`` is set."""
    low = host.builder.and_(bits, _ONE, name=host._fresh("tag.low"))
    return host.builder.icmp_unsigned("!=", low, _ZERO, name=host._fresh("tag.ok"))


def are_small(host, left, right, known: tuple):
    """Whether two words are small ints. ``known``: the value of each that the program spells, or None."""
    if known[1] is not None:
        return _is_small(host, left)
    if known[0] is not None:
        return _is_small(host, right)
    return _is_small(host, host.builder.and_(left, right, name=host._fresh("tag.both")))


def word_of(host, value, known: int | None, name: str):
    """The word of an object, or of the small int ``known``."""
    if known is not None:
        return ir.Constant(_I64, 2 * known + 1)
    return host.builder.ptrtoint(value, _I64, name=host._fresh(name))


def _without_tag(host, bits, known: int | None):
    """2x for the word 2x+1."""
    if known is not None:
        return ir.Constant(_I64, 2 * known)
    return host.builder.sub(bits, _ONE, name=host._fresh("tag.twice"))


def _number(host, bits, known: int | None):
    if known is not None:
        return ir.Constant(_I64, known)
    return host.builder.ashr(bits, _ONE, name=host._fresh("tag.value"))


def _block_before(host, name: str, other):
    """A new block that lies before ``other``, so that a branch to one of the two falls into it."""
    blocks = host.current_function.blocks
    block = host.current_function.append_basic_block(name=host._fresh(name))
    place = len(blocks) - 1
    while place and blocks[place] is not other:
        place -= 1
    if blocks[place] is other:
        blocks.insert(place, blocks.pop())
    return block


def _checked(host, op: str, left, right, slow, label: str):
    """The signed result where it does not overflow; else the code goes to ``slow``."""
    builder = host.builder
    name = "llvm." + _OVERFLOWS[op] + ".with.overflow.i64"
    function = host.module.globals.get(name)
    if function is None:
        function = ir.Function(
            host.module, ir.FunctionType(ir.LiteralStructType([_I64, _I1]), [_I64, _I64]), name=name)
    pair = builder.call(function, [left, right], name=host._fresh(label + ".checked"))
    result = builder.extract_value(pair, [0], name=host._fresh(label))
    overflows = builder.extract_value(pair, [1], name=host._fresh(label + ".overflows"))
    fits = _block_before(host, "int.tag.fits", slow)
    builder.cbranch(overflows, slow, fits)
    builder.position_at_end(fits)
    return result


def has_word_form(host, op: str, right=None, right_expr=None) -> bool:
    """Whether ``emit_operation`` has ``op`` for two small ints, the right one
    being that which the program spells in ``right_expr`` or ``right``."""
    if op in ("+", "-", "*", "%", "&", "|", "^"):
        return True
    known = number_of(host, right, right_expr)
    if op == "//":
        return known is not None and known > 0
    return op in ("<<", ">>") and (known is None or 0 <= known <= _MOST_PLACES)


def _shift_count(host, bits, known: int | None, slow):
    """The number of places, which goes on only if it is from 0 to 62."""
    if known is not None:
        return ir.Constant(_I64, known)
    builder = host.builder
    # As an unsigned word, that of a negative number is a large one.
    few = builder.icmp_unsigned("<", bits, ir.Constant(_I64, 2 * _MOST_PLACES + 2), name=host._fresh("tag.few"))
    near = _block_before(host, "int.tag.near", slow)
    builder.cbranch(few, near, slow)
    builder.position_at_end(near)
    return _number(host, bits, None)


def emit_operation(host, op: str, left, right, slow, right_expr=None):
    """The object ``left <op> right`` for two small ints whose result is one.

    Every other pair goes to ``slow``. ``op`` has a word form
    (``has_word_form``). If ``right_expr`` is an int literal, it is the right
    operand. The builder is left at the end of the last block, which is open.
    """
    builder = host.builder
    known = number_of(host, left), number_of(host, right, right_expr)
    if known[0] is not None and known[1] is None and op in EITHER_WAY:
        left, right, known = right, left, (None, known[0])
    fast = _block_before(host, "int.tag.fast", slow)
    first = word_of(host, left, known[0], "tag.l.bits")
    second = word_of(host, right, known[1], "tag.r.bits")
    builder.cbranch(are_small(host, first, second, known), fast, slow)
    builder.position_at_end(fast)
    if op == "%":
        divisor = known[1]
        if divisor is not None and divisor > 0 and divisor & (divisor - 1) == 0:
            # Python's remainder for 2**k is the low k bits, even of a
            # negative number, and the word has its tag below them.
            word = builder.and_(first, ir.Constant(_I64, 2 * divisor - 1), name=host._fresh("tag.mod.mask"))
        else:
            # Both are 63-bit numbers, so the division cannot overflow and
            # the remainder is a small int.
            number = host._python_mod_i64(_number(host, first, known[0]), _number(host, second, divisor or None))
            twice = builder.shl(number, _ONE, name=host._fresh("tag.shift"))
            word = builder.or_(twice, _ONE, name=host._fresh("tag.bits"))
    elif op == "//":
        number = emit_python_floordiv_i64_unchecked(
            builder, _number(host, first, known[0]), ir.Constant(_I64, known[1]), host._fresh("tag.div"))
        twice = builder.shl(number, _ONE, name=host._fresh("tag.shift"))
        word = builder.or_(twice, _ONE, name=host._fresh("tag.bits"))
    elif op == ">>":
        count = _shift_count(host, second, known[1], slow)
        word = builder.or_(builder.ashr(first, count, name=host._fresh("tag.shr")), _ONE, name=host._fresh("tag.bits"))
    elif op == "<<":
        count = _shift_count(host, second, known[1], slow)
        power = builder.shl(_ONE, count, name=host._fresh("tag.power"))
        product = _checked(host, "*", _without_tag(host, first, known[0]), power, slow, "tag.shl")
        word = builder.or_(product, _ONE, name=host._fresh("tag.bits"))
    elif op == "&":
        word = builder.and_(first, second, name=host._fresh("tag.and"))
    elif op == "|":
        word = builder.or_(first, second, name=host._fresh("tag.or"))
    elif op == "^":
        word = builder.xor(first, _without_tag(host, second, known[1]), name=host._fresh("tag.xor"))
    elif op == "*":
        product = _checked(host, op, _without_tag(host, first, known[0]), _number(host, second, known[1]), slow, "tag.mul")
        word = builder.or_(product, _ONE, name=host._fresh("tag.bits"))
    else:
        word = _checked(host, op, first, _without_tag(host, second, known[1]), slow,
                        "tag.add" if op == "+" else "tag.sub")
    return builder.inttoptr(word, _CSTR, name=host._fresh("tag.ptr"))
