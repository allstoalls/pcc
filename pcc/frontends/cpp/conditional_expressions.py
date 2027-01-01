"""Typed builtin conditional/comma expressions, N4659 [expr.cond]/[expr.comma].

Sema checks both arms; the ordinary C control-flow projection evaluates only
the selected arm. Lvalue results select addresses, never copies of objects,
and so do xvalues. A class prvalue whose operands need functions is a plan
(SelectedPrvalue): the owner of its result object constructs that object in the
selected arm. Bit-fields keep their existing explicit capability boundary. Constant facts are separate
from runtime AST and do not delete an operand before its static checks.
"""

from pcc.frontends.cpp.class_result_guards import PendingClassResult, pending_node, reject_pending

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.constants import (
    KNOWN, conditional_fact, converted_fact, known,
)
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.templates import Pattern, dependent
from pcc.frontends.cpp.types import (
    PointerType, ReferenceType, const_qualified, contains_array,
    pointer_type, qualify_const, qualify_volatile, unqualified, volatile_qualified,
)


def _cast(parser, node, dtype, coord):
    target = c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord)
    return c_ast.Cast(target, node, coord)


def _address(expression, coord):
    if getattr(expression, "bit_field", False):
        raise CppDiagnostic("cpp.unsupported.classes",
                            "bit-field selection needs an address-free glvalue", coord)
    node = expression.node
    return node.expr if isinstance(node, c_ast.UnaryOp) and node.op == '*' else c_ast.UnaryOp('&', node, coord)


def _typed_pointer(parser, node, dtype, coord):
    node = _cast(parser, node, dtype, coord)
    if contains_array(dtype):
        # The generic C cast projection erases an array pointee. The existing
        # declaration owner retains that shape, also for multi-level pointers.
        name = parser._fresh_projection_name('__pcc_cpp_conditional_pointer_')
        declaration = parser._decl(name, dtype, coord, node)
        node = c_ast.StmtExpr(c_ast.Compound([declaration, c_ast.ID(name, coord)], coord), coord)
    return node


def _lvalue_type(first, second):
    if not (first.lvalue or first.assignment_result) or not (second.lvalue or second.assignment_result):
        return None
    a, b = unqualified(first.dtype), unqualified(second.dtype)
    if a != b:
        return None
    if volatile_qualified(first.dtype) or volatile_qualified(second.dtype):
        a = qualify_volatile(a)
    return qualify_const(a) if const_qualified(first.dtype) or const_qualified(second.dtype) else a


def _discarded_fact(parser, expression, coord):
    # Discarding a nonvolatile named object does not read its stored value.
    # A reference binding itself may need evaluation; do not mint that proof.
    if (expression.lvalue and expression.symbol is not None
            and expression.symbol.kind == 'value'
            and not isinstance(expression.symbol.dtype, ReferenceType)):
        return known('int', 0, coord)
    if expression.discarded_known and expression.discarded_node is None:
        return known('int', 0, coord)
    if expression.discarded_fact is not None:
        return expression.discarded_fact
    return parser._constant_fact(expression)


def _discarded_node(parser, expression, coord):
    if expression.discarded_known:
        return (expression.discarded_node if expression.discarded_node is not None
                else c_ast.Constant('int', '0', coord))
    if expression.lvalue:
        # Volatile objects have no C projection. [expr]/12 does not apply
        # lvalue-to-rvalue conversion here, including to an uninitialized int.
        return _cast(parser, _address(expression, coord), 'void', coord)
    return parser._discarded_value_node(expression)


def _sequence_fact(parser, first, second, dtype, coord):
    first = _discarded_fact(parser, first, coord)
    if first.status != KNOWN:
        # Reuse the fact propagation rules without inventing a runtime fold.
        return conditional_fact(first, second, second, dtype, parser.types, coord)
    return converted_fact(second, dtype, parser.types, coord)


class SelectedPrvalue(PendingClassResult):
    """`c ? a : b` as a prvalue of a class that is not copied trivially."""

    def __init__(self, dtype, condition, consequent, alternative, coord):
        self.dtype, self.condition, self.coord = dtype, condition, coord
        self.arms = consequent, alternative

    def emit_into(self, parser, destination, coord):
        """Construct the result object at `destination` in the selected arm."""
        from pcc.frontends.cpp.class_result_lifetimes import construct
        consequent, alternative = (
            c_ast.Compound([construct(parser, arm, self.dtype, destination, coord)], coord) for arm in self.arms)
        return c_ast.If(self.condition, consequent, alternative, coord)


class SequencedPrvalue(PendingClassResult):
    """`a, b` where b is a prvalue of a class that is not copied trivially."""

    def __init__(self, dtype, discarded, result, coord):
        self.dtype, self.discarded, self.result, self.coord = dtype, discarded, result, coord

    def emit_into(self, parser, destination, coord):
        from pcc.frontends.cpp.class_result_lifetimes import construct
        return c_ast.Compound([self.discarded, construct(parser, self.result, self.dtype, destination, coord)], coord)


def _class_operand(parser, operand, dtype, coord):
    """This operand as a prvalue of class `dtype`: its C value, or a plan that constructs it."""
    from pcc.frontends.cpp.class_result_prvalues import converted
    from pcc.frontends.cpp.class_values import available, converted_value, same_class_value
    from pcc.frontends.cpp.conversion_functions import converted as from_function, object_lvalue
    from pcc.frontends.cpp.parser import Expression
    operand = from_function(parser, operand, dtype, coord)
    if available(parser, dtype):
        if operand.assignment_result:
            from pcc.frontends.cpp.assignment_results import lvalue
            operand = lvalue(parser, operand, coord)
        value = same_class_value(parser, operand, dtype)
        if value is None:
            value = converted_value(parser, operand, dtype, coord)
        if value is not None:
            return Expression(value, dtype)
    if pending_node(operand.node) and unqualified(operand.dtype) is dtype:
        return operand
    return converted(parser, dtype, [parser._decay_array(operand)], coord, copy_initialization=True)


def _class_value(parser, condition, consequent, alternative, coord):
    """[expr.cond]/6: operands of one class type, not both lvalues, give a prvalue."""
    from pcc.frontends.cpp.class_values import value
    from pcc.frontends.cpp.empty_values import empty_value
    from pcc.frontends.cpp.parser import Expression
    if parser.template_function is not None:
        return None
    dtype = unqualified(consequent.dtype)
    if empty_value(dtype) and not pending_node(consequent.node) and not pending_node(alternative.node):
        return value(c_ast.TernaryOp(condition, consequent.node, alternative.node, coord), dtype, coord)
    first, second = (_class_operand(parser, operand, dtype, coord) for operand in (consequent, alternative))
    if not pending_node(first.node) and not pending_node(second.node):
        return value(c_ast.TernaryOp(condition, first.node, second.node, coord), dtype, coord)
    parser.has_class_result_plans = True
    return Expression(SelectedPrvalue(dtype, condition, first, second, coord), dtype)


def _to_class(parser, consequent, alternative, coord):
    """[expr.cond]/4: the operand that converts to the class type of the other one, converted."""
    from pcc.frontends.cpp.class_temporaries import takes
    from pcc.frontends.cpp.conversion_functions import object_lvalue, select
    from pcc.frontends.cpp.inheritance import derived_to_base

    def possible(source, target):
        wanted = unqualified(target.dtype)
        if not is_class_type(wanted):
            return False
        if is_class_type(source.dtype) and derived_to_base(source.dtype, wanted):
            return not const_qualified(source.dtype) or const_qualified(target.dtype)
        source = parser._decay_array(source)
        return bool(is_class_type(source.dtype) and select(source.dtype, wanted, parser.types, lvalue=object_lvalue(source))
                    or takes(source, wanted, parser.types))
    first, second = possible(consequent, alternative), possible(alternative, consequent)
    if first and second:
        raise CppDiagnostic('cpp.invalid-operands', 'each conditional operand converts to the type of the other', coord)
    if first:
        return _class_operand(parser, consequent, unqualified(alternative.dtype), coord), alternative
    if second:
        return consequent, _class_operand(parser, alternative, unqualified(consequent.dtype), coord)
    return consequent, alternative


def _to_scalar(parser, consequent, alternative, coord):
    """[expr.cond]/4.3: a class operand becomes the type of the other, scalar one."""
    from pcc.frontends.cpp.class_temporaries import converts
    from pcc.frontends.cpp.conversion_functions import converted, object_lvalue, select
    swapped = is_class_type(alternative.dtype)
    held, scalar = (alternative, consequent) if swapped else (consequent, alternative)
    scalar = parser._decay_array(scalar)
    target = unqualified(scalar.dtype)
    if select(held.dtype, target, parser.types, lvalue=object_lvalue(held)):
        if converts(target, unqualified(held.dtype), scalar.lvalue, parser.types, scalar.null_pointer):
            raise CppDiagnostic('cpp.invalid-operands', 'each conditional operand converts to the type of the other', coord)
        held = parser._convert(converted(parser, held, target, coord), target, coord)
        from pcc.frontends.cpp.parser import Expression
        held = Expression(held, target)
    return (scalar, held) if swapped else (held, scalar)


def conditional_expression(parser, condition, consequent, alternative, coord):
    result = _conditional(parser, condition, consequent, alternative, coord)
    operands = consequent, alternative
    if (any([operand.temporary_object is not None for operand in operands])
            and all([operand.temporary_object is not None or operand.xvalue_object is not None for operand in operands])
            and unqualified(consequent.dtype) == unqualified(alternative.dtype)):
        from pcc.frontends.cpp.class_temporaries import SelectedObject
        result.temporary_object = SelectedObject
    return result


def _conditional(parser, condition, consequent, alternative, coord):
    reject_pending('conditional expression', coord, condition)
    from pcc.frontends.cpp.parser import Expression

    if (consequent.xvalue_object is not None and alternative.xvalue_object is not None
            and _lvalue_type(consequent.xvalue_object, alternative.xvalue_object) is not None):
        # [expr.cond]/5: an xvalue, which refers to the selected object.
        from pcc.frontends.cpp.references import xvalue
        return xvalue(_conditional(parser, condition, consequent.xvalue_object, alternative.xvalue_object, coord), coord)
    condition_node = parser._convert(condition, 'bool', coord, contextual=True)
    parser._require_value(consequent, allow_void=True, allow_class=True)
    parser._require_value(alternative, allow_void=True, allow_class=True)
    operands = [condition, consequent, alternative]
    from pcc.frontends.cpp.exceptions import conditional_operand
    if consequent.throws and unqualified(alternative.dtype) != 'void':
        consequent = conditional_operand(parser, consequent, alternative, coord)
    elif alternative.throws and unqualified(consequent.dtype) != 'void':
        alternative = conditional_operand(parser, alternative, consequent, coord)
    if dependent(consequent.dtype) or dependent(alternative.dtype):
        return Expression(Pattern('conditional', coord, children=operands), None,
                          consequent.lvalue and alternative.lvalue)

    first, second = unqualified(consequent.dtype), unqualified(alternative.dtype)
    lvalue_dtype = _lvalue_type(consequent, alternative)
    if first == 'void' or second == 'void':
        if first != second:
            raise CppDiagnostic('cpp.invalid-operands', 'conditional void operands must both have type void', coord)
        dtype = 'void'
        lvalue_dtype = None
    elif lvalue_dtype is not None:
        if consequent.assignment_result or alternative.assignment_result:
            raise CppDiagnostic('cpp.unsupported.references',
                                'conditional assignment-result lvalues require address-preserving lowering', coord)
        dtype = lvalue_dtype
    else:
        if is_class_type(first) != is_class_type(second):
            consequent, alternative = _to_scalar(parser, consequent, alternative, coord)
            first, second = unqualified(consequent.dtype), unqualified(alternative.dtype)
        if is_class_type(first) or is_class_type(second):
            if first != second:
                consequent, alternative = _to_class(parser, consequent, alternative, coord)
            if unqualified(consequent.dtype) == unqualified(alternative.dtype):
                value = _class_value(parser, condition_node, consequent, alternative, coord)
                if value is not None:
                    return value
            else:
                raise CppDiagnostic('cpp.invalid-operands', 'incompatible conditional operands', coord)
            raise CppDiagnostic('cpp.unsupported.class-conversions',
                                'conditional class conversions/materialization are not implemented', coord)
        consequent, alternative = parser._decay_array(consequent), parser._decay_array(alternative)
        first, second = unqualified(consequent.dtype), unqualified(alternative.dtype)
        if first == second:
            dtype = first
        elif (first == 'nullptr' and alternative.null_pointer
              or second == 'nullptr' and consequent.null_pointer):
            dtype = 'nullptr'
        elif pointer_type(first) or pointer_type(second):
            dtype = parser._composite_pointer_type(consequent, alternative, coord)
        elif parser.types.arithmetic_operand(first) and parser.types.arithmetic_operand(second):
            from pcc.frontends.cpp.bit_fields import promoted
            consequent, alternative = promoted(parser, consequent, coord), promoted(parser, alternative, coord)
            dtype = parser.types.common(consequent.dtype, alternative.dtype)
        else:
            raise CppDiagnostic('cpp.invalid-operands', 'incompatible conditional operands', coord)

    fact = conditional_fact(parser._constant_fact(condition), parser._constant_fact(consequent),
                            parser._constant_fact(alternative), dtype, parser.types, coord)
    if parser.template_function is not None:
        return Expression(Pattern('conditional', coord, children=operands), dtype,
                          lvalue_dtype is not None, constant_fact=fact)

    if lvalue_dtype is not None and (consequent.by_value or alternative.by_value):
        # An inline constant without an object has only a value. A use of the
        # result's address is found like that of the constant itself.
        from pcc.frontends.cpp.static_data_members import used_by_value
        node = _cast(parser, c_ast.TernaryOp(condition_node, consequent.node, alternative.node, coord), dtype, coord)
        return used_by_value(parser, Expression(
            node, dtype, True, constant_fact=fact, discarded_known=True,
            discarded_node=_cast(parser, condition_node, 'void', coord),
            discarded_fact=parser._constant_fact(condition)))

    if lvalue_dtype is not None:
        pointer = PointerType(dtype)
        selected = c_ast.TernaryOp(condition_node, _address(consequent, coord),
                                  _address(alternative, coord), coord)
        selected = _typed_pointer(parser, selected, pointer, coord)
        discarded = _cast(parser, c_ast.TernaryOp(
            condition_node, _discarded_node(parser, consequent, coord),
            _discarded_node(parser, alternative, coord), coord), 'void', coord)
        discard_fact = conditional_fact(parser._constant_fact(condition),
                                        _discarded_fact(parser, consequent, coord),
                                        _discarded_fact(parser, alternative, coord),
                                        'int', parser.types, coord)
        return Expression(c_ast.UnaryOp('*', selected, coord), dtype, True,
                          constant_fact=fact, discarded_known=True,
                          discarded_node=discarded, discarded_fact=discard_fact)

    def converted(operand):
        # [expr.cond]/7.5 permits nullptr_t with a null pointer constant. It
        # does not introduce an ordinary int-to-nullptr_t conversion elsewhere.
        if dtype == 'nullptr' and unqualified(operand.dtype) != 'nullptr':
            return _cast(parser, operand.node, dtype, coord)
        return parser._convert(operand, dtype, coord, force=dtype == 'void')

    node = c_ast.TernaryOp(condition_node, converted(consequent), converted(alternative), coord)
    # C's conditional arithmetic promotions must not erase C++ bool/char/enum
    # identity; its generic void result also must not escape as an integer.
    node = (_typed_pointer(parser, node, dtype, coord) if pointer_type(dtype)
            else _cast(parser, node, dtype, coord))
    # A compound nullptr_t result is not an effect-free null literal proof for
    # namespace static initialization. Its dtype suffices for value conversion.
    return Expression(node, dtype, constant_fact=fact)


def _discarded_operand(parser, expression, coord):
    """The C expression of a left operand, which can be a class prvalue."""
    if pending_node(expression.node):
        from pcc.frontends.cpp.class_temporaries import materialize
        _held, construction = materialize(parser, expression, coord)
        return construction
    return _discarded_node(parser, expression, coord)


def comma_expression(parser, first, second, coord):
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.types import is_enum_type
    if any(is_class_type(operand.dtype) or is_enum_type(unqualified(operand.dtype)) for operand in (first, second)):
        from pcc.frontends.cpp.operators import call
        called = call(parser, ',', (first, second), coord)
        if called is not None:
            return called
    if pending_node(second.node):
        dtype = unqualified(second.dtype)
        return Expression(SequencedPrvalue(dtype, _discarded_operand(parser, first, coord), second, coord), dtype)
    if pending_node(first.node):
        from pcc.frontends.cpp.class_temporaries import through_object
        return through_object(parser, first, coord, lambda held: comma_expression(parser, held, second, coord))
    if second.xvalue_object is not None or second.temporary_object is not None:
        return _comma_with_object(parser, first, second, coord)
    parser._require_value(first, allow_void=True, allow_class=True)
    parser._require_value(second, allow_void=True, allow_class=True)
    fact = _sequence_fact(parser, first, parser._constant_fact(second), second.dtype, coord)
    if parser.template_function is not None:
        return Expression(Pattern('comma', coord, children=[first, second]), second.dtype,
                          second.lvalue, assignment_result=second.assignment_result, constant_fact=fact)
    discarded = _discarded_node(parser, first, coord)
    if second.lvalue:
        pointer = PointerType(second.dtype)
        selected = c_ast.ExprList([discarded, _address(second, coord)], coord)
        selected = _typed_pointer(parser, selected, pointer, coord)
        discard_plan = c_ast.ExprList([discarded, _discarded_node(parser, second, coord)], coord)
        discard_fact = _sequence_fact(parser, first, _discarded_fact(parser, second, coord), 'int', coord)
        return Expression(c_ast.UnaryOp('*', selected, coord), second.dtype, True,
                          constant_fact=fact, discarded_known=True,
                          discarded_node=discard_plan, discarded_fact=discard_fact)
    return Expression(c_ast.ExprList([discarded, second.node], coord), second.dtype,
                      assignment_result=second.assignment_result, constant_fact=fact)


def _comma_with_object(parser, first, second, coord):
    """An xvalue result, or one whose temporary object a reference can extend. `first` comes before that object."""
    from copy import copy
    from pcc.frontends.cpp.references import object_of_xvalue, xvalue
    kept = second.temporary_object
    if second.xvalue_object is not None:
        result = xvalue(comma_expression(parser, first, object_of_xvalue(second), coord), coord)
    else:
        plain = copy(second)
        plain.temporary_object = None
        result = comma_expression(parser, first, plain, coord)
    if kept is not None:
        from pcc.frontends.cpp.class_temporaries import kept_object
        operand, inner, use = kept_object(second, coord)
        result.temporary_object = comma_expression(parser, first, operand, coord), inner, use
    return result


def expression_sequence(parser, template_argument=False):
    """Full expression grammar for a ?: middle operand or parentheses."""
    result = parser._expression(template_argument=template_argument)
    while parser._peek().value == ',':
        comma = parser.cursor.take()
        following = parser._expression(template_argument=template_argument)
        result = comma_expression(parser, result, following, comma.coord)
    return result
