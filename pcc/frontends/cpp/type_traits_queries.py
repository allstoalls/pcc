"""The compiler's answers to questions about types: `__is_enum(T)`, `__is_base_of(B, D)` and others.

N4659 [meta.unary.cat], [meta.unary.prop], [meta.rel]. <type_traits> names them, and a program
can too. The answers about initialization, assignment and destruction are those of
initialization_queries.py.

`__is_trivially_copyable(T)` applies [basic.types]/9 and [class]/6.

`__is_standard_layout(T)` applies [class]/7 to the complete class. Classes have
at most one base here, so no base subobject occurs twice. A class with a base
of the type of a leading member has no layout yet (inheritance.py).

`__is_base_of(B, D)` is [meta.rel]: the answer ignores cv and access. A union
is no class's base, and D must be complete when the two classes differ.

`__underlying_type(E)` is a type.
"""
from pcc.frontends.cpp import initialization_queries as initialization
from pcc.frontends.cpp.classes import ClassType, require_complete
from pcc.frontends.cpp.data_member_pointers import data_pointer
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.templates import Pattern, dependent
from pcc.frontends.cpp.types import (
    array_type, function_type, is_enum_type, member_pointer_type, reference_type, unqualified,
)


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.type-query", message, coord)


def _elements(dtype):
    while array_type(dtype):
        dtype = dtype.element
    return unqualified(dtype)


def trivially_copyable(parser, dtype, coord):
    plain = _elements(dtype)
    if reference_type(plain) or function_type(plain) or plain == "void":
        return False
    return not isinstance(plain, ClassType) or initialization.trivially_copyable(parser, plain, coord)


def standard_layout(parser, dtype, coord):
    plain = unqualified(dtype)
    if array_type(plain):
        return standard_layout(parser, plain.element, coord)
    if reference_type(plain) or function_type(plain) or plain == "void":
        return False
    if not isinstance(plain, ClassType):
        return True
    require_complete(plain, coord)
    from pcc.frontends.cpp.inheritance import base_chain
    definition, bases = plain.definition, base_chain(plain)
    members = definition.members
    return (not definition.dynamic
            and len({member.access for member in members}) <= 1
            and sum(bool(owner.definition.members) for owner in [plain, *bases]) <= 1
            and all(standard_layout(parser, dtype, coord)
                    for dtype in [*(member.dtype for member in members),
                                  *(specifier.dtype for specifier in definition.bases)]))


def _class_fact(fact):
    """A question that is false for every type that is no class."""
    def answer(parser, dtype, coord):
        plain = unqualified(dtype)
        return isinstance(plain, ClassType) and bool(fact(parser, plain, coord))
    return answer


def _definition(dtype, coord):
    return initialization._complete(dtype, coord)


def _virtual_destructor(parser, dtype, coord):
    from pcc.frontends.cpp.virtual_functions import overridden_destructor
    definition = _definition(dtype, coord)
    # An implicitly declared destructor is virtual if that of a base is ([class.dtor]/10).
    return getattr(definition.destructor, "method_virtual", False) or overridden_destructor(definition) is not None


def _empty(parser, dtype, coord):
    from pcc.frontends.cpp.inheritance import is_empty_class
    return not dtype.is_union and _definition(dtype, coord) and is_empty_class(dtype)


def _aggregate(parser, dtype, coord):
    if array_type(dtype):
        return True
    plain = unqualified(dtype)
    return isinstance(plain, ClassType) and _definition(plain, coord).aggregate


def _trivial(parser, dtype, coord):
    made = initialization.constructed(parser, _elements(dtype), (), coord)
    return trivially_copyable(parser, dtype, coord) and made is not None and made.trivial


def _operation(question):
    """The queries of one operation: it is well-formed, cannot throw, and is trivial."""
    def ask(accept):
        def answer(parser, *operands):
            operation = question(parser, *operands)
            return operation is not None and accept(operation)
        return answer
    return (ask(lambda operation: True), ask(lambda operation: operation.nonthrowing),
            ask(lambda operation: operation.trivial))


_CONSTRUCTIBLE = _operation(lambda parser, dtype, *rest: initialization.constructed(parser, dtype, rest[:-1], rest[-1]))
_ASSIGNABLE, _CONVERTIBLE = _operation(initialization.assigned), _operation(initialization.returned)
_DESTRUCTIBLE = _operation(initialization.destroyed)


def base_of(parser, base, derived, coord):
    base, derived = unqualified(base), unqualified(derived)
    if (not isinstance(base, ClassType) or not isinstance(derived, ClassType)
            or base.is_union or derived.is_union):
        return False
    if base is derived:
        return True
    require_complete(derived, coord)
    from pcc.frontends.cpp.inheritance import is_proper_base
    return is_proper_base(base, derived)


# Each name with its answer and the number of types that it takes; None for one or more.
QUERIES = {
    "__is_trivially_copyable": (trivially_copyable, 1), "__is_standard_layout": (standard_layout, 1),
    "__is_trivial": (_trivial, 1), "__is_aggregate": (_aggregate, 1),
    "__is_enum": (lambda parser, dtype, coord: is_enum_type(dtype), 1),
    "__is_function": (lambda parser, dtype, coord: function_type(dtype), 1),
    "__is_member_pointer": (lambda parser, dtype, coord: member_pointer_type(dtype), 1),
    "__is_member_object_pointer": (lambda parser, dtype, coord: data_pointer(dtype), 1),
    "__is_member_function_pointer": (
        lambda parser, dtype, coord: member_pointer_type(dtype) and not data_pointer(dtype), 1),
    "__is_union": (_class_fact(lambda parser, dtype, coord: dtype.is_union), 1),
    "__is_class": (_class_fact(lambda parser, dtype, coord: not dtype.is_union), 1),
    "__is_empty": (_class_fact(_empty), 1),
    "__is_final": (_class_fact(lambda parser, dtype, coord: _definition(dtype, coord) and dtype.is_final), 1),
    "__is_polymorphic": (_class_fact(lambda parser, dtype, coord: _definition(dtype, coord).polymorphic), 1),
    "__has_virtual_destructor": (_class_fact(_virtual_destructor), 1),
    "__is_abstract": (_class_fact(lambda parser, dtype, coord: _definition(dtype, coord).abstract), 1),
    "__is_destructible": (_DESTRUCTIBLE[0], 1), "__is_nothrow_destructible": (_DESTRUCTIBLE[1], 1),
    "__is_trivially_destructible": (_DESTRUCTIBLE[2], 1),
    "__is_constructible": (_CONSTRUCTIBLE[0], None), "__is_nothrow_constructible": (_CONSTRUCTIBLE[1], None),
    "__is_trivially_constructible": (_CONSTRUCTIBLE[2], None),
    "__is_assignable": (_ASSIGNABLE[0], 2), "__is_nothrow_assignable": (_ASSIGNABLE[1], 2),
    "__is_trivially_assignable": (_ASSIGNABLE[2], 2),
    "__is_convertible": (_CONVERTIBLE[0], 2), "__is_nothrow_convertible": (_CONVERTIBLE[1], 2),
    "__is_base_of": (base_of, 2),
}


def _value(parser, name, operands, coord):
    return int(bool(QUERIES[name][0](parser, *operands, coord)))


def _type_operands(parser, name, coord):
    from pcc.frontends.cpp.variadic_templates import reject_expansion
    count = QUERIES[name][1]
    parser._expect("(")
    previous = getattr(parser, "function_template_type_patterns", False)
    parser.function_template_type_patterns = True
    operands = []
    try:
        while True:
            operands.append(parser._abstract_pointer_type(parser._type(check_lowering=False)))
            if parser._peek().value == "...":
                reject_expansion(parser)
            if parser._accept(",") is None:
                break
    finally:
        parser.function_template_type_patterns = previous
    parser._expect(")")
    if not operands or count is not None and len(operands) != count:
        raise CppDiagnostic("cpp.template-argument-count", name + " takes " + (
            "one or more types" if count is None else str(count) + " type" + "s" * (count > 1)), coord)
    return tuple(operands)


def _definition_value(parser, value, coord):
    """A nondependent query in a template definition, checked in its scope now.

    Its concrete typed bool proof is kept as an ordinary cast Pattern.
    """
    from pcc.frontends.cpp.constants import known
    from pcc.frontends.cpp.parser import Expression
    literal = parser._literal("int", str(value), "int", coord, value)
    return Expression(parser._convert(literal, "bool", coord), "bool",
                      constant_fact=known("bool", value, coord))


def parse(parser, name, coord):
    from pcc.frontends.cpp.parser import Expression
    operands = _type_operands(parser, name, coord)
    if parser.template_function is not None:
        if any(map(dependent, operands)):
            return Expression(Pattern("type-query", coord, (name, operands)), "bool")
        return _definition_value(parser, _value(parser, name, operands, coord), coord)
    return _expression(parser, name, operands, coord)


def _expression(parser, name, operands, coord):
    if any(map(dependent, operands)):
        unsupported(coord, "the types of this query remain dependent")
    return parser._enum_constant_projection("bool", _value(parser, name, operands, coord), coord)


def replay(parser, value, bindings, coord):
    from pcc.frontends.cpp.dependent_template_values import substitute_arguments
    name, operands = value
    return _expression(parser, name, substitute_arguments(parser, operands, bindings), coord)


def underlying_type(parser):
    """`__underlying_type(E)`, which [meta.trans.other] makes the type of the enumeration E."""
    from pcc.frontends.cpp.enums import EnumType
    token = parser._expect("__underlying_type")
    parser._expect("(")
    dtype = unqualified(parser._abstract_pointer_type(parser._type(check_lowering=False)))
    parser._expect(")")
    if dependent(dtype):
        unsupported(token.coord, "the underlying type of a dependent type is implemented where it is instantiated")
    if not isinstance(dtype, EnumType):
        raise CppDiagnostic("cpp.invalid-underlying-type", "only an enumeration has an underlying type", token.coord)
    if not dtype.defined and not dtype.fixed:
        raise CppDiagnostic("cpp.incomplete-enum", "the enumeration is not complete here", token.coord)
    return dtype.underlying
