"""`constexpr` objects of a block, N4659 [dcl.constexpr]/1,9 and [expr.const]/2.7.

Such an object is implicitly const and its initializer is a constant
expression. Its value is therefore known to later constant expressions, also
for a floating type. Arithmetic, enumeration, pointer and class objects are
implemented, and arrays of them. `static constexpr`
objects have static storage (local_statics.py).
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import (
    ReferenceType, array_type, is_enum_type, member_pointer_type, pointer_type, qualify_const, unqualified,
)


def ahead(parser):
    """Whether the block declaration here has `constexpr` among its first specifiers."""
    tokens, index = parser.cursor.tokens, parser.cursor.position
    while tokens[index].value in ("const", "static"):
        index += 1
    return tokens[index].value == "constexpr"


def parse(parser, for_init):
    token = parser._peek()
    if parser.template_function is not None or for_init:
        raise CppDiagnostic("cpp.unsupported.constexpr-objects",
                            "a constexpr object is not implemented in this declaration", token.coord)
    start = parser.cursor.position
    specifiers = take_specifiers(parser)
    constant = "const" in specifiers  # In `const char *p` it qualifies the pointee.
    if "static" in specifiers:
        from pcc.frontends.cpp.local_statics import declare
        return declare(parser, token, constexpr=True, constant=constant, start=start)
    from pcc.frontends.cpp.placeholder_types import ahead as placeholder_ahead, deduced_type
    dtype = deduced_type(parser) if placeholder_ahead(parser) else parser._type()
    if constant:
        dtype = qualify_const(dtype)
    declarations = [_object(parser, dtype)]
    while parser._accept(","):
        declarations.append(_object(parser, dtype))
    parser._expect(";")
    return declarations


def take_specifiers(parser):
    """Take the leading `const`, `static` and `constexpr`, and return them."""
    seen = set()
    while parser._peek().value in ("const", "static", "constexpr"):
        token = parser.cursor.take()
        if token.value in seen:
            raise CppDiagnostic("cpp.duplicate-specifier", "duplicate '" + token.value + "'", token.coord)
        seen.add(token.value)
    return seen


def object_type(parser, dtype, coord):
    """The const type of a constexpr object, if objects of this type are implemented."""
    scalar = (parser.types.arithmetic_operand(dtype) or is_enum_type(dtype) or pointer_type(dtype)
              or member_pointer_type(dtype))
    if isinstance(dtype, ReferenceType) or array_type(dtype) or not scalar:
        raise CppDiagnostic("cpp.unsupported.constexpr-objects",
                            "constexpr objects are implemented for arithmetic, enumeration, pointer and class types only",
                            coord)
    return qualify_const(dtype)


def initializer(parser, dtype, coord):
    """The constant initializer ahead, and the fact that a read of the object has."""
    if parser._peek().value not in ("=", "{", "("):
        raise CppDiagnostic("cpp.invalid-constexpr-object", "a constexpr object requires an initializer", coord)
    from pcc.frontends.cpp.objects import static_initializer
    return static_initializer(parser, dtype, coord)


def class_object(parser, name, dtype, c_name, jump_entry="initialized"):
    """The declaration of a constexpr object of class type, whose initializer is ahead."""
    from pcc.frontends.cpp.inline_variables import constant_object
    dtype = qualify_const(dtype)
    parser._check_object_type(dtype, name.coord, initialized=True)
    symbol = parser.scope.declare(Symbol(name.value, "value", name.coord, dtype=dtype, c_name=c_name))
    symbol.jump_entry = jump_entry  # The initializer can name the object, whose address is a constant if it is static.
    node = constant_object(parser, symbol, dtype)
    symbol.constexpr_object = symbol.initialization_complete = True
    parser.lowered.publish(symbol, node)
    return parser._decl(symbol.c_name, dtype, name.coord, node)


def constant_array(parser, symbol):
    """The C initializer of the constexpr array `symbol`, whose initializer is ahead and can complete its type."""
    from pcc.frontends.cpp.arrays import element_type
    from pcc.frontends.cpp.class_arrays import static_construction
    from pcc.frontends.cpp.constant_objects import evaluated
    from pcc.frontends.cpp.dynamic_initialization import NotStatic
    from pcc.frontends.cpp.objects import check_static_array, static_array_initializer
    dtype, coord = symbol.dtype, symbol.coord
    if static_construction(dtype, coord):
        if unqualified(element_type(dtype)).definition.calls_destructor():  # [basic.types]/10
            raise CppDiagnostic("cpp.invalid-constexpr-object",
                                "the elements of a constexpr array require a trivial destructor", coord)
        return evaluated(parser, symbol, dtype, complete=True)
    if parser._peek().value not in ("=", "{"):
        raise CppDiagnostic("cpp.invalid-constexpr-object", "a constexpr object requires an initializer", coord)
    check_static_array(parser, dtype, True, coord)
    try:
        node, symbol.dtype = static_array_initializer(parser, dtype, coord)
    except NotStatic as error:
        if not error.proven:
            raise
        raise CppDiagnostic("cpp.invalid-constexpr-object", "the initializer of a constexpr array is not a constant "
                            "expression", error.coord)
    return node


def array_object(parser, name, dtype, c_name, jump_entry="initialized"):
    """The declaration of a constexpr array, whose initializer is ahead."""
    symbol = parser.scope.declare(Symbol(name.value, "value", name.coord, dtype=qualify_const(dtype), c_name=c_name))
    symbol.jump_entry = jump_entry
    node = constant_array(parser, symbol)
    symbol.constexpr_object = symbol.initialization_complete = True
    parser.lowered.publish(symbol, node)
    return parser._decl(symbol.c_name, symbol.dtype, name.coord, node)


def reference(parser, name, dtype):
    """A constexpr reference, whose initializer is ahead. Its name denotes the object, so it has no storage."""
    from pcc.frontends.cpp.static_references import bind_constant
    if parser._peek().value not in ("=", "{", "("):
        raise CppDiagnostic("cpp.invalid-constexpr-object", "a constexpr reference requires an initializer", name.coord)
    symbol = parser.scope.declare(Symbol(name.value, "value", name.coord, dtype=dtype))
    bind_constant(parser, symbol)
    symbol.jump_entry = "initialized"
    return c_ast.EmptyStatement(name.coord)


def _object(parser, dtype):
    name, dtype = parser._declarator(dtype, allow_class_element=True)
    if is_class_type(dtype):
        return class_object(parser, name, dtype, parser._object_projection_name(name.value))
    if array_type(dtype):
        return array_object(parser, name, dtype, parser._object_projection_name(name.value))
    if isinstance(dtype, ReferenceType):
        return reference(parser, name, dtype)
    dtype = object_type(parser, dtype, name.coord)
    parser._check_object_type(dtype, name.coord, initialized=True)
    symbol = parser.scope.declare(Symbol(name.value, "value", name.coord, dtype=dtype,
                                         c_name=parser._object_projection_name(name.value)))
    node, fact = initializer(parser, dtype, name.coord)
    symbol.constexpr_object, symbol.constant_fact = True, fact
    symbol.initialization_complete, symbol.jump_entry = True, "initialized"
    parser.lowered.publish(symbol, node)
    return parser._decl(symbol.c_name, dtype, name.coord, node)
