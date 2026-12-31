"""The conversion of a closure to a pointer to a function ([expr.prim.lambda.closure]/6).

The class of a lambda-expression without captures has a conversion function. Its
result points to a function with the parameters and the result of `operator()`. The
function has the effect of that call: it passes its arguments on, so a static object
of the body exists once. No capture means that the body does not use the object.

The conversion function template of a generic lambda is not implemented.
"""
from copy import deepcopy

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import ConstType, FunctionType, PointerType, unqualified


def declare(closure, definition, coord):
    """Give the class of this closure its conversion function. `definition` has the C code of `operator()`."""
    from pcc.frontends.cpp.conversion_functions import name_for
    from pcc.frontends.cpp.deduced_results import use
    method = _method(closure.dtype)
    if closure.captures or closure.this is not None or method is None or method.variadic:
        return
    use(method, coord)
    dtype = PointerType(FunctionType(method.dtype, method.parameters, "C++", (bool(method.nonthrowing), (), "")))
    symbol = Symbol(name_for(dtype), "function", coord, arity=0, dtype=dtype, parameters=())
    symbol.class_owner, symbol.access, symbol.method_const = closure.dtype, "public", True
    symbol.conversion_type, symbol.conversion_explicit, symbol.nonthrowing = dtype, False, True
    symbol.constexpr = symbol.constexpr_function = True
    symbol.closure_method, symbol.closure_body, symbol.closure_function = method, definition, None
    closure.dtype.definition.conversion_functions.append(symbol)


def modeled(owner):
    """Whether conversion_functions holds every conversion of this class."""
    return owner.closure is None or _method(owner) is not None


def _method(owner):
    method, = owner.definition.scope.names["operator()"].overloads
    return None if method.template_parameters else method


def pointer(parser, expression, conversion, coord):
    """The value of the conversion function for this object, or None if the class is no closure."""
    from pcc.frontends.cpp.function_pointers import decay, designate
    from pcc.frontends.cpp.parser import Expression
    if getattr(conversion, "closure_method", None) is None:
        return None
    if conversion.closure_function is None:
        conversion.closure_function = _function(parser, conversion, coord)
    result = decay(parser, designate(parser, conversion.closure_function, coord))
    if isinstance(expression.node, c_ast.ID) or getattr(expression, "closure_object", False):
        return result
    return Expression(c_ast.StmtExpr(c_ast.Compound([expression.node, result.node], coord), coord), result.dtype)


def _function(parser, conversion, coord):
    """Define the function in front of the one that is being read."""
    from pcc.frontends.cpp.class_result_abi import in_memory
    from pcc.frontends.cpp.classes import is_class_type
    from pcc.frontends.cpp.virtual_functions import _rename
    method, owner = conversion.closure_method, unqualified(conversion.class_owner)
    symbol = Symbol(parser._fresh_projection_name("__pcc_closure_function_"), "function", method.coord,
                    arity=method.arity, dtype=method.dtype, parameters=method.parameters)
    symbol.c_name, symbol.nonthrowing = symbol.name, method.nonthrowing
    prototype = deepcopy(conversion.closure_body.decl.type)
    _rename(prototype, symbol.c_name)
    this = PointerType(ConstType(owner) if method.method_const else owner)
    receiver = 1 if is_class_type(method.dtype) and in_memory(method.dtype, coord) else 0
    parameters, arguments = [], []
    for index, parameter in enumerate(prototype.args.params):
        if index == receiver:
            target = c_ast.Typename(None, [], parser._scalar_type(None, this, coord), coord)
            arguments.append(c_ast.Cast(target, c_ast.Constant("int", "0", coord), coord))
            continue
        if parameter.name is None:
            parameter.name = "__pcc_cpp_argument_" + str(index)
            _rename(parameter.type, parameter.name)
        parameters.append(parameter)
        arguments.append(c_ast.ID(parameter.name, coord))
    prototype.args = c_ast.ParamList(parameters, coord) if parameters else None
    call = c_ast.FuncCall(c_ast.ID(method.c_name, coord), c_ast.ExprList(arguments, coord), coord)
    body = call if unqualified(method.dtype) == "void" else c_ast.Return(call, coord)
    declaration = c_ast.Decl(symbol.c_name, [], ["static"], [], prototype, None, None, coord)
    parser.function_projection_names.add(symbol.c_name)
    parser.class_template_declarations.append(deepcopy(declaration))
    parser.closure_definitions.append(c_ast.FuncDef(declaration, None, c_ast.Compound([body], coord), coord))
    return symbol
