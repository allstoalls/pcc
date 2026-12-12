"""Target-owned truthful C++17 trivially-copyable query.

N4659 [basic.types]/9 and [class]/6; scalar/array cases and a proven simple
record subset, definite nontrivial destructor/virtual cases. A class with
unmodeled special-member eligibility is explicitly unsupported, NEVER guessed
false (a user-defined default constructor alone is not a disqualifier).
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


def expression(parser, dtype, coord):
    if dependent(dtype):
        unsupported(coord, "trivially-copyable query type remains dependent")
    return parser._enum_constant_projection("bool", int(query(parser, dtype, coord)), coord)


def parse_trivially_copyable(parser, coord):
    from pcc.frontends.cpp.parser import Expression
    parser._expect("(")
    previous = getattr(parser, "function_template_type_patterns", False)
    parser.function_template_type_patterns = True
    try:
        dtype = parser._abstract_pointer_type(parser._type(check_lowering=False))
    finally:
        parser.function_template_type_patterns = previous
    parser._expect(")")
    if parser.template_function is not None:
        if dependent(dtype):
            return Expression(Pattern("trivially-copyable-query", coord, dtype), "bool")
        # Nondependent queries are checked in their definition scope now.
        # Keep their concrete typed bool proof as an ordinary cast Pattern.
        from pcc.frontends.cpp.constants import known
        value = int(query(parser, dtype, coord))
        literal = parser._literal("int", str(value), "int", coord, value)
        return Expression(parser._convert(literal, "bool", coord), "bool",
                          constant_fact=known("bool", value, coord))
    return expression(parser, dtype, coord)


def replay_trivially_copyable(parser, dtype, bindings, coord):
    from pcc.frontends.cpp.dependent_template_values import substitute_arguments
    concrete, = substitute_arguments(parser, (dtype,), bindings)
    return expression(parser, concrete, coord)
