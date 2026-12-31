"""Typed integral constant facts for C++ Sema, not a second IR evaluator.

The parser supplies validated literal values and its already-selected operand
conversion/result types. This module performs no parsing, name lookup, overload
resolution or C-AST rewriting. ArithmeticTypes owns target widths/signedness.
Facts prove constant-expression eligibility, not merely runtime foldability.

N4659 [expr.const], [expr.mul], [expr.shift], [conv.integral] govern this
integral boundary. [conv.integral]/3, [expr.shift]/3 and the operators on the
representation of a negative number leave their values to the implementation:
every supported target uses two's complement and converts modulo 2^N. An
operation that would have undefined behavior produces NOT_CONSTANT rather
than raising a source diagnostic: an enclosing logical operator may not
evaluate that operation at all.

floating_constants.py owns floating values. Their facts have the status
FLOATING, which no consumer of an integral proof accepts, and become KNOWN only
by a conversion to an integral type. A null pointer value and the address of an
object or function with static storage have the status POINTER in the same way.
Comparisons for equality and conversions to `bool` read them. Addresses inside
an object, pointer arithmetic and ordering remain explicitly unmodeled.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp import floating_constants
from pcc.frontends.cpp.floating_constants import FLOATING
from pcc.frontends.cpp.types import ConstType, is_enum_type, pointer_type, unqualified


_SUFFIXES = {"unsigned int": "u", "long": "l", "unsigned long": "ul", "long long": "ll", "unsigned long long": "ull"}
KNOWN = "KNOWN"
NOT_CONSTANT = "NOT_CONSTANT"
UNMODELED = "UNMODELED"
POINTER = "POINTER"
NOT_CONSTEXPR_CALL = "call to a non-constexpr function"
NON_CONST_READ = "read of a non-const object"
MEMBER_POINTER = "a member pointer value"
POINTER_CALL = "a call through a pointer"
# What a constant expression can have, although the fact of the expression alone does not describe it.
EVALUATED = (NON_CONST_READ, MEMBER_POINTER, POINTER_CALL)


class ConstantFact:
    """A scalar prvalue fact. Treat facts as immutable once constructed."""

    def __init__(self, status, dtype, value=None, reason="", coord=None):
        self.status = status
        self.dtype = unqualified(dtype)
        self.value = value
        self.reason = reason
        self.coord = coord


def known(dtype, value, coord=None):
    """Record a validated typed integer; never obtain it through host float.

    The caller owns literal/type validation. Operations below also verify that
    a supplied value fits its source type on the selected target, so malformed
    facts cannot silently turn into a proof for a different target.
    """
    if not isinstance(value, int):
        raise TypeError("an integral constant fact requires an integer value")
    return ConstantFact(KNOWN, dtype, int(value), coord=coord)


def not_constant(dtype, reason, coord=None):
    return ConstantFact(NOT_CONSTANT, dtype, reason=reason, coord=coord)


def unmodeled(dtype, reason, coord=None):
    return ConstantFact(UNMODELED, dtype, reason=reason, coord=coord)


def glvalue_fact(dtype, types, coord=None):
    """The value of a scalar glvalue that names no declared object.

    [expr.const]/2.7 lets only a const object be read, so the proof needs no
    further analysis where the type is not const.
    """
    if not isinstance(dtype, ConstType) and (pointer_type(dtype) or is_enum_type(dtype) or types.arithmetic_operand(dtype)):
        return not_constant(dtype, NON_CONST_READ, coord)
    return unmodeled(dtype, "the constant value of this object is not modeled", coord)


def operands_fact(dtype, facts, reason, coord=None):
    """An operation without a constant model, which evaluates all its operands."""
    for fact in facts:
        if fact is not None and fact.status == NOT_CONSTANT:
            return not_constant(dtype, fact.reason, fact.coord)
    return unmodeled(dtype, reason, coord)


def floating(dtype, value, coord=None):
    """The fact of a finite floating value, or of one that has no model here."""
    if value is None:
        return unmodeled(dtype, "this floating value has no constant model", coord)
    return ConstantFact(FLOATING, dtype, value, coord=coord)


def pointer(dtype, entity, coord=None):
    """The fact of a null pointer value, or of the address of `entity`: a Symbol, not a part of its object."""
    return ConstantFact(POINTER, dtype, entity, coord=coord)


def null_pointer_fact(fact):
    """Whether this fact is that of a null pointer value or a null pointer constant ([conv.ptr]/1)."""
    return fact.status == POINTER and fact.value is None or fact.status == KNOWN and fact.value == 0


def _from_pointer(fact, destination, coord):
    """[conv.bool], [conv.ptr] and [conv.qual] of a pointer value."""
    if destination == "bool":
        return known(destination, int(fact.value is not None), coord)
    if destination != "nullptr" and not pointer_type(destination):
        return unmodeled(destination, "this constant pointer conversion is not implemented", coord)
    from pcc.frontends.cpp.classes import is_class_type
    if fact.value is not None:
        source, target = unqualified(fact.dtype.pointee), unqualified(destination.pointee)
        if source is not target and is_class_type(source) and is_class_type(target):
            return unmodeled(destination, "the address of a base class subobject is not modeled", coord)
    return pointer(destination, fact.value, coord)


def pointer_equality_fact(operator, lhs, rhs, operand_type, coord=None):
    """`==` or `!=` of two pointers after their conversion to `operand_type` ([expr.eq]/3)."""
    facts = [_pointer_operand(fact, operand_type, coord) for fact in (lhs, rhs)]
    if any(fact.status != POINTER for fact in facts):
        return operands_fact("bool", facts, "a pointer operand has no modeled constant value", coord)
    return known("bool", int((facts[0].value is facts[1].value) == (operator == "==")), coord)


def _pointer_operand(fact, dtype, coord):
    if fact is None:
        return unmodeled(dtype, "constant facts are unavailable", coord)
    if fact.status == POINTER:
        return _from_pointer(fact, dtype, coord)
    # The operand has been converted, so an integer here is a null pointer constant.
    return pointer(dtype, None, coord) if null_pointer_fact(fact) else fact


def _range(dtype, types):
    dtype = unqualified(dtype)
    named = isinstance(dtype, str)
    found = types.ranges.get(dtype) if named else None
    if found is None:
        width = types.width(dtype)
        found = (0, 1) if dtype == "bool" else (0, (1 << width) - 1) if types.unsigned(dtype) else (
            -(1 << (width - 1)), (1 << (width - 1)) - 1)
        if named:
            types.ranges[dtype] = found
    return found


def _propagate(fact, dtype, coord):
    if fact is None:
        return unmodeled(dtype, "constant facts are unavailable", coord)
    origin = fact.coord if fact.coord is not None else coord
    if fact.status == NOT_CONSTANT:
        return not_constant(dtype, fact.reason, origin)
    if fact.status == UNMODELED:
        return unmodeled(dtype, fact.reason, origin)
    return unmodeled(dtype, "invalid constant fact state", origin)


def _enum_fact(fact, destination, types, coord):
    """[expr.static.cast]/10: without a fixed underlying type, the value must be in range."""
    if not destination.complete:
        return unmodeled(destination, "incomplete enum constant type", coord)
    checked = converted_fact(fact, destination.underlying, types, coord)
    if checked.status == KNOWN and not destination.fixed:
        minimum, maximum = destination.value_range
        if not minimum <= int(fact.value) <= maximum:
            return not_constant(destination, "the value is outside the range of the enumeration", coord)
    return ConstantFact(checked.status, destination, checked.value, checked.reason, checked.coord)


def converted_fact(fact, destination, types, coord=None, allow_scoped=False):
    """Evaluate an already-selected integral conversion; do not rank it."""
    destination = unqualified(destination)
    if fact is None:
        return unmodeled(destination, "constant facts are unavailable", coord)
    if coord is None:
        coord = fact.coord
    if fact.status == FLOATING and isinstance(destination, str) and fact.dtype == destination:
        return floating(destination, fact.value, coord)
    if is_enum_type(fact.dtype):
        source = unqualified(fact.dtype)
        if not source.complete:
            return unmodeled(destination, "incomplete enum constant type", coord)
        if destination is source:
            storage = ConstantFact(fact.status, source.underlying, fact.value, fact.reason, fact.coord)
            checked = converted_fact(storage, source.underlying, types, coord)
            return ConstantFact(checked.status, source, checked.value, checked.reason, checked.coord)
        if source.scoped and not allow_scoped:
            return unmodeled(destination, "scoped enum needs an explicit conversion context", coord)
        # Sema selected an enum promotion/conversion, or an explicit scoped
        # enum conversion. Keep the original expression/nominal type unchanged.
        fact = ConstantFact(fact.status, source.underlying, fact.value, fact.reason, fact.coord)
    if is_enum_type(destination):
        return _enum_fact(fact, destination, types, coord)
    if fact.status == FLOATING:
        return _from_floating(fact, destination, types, coord)
    if fact.status == POINTER:
        return _from_pointer(fact, destination, coord)
    if pointer_type(destination) and null_pointer_fact(fact):
        return pointer(destination, None, coord)  # Sema selected [conv.ptr]/1 for a null pointer constant.
    if fact.status == KNOWN and floating_constants.width(destination, types) is not None:
        # [conv.fpint]/2 leaves the choice of neighbor to the implementation.
        return floating(destination, floating_constants.from_integer(fact.value, destination, types), coord)
    if fact.status != NOT_CONSTANT and (not types.integral(fact.dtype) or not types.integral(destination)):
        return unmodeled(destination, "non-integral constant conversion is not implemented", coord)
    if fact.status != KNOWN:
        return _propagate(fact, destination, coord)
    minimum, maximum = _range(fact.dtype, types)
    if not isinstance(fact.value, int) or not minimum <= fact.value <= maximum:
        return unmodeled(destination, "constant value does not fit its source target type", coord)
    if destination == "bool":
        return known(destination, int(fact.value != 0), coord)
    if types.unsigned(destination):
        return known(destination, fact.value % (1 << types.width(destination)), coord)
    minimum, maximum = _range(destination, types)
    if minimum <= fact.value <= maximum:
        return known(destination, fact.value, coord)
    return known(destination, _wrapped(fact.value, destination, types), coord)


def _from_floating(fact, destination, types, coord):
    """[conv.double], [conv.fpint]/1 and [conv.bool]."""
    if floating_constants.width(destination, types) is not None:
        return floating(destination, floating_constants.converted(fact.value, destination, types), coord)
    if not types.integral(destination):
        return unmodeled(destination, "this constant conversion is not implemented", coord)
    if destination == "bool":
        return known(destination, int(bool(fact.value)), coord)
    if not floating_constants.finite(fact.value):
        return not_constant(destination, "an infinity or a NaN has no integral value", coord)
    value = int(fact.value)  # truncates toward zero
    minimum, maximum = _range(destination, types)
    if not minimum <= value <= maximum:
        return not_constant(destination, "the truncated value does not fit its integral type", coord)
    return known(destination, value, coord)


def _wrapped(value, dtype, types):
    """The value of a signed type that is congruent to `value` modulo 2^N."""
    width = types.width(dtype)
    value %= 1 << width
    return value - (1 << width) if value >> (width - 1) else value


def _result(value, dtype, types, coord):
    """Apply arithmetic result rules, not explicit signed conversion rules."""
    dtype = unqualified(dtype)
    if not types.integral(dtype):
        return unmodeled(dtype, "non-integral constant result is not implemented", coord)
    if dtype == "bool":
        return known(dtype, int(value != 0), coord)
    if types.unsigned(dtype):
        return known(dtype, value % (1 << types.width(dtype)), coord)
    minimum, maximum = _range(dtype, types)
    if minimum <= value <= maximum:
        return known(dtype, value, coord)
    return not_constant(dtype, "signed integral overflow", coord)


def unary_fact(operator, operand, promoted_type, result_type, types, coord=None):
    """Evaluate a typed builtin integral unary operator after Sema."""
    if coord is None and operand is not None:
        coord = operand.coord
    if operator not in ("+", "-", "~", "!"):
        return unmodeled(result_type, "constant unary operator is not implemented", coord)
    operand = converted_fact(operand, promoted_type, types, coord)
    if operand.status == FLOATING and operator in ("+", "-"):
        return floating(result_type, -operand.value if operator == "-" else operand.value, coord)
    if operand.status != KNOWN:
        return _propagate(operand, result_type, coord)
    if operator == "+":
        return _result(operand.value, result_type, types, coord)
    if operator == "-":
        return _result(-operand.value, result_type, types, coord)
    if operator == "!":
        return _result(int(operand.value == 0), result_type, types, coord)
    return _result(~operand.value, result_type, types, coord)


def _logical_fact(operator, lhs, rhs, lhs_type, rhs_type, result_type, types, coord):
    lhs = converted_fact(lhs, lhs_type, types, coord)
    if lhs.status != KNOWN:
        # A nonconstant LHS is always evaluated. An unmodeled LHS might be a
        # constant that short-circuits the RHS, even if RHS is NOT_CONSTANT.
        return _propagate(lhs, result_type, coord)
    truth = lhs.value != 0
    if operator == "&&" and not truth or operator == "||" and truth:
        return _result(int(truth), result_type, types, coord)
    rhs = converted_fact(rhs, rhs_type, types, coord)
    if rhs.status != KNOWN:
        return _propagate(rhs, result_type, coord)
    return _result(int(rhs.value != 0), result_type, types, coord)


def conditional_fact(condition, consequent, alternative, result_type, types, coord=None):
    """Prove only the selected integral arm, after both arms passed Sema."""
    condition = converted_fact(condition, 'bool', types, coord)
    if condition.status != KNOWN:
        return _propagate(condition, result_type, coord)
    selected = consequent if condition.value else alternative
    return converted_fact(selected, result_type, types, coord)


def _floating_binary(operator, left, right, result_type, types, coord):
    if operator in ("==", "!=", "<", "<=", ">", ">="):
        return _result(int(left.compare(operator, right)), result_type, types, coord)
    if operator == "/" and not right:
        return not_constant(result_type, "floating division by zero", coord)
    if operator not in ("+", "-", "*", "/"):
        return unmodeled(result_type, "this operator has no floating operands", coord)
    return floating(result_type, floating_constants.binary(operator, left, right), coord)


def binary_fact(operator, lhs, rhs, lhs_type, rhs_type, result_type, types, coord=None):
    """Evaluate integral operands using parser-selected conversion types.

    Both facts can be constructed before this call, but constant-evaluation
    failures are inert facts. Logical short-circuiting suppresses an unevaluated
    fact; static well-formedness remains the parser's separate responsibility.
    """
    if coord is None and lhs is not None:
        coord = lhs.coord
    if operator in ("&&", "||"):
        return _logical_fact(operator, lhs, rhs, lhs_type, rhs_type, result_type, types, coord)
    if operator not in ("+", "-", "*", "/", "%", "<<", ">>", "&", "|", "^",
                        "==", "!=", "<", "<=", ">", ">="):
        return unmodeled(result_type, "constant binary operator is not implemented", coord)
    lhs = converted_fact(lhs, lhs_type, types, coord)
    rhs = converted_fact(rhs, rhs_type, types, coord)
    # These operators evaluate both operands. Either proven nonconstant
    # operand suffices, even if evaluation of the other is not yet modeled.
    for fact in (lhs, rhs):
        if fact.status == NOT_CONSTANT:
            return _propagate(fact, result_type, coord)
    if lhs.status == rhs.status == FLOATING:
        return _floating_binary(operator, lhs.value, rhs.value, result_type, types, coord)
    for fact in (lhs, rhs):
        if fact.status != KNOWN:
            return _propagate(fact, result_type, coord)
    left, right = lhs.value, rhs.value
    if operator == "+":
        value = left + right
    elif operator == "-":
        value = left - right
    elif operator == "*":
        value = left * right
    elif operator in ("/", "%"):
        if right == 0:
            return not_constant(result_type, "integral division or remainder by zero", coord)
        quotient = abs(left) // abs(right)
        if (left < 0) != (right < 0):
            quotient = -quotient
        minimum, maximum = _range(lhs_type, types)
        if not minimum <= quotient <= maximum:
            # MIN % -1 is also undefined, even though mathematical remainder
            # zero itself would fit the signed result type.
            return not_constant(result_type, "signed integral division overflow", coord)
        value = quotient if operator == "/" else left - quotient * right
    elif operator in ("<<", ">>"):
        width = types.width(lhs_type)
        if right < 0 or right >= width:
            return not_constant(result_type, "invalid integral shift count", coord)
        if operator == ">>":
            value = left >> right  # arithmetic for a negative value
        elif types.unsigned(lhs_type):
            value = (left << right) % (1 << width)
        else:
            if left < 0:
                return not_constant(result_type, "negative signed left shift", coord)
            value = left << right
            if value >= 1 << width:
                return not_constant(result_type, "signed left shift exceeds corresponding unsigned range", coord)
            value = _wrapped(value, lhs_type, types)
    elif operator in ("&", "|", "^"):
        if operator == "&":
            value = left & right
        elif operator == "|":
            value = left | right
        else:
            value = left ^ right
    elif operator == "==":
        value = int(left == right)
    elif operator == "!=":
        value = int(left != right)
    elif operator == "<":
        value = int(left < right)
    elif operator == "<=":
        value = int(left <= right)
    elif operator == ">":
        value = int(left > right)
    else:
        value = int(left >= right)
    return _result(value, result_type, types, coord)


def integer_node(value, name, coord):
    """The C expression of a checked value of this arithmetic type. No literal has 128 bits."""
    if name not in ("__int128", "unsigned __int128") or -(1 << 63) <= value < 1 << 63:
        return c_ast.Constant("int", str(value) + _SUFFIXES.get(name, ""), coord)
    wide = c_ast.Typename(None, [], c_ast.TypeDecl(
        None, [], c_ast.IdentifierType(["unsigned", "__int128"], coord), coord), coord)
    high, low = [c_ast.Cast(wide, c_ast.Constant("int", str(value >> shift & (1 << 64) - 1) + "ull", coord), coord)
                 for shift in (64, 0)]
    return c_ast.BinaryOp("|", c_ast.BinaryOp("<<", high, c_ast.Constant("int", "64", coord), coord), low, coord)
