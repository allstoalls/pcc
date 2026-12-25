"""`__func__`, N4659 [dcl.fct.def.general]/8, and the GNU spellings `__FUNCTION__` and `__PRETTY_FUNCTION__`.

The first two name one `static const char[]` of the function body that holds the
function's unqualified name. Its spelling is that of GCC and Clang: without a
scope, template arguments or parameters. `__PRETTY_FUNCTION__` is another array
with the declaration of the function (type_spelling.py). None is a string literal,
so it does not initialize an array.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.constants import not_constant
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import ArrayType, qualify_const

NAMES = ("__func__", "__FUNCTION__", "__PRETTY_FUNCTION__")


def _array(parser, owners, key, name, coord):
    """The array of one function, which every use in its body names."""
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.string_literals import spelling_for
    data = name.encode("utf-8")
    dtype = ArrayType(qualify_const("char"), len(data) + 1)
    if key not in owners:
        initializer = c_ast.Constant("string", spelling_for(data), coord)
        declaration = parser._decl(parser._fresh_projection_name("__pcc_cpp_function_name_"), dtype, coord, initializer)
        declaration.storage = ["static"]
        parser.function_name_objects.append(declaration)
        symbol = Symbol(name, "value", coord, c_name=declaration.name, dtype=dtype)
        symbol.constexpr_object = symbol.defined = symbol.initialization_complete = True
        parser.lowered.publish(symbol, initializer)
        owners[key] = declaration.name
    return Expression(c_ast.ID(owners[key], coord), dtype, True,
                      constant_fact=not_constant(dtype, "function name object", coord))


def instantiate(parser, pattern, environment):
    """Each instance of a template is a function with its own array."""
    return _array(parser, environment, "__func__", pattern.value, pattern.coord)


def used_objects(parser, declarations):
    """The arrays that `declarations` mention; unused inline functions are not emitted."""
    from pcc.frontends.cpp.inline_functions import references
    names = {item.name for item in parser.function_name_objects}
    used = set()
    for item in declarations:
        used |= references(item, names)
    return [item for item in parser.function_name_objects if item.name in used]


def unqualified_name(parser, function, token):
    if getattr(function, "constructor", False) or getattr(function, "destructor", False):
        return ("~" if getattr(function, "destructor", False) else "") + function.class_owner.name
    if function.conversion_type is not None:
        from pcc.frontends.cpp.type_spelling import type_text
        return "operator " + type_text(parser, function.conversion_type)
    if function.name.startswith("<"):
        raise CppDiagnostic("cpp.unsupported.function-names",
                            "the name of this function is not implemented", token.coord)
    return function.name


def expression(parser, token):
    from pcc.frontends.cpp.parser import Expression
    from pcc.frontends.cpp.templates import Pattern
    # A constructor of a local class has its own name, not that of the function around it.
    function = parser.member_function or parser.current_function or parser.template_function
    if function is None:
        # GCC and Clang accept this with a warning, as an empty string.
        raise CppDiagnostic("cpp.unsupported.function-names",
                            "'" + token.value + "' is implemented only in a function body", token.coord)
    if token.value == "__PRETTY_FUNCTION__":
        from pcc.frontends.cpp.type_spelling import function_text
        if parser.template_function is not None:
            raise CppDiagnostic("cpp.unsupported.function-names",
                                "'__PRETTY_FUNCTION__' in this template is not implemented", token.coord)
        return _array(parser, parser.function_names, (function.serial, token.value), function_text(parser, function),
                      token.coord)
    name = unqualified_name(parser, function, token)
    if parser.template_function is None:
        return _array(parser, parser.function_names, function.serial, name, token.coord)
    dtype = ArrayType(qualify_const("char"), len(name.encode("utf-8")) + 1)
    return Expression(Pattern("function-name", token.coord, name), dtype, True,
                      constant_fact=not_constant(dtype, "function name object", token.coord))
