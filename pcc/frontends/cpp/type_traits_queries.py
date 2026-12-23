"""Target-owned truthful C++17 trivially-copyable, standard-layout and base-of queries.

N4659 [basic.types]/9 and [class]/6; scalar/array cases and a proven simple
record subset, definite nontrivial destructor/virtual cases. A class with
unmodeled special-member eligibility is explicitly unsupported, NEVER guessed
false (a user-defined default constructor alone is not a disqualifier).

`__is_standard_layout(T)` applies [class]/7 to the complete class. Classes have
at most one base here, so no base subobject occurs twice. A class with a base
of the type of a leading member has no layout yet (inheritance.py).

`__is_base_of(B, D)` is [meta.rel]: the answer ignores cv and access. A union
is no class's base, and D must be complete when the two classes differ.
"""
from pcc.frontends.cpp.classes import ClassType, require_complete
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.templates import Pattern, dependent
from pcc.frontends.cpp.types import array_type, function_type, is_enum_type, pointer_type, reference_type, unqualified


def unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.trivially-copyable-query", message, coord)


def query(parser, dtype, coord):
    plain = unqualified(dtype)
    if reference_type(plain) or function_type(plain) or plain == "void":
        return False
    if pointer_type(plain) or plain == "nullptr" or parser.types.arithmetic_operand(plain) or is_enum_type(plain):
        return True
    if array_type(plain):
        return query(parser, plain.element, coord)
    if not isinstance(plain, ClassType):
        unsupported(coord, "unmodeled type in trivially-copyable query")
    require_complete(plain, coord)
    definition = plain.definition
    destructor = definition.destructor
    if (definition.polymorphic or getattr(destructor, "destructor_user_provided", False)
            or getattr(destructor, "destructor_deleted", False)):
        return False
    from pcc.frontends.cpp.class_values import trivially_copied
    if trivially_copied(plain) and definition.scope.names.get("operator=") is None:
        # The copy constructor and destructor are trivial and not deleted, and
        # the implicit copy assignment is trivial or deleted ([class]/6).
        return True
    if (definition.base is not None or definition.constructors.overloads or destructor is not None
            or definition.scope.names.get("operator=") is not None):
        unsupported(coord, "special-member eligibility/triviality is not completely modeled for this class")
    for member in definition.members:
        # A reference's trait is false, but copying a class containing a
        # reference can still be trivial. Do not infer the class trait by
        # blindly AND-ing the field type traits.
        if reference_type(member.dtype) or not query(parser, member.dtype, coord):
            unsupported(coord, "member special-member eligibility needs a complete class proof")
    return True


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
    return (not definition.polymorphic
            and len({member.access for member in members}) <= 1
            and sum(bool(owner.definition.members) for owner in [plain, *bases]) <= 1
            and all(standard_layout(parser, dtype, coord)
                    for dtype in [*(member.dtype for member in members), *bases[:1]]))


QUERIES = {"__is_trivially_copyable": query, "__is_standard_layout": standard_layout}


def expression(parser, name, dtype, coord):
    if dependent(dtype):
        unsupported(coord, "the type of this query remains dependent")
    return parser._enum_constant_projection("bool", int(QUERIES[name](parser, dtype, coord)), coord)


def _type_operands(parser, count):
    parser._expect("(")
    previous = getattr(parser, "function_template_type_patterns", False)
    parser.function_template_type_patterns = True
    operands = []
    try:
        for index in range(count):
            if index:
                parser._expect(",")
            operands.append(parser._abstract_pointer_type(parser._type(check_lowering=False)))
    finally:
        parser.function_template_type_patterns = previous
    parser._expect(")")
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


def parse_class_query(parser, name, coord):
    from pcc.frontends.cpp.parser import Expression
    dtype, = _type_operands(parser, 1)
    if parser.template_function is not None:
        if dependent(dtype):
            return Expression(Pattern("class-query", coord, (name, dtype)), "bool")
        return _definition_value(parser, int(QUERIES[name](parser, dtype, coord)), coord)
    return expression(parser, name, dtype, coord)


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


def parse_base_of(parser, coord):
    from pcc.frontends.cpp.parser import Expression
    operands = _type_operands(parser, 2)
    if parser.template_function is not None:
        if any(map(dependent, operands)):
            return Expression(Pattern("base-of-query", coord, operands), "bool")
        return _definition_value(parser, int(base_of(parser, *operands, coord)), coord)
    return parser._enum_constant_projection("bool", int(base_of(parser, *operands, coord)), coord)


def replay_base_of(parser, operands, bindings, coord):
    from pcc.frontends.cpp.dependent_template_values import substitute_arguments
    base, derived = substitute_arguments(parser, operands, bindings)
    if dependent(base) or dependent(derived):
        unsupported(coord, "base-of query types remain dependent")
    return parser._enum_constant_projection("bool", int(base_of(parser, base, derived, coord)), coord)


def replay_class_query(parser, value, bindings, coord):
    from pcc.frontends.cpp.dependent_template_values import substitute_arguments
    name, dtype = value
    concrete, = substitute_arguments(parser, (dtype,), bindings)
    return expression(parser, name, concrete, coord)
