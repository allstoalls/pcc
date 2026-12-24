"""Functions declared with a class that is not complete yet.

N4659 [dcl.fct]/9, [expr.call]/4,7: the class of a parameter or of the result can
be incomplete in a declaration that is not a definition. It must be complete
where the function is defined or called. The C declaration depends on the layout
of the class, so it follows the definition of the class. A unit that never
defines the class has none, and nothing there can call the function.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import unqualified


def _incomplete(symbol):
    from pcc.frontends.cpp.classes import is_class_type
    for dtype in (symbol.dtype, *symbol.parameters):
        dtype = unqualified(dtype)
        if is_class_type(dtype) and not dtype.complete:
            return dtype
    return None


def defer(symbol):
    """Declare the function to C when the classes of its signature are complete."""
    awaited = _incomplete(symbol).awaiting_functions
    if not any(function is symbol for function in awaited):
        awaited.append(symbol)


def declarations(parser, dtype):
    """The C declarations of the functions that awaited this class, which is complete now."""
    functions, dtype.awaiting_functions = dtype.awaiting_functions, []
    found = []
    for symbol in functions:
        if _incomplete(symbol) is not None:
            defer(symbol)
        else:
            found.append(_declaration(parser, symbol))
    return found


def _declaration(parser, symbol):
    from pcc.frontends.cpp.class_result_abi import classify_result
    from pcc.frontends.cpp.class_result_declarations import DeferredClassResultDeclaration
    from pcc.frontends.cpp.class_values import available
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.empty_values import split_parameters
    from pcc.frontends.cpp.members import object_pointer_type
    coord, owner = symbol.coord, getattr(symbol, "class_owner", None)
    indirect = is_class_type(symbol.dtype) and classify_result(parser, symbol.dtype, coord) == "indirect"
    for index, dtype in enumerate((symbol.dtype, *symbol.parameters)):
        if is_class_type(dtype) and not (indirect and not index) and not available(
                parser, dtype) and not parser._class_value_parameter(
                    unqualified(dtype), symbol, index, owner, symbol.variadic, False, ()):
            raise CppDiagnostic("cpp.unsupported.class-value-abi",
                                "class by-value function ABI/lifetime is not implemented", coord)
    parameters = [parser._decl(None, dtype, coord) for dtype in symbol.parameters]
    parameters, _objects = split_parameters(parser, parameters, [None] * len(parameters), symbol.parameters)
    if symbol.variadic:
        parameters.append(c_ast.EllipsisParam(coord))
    if owner is not None and not getattr(symbol, "method_static", False):
        parameters.insert(0, parser._decl(parser._local_projection_name("this"), object_pointer_type(symbol), coord))
    declaration = DeferredClassResultDeclaration(symbol, parameters, coord)
    return declaration.materialize(parser) if indirect else declaration.ordinary(parser)
