"""Explicit conversion functions to arithmetic types, defined in the class.

N4659 [class.conv.fct], [over.match.conv], [expr.static.cast]/4, [conv]/4.
An explicit cast selects the function for its exact target. Contextual
conversion to bool can likewise select an explicit operator bool. Ordinary
implicit conversions do not gain a candidate. Conversion functions without
`explicit`, and those that produce pointers, references or classes, stay
unsupported. Itanium ABI 5.1.5.3 names them `cv <type>`.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.exception_specifications import parse_exception_specification
from pcc.frontends.cpp.sema import Scope, Symbol
from pcc.frontends.cpp.types import is_enum_type, unqualified


def _unsupported(message, coord):
    raise CppDiagnostic("cpp.unsupported.classes", message, coord)


def name_for(dtype):
    return "operator " + dtype


def parse(parser, definition, explicit):
    from pcc.frontends.cpp.inline_constructors import collect_body
    from pcc.frontends.cpp.inline_methods import DeferredMethod, own_definition, static_definitions
    from pcc.frontends.cpp.members import declare_member_function, object_pointer_type

    coord = parser._expect("operator").coord
    dtype = unqualified(parser._abstract_pointer_type(parser._type(check_lowering=False)))
    if not explicit:
        _unsupported("implicit conversion functions require user-defined conversion sequences", coord)
    if not parser.types.arithmetic_operand(dtype) or is_enum_type(dtype):
        _unsupported("conversion functions are implemented for arithmetic types only", coord)
    parser._expect("(")
    if parser._peek().value != ")":
        raise CppDiagnostic("cpp.invalid-conversion-function", "a conversion function has no parameters", coord)
    parser._expect(")")
    const = parser._accept("const") is not None
    nonthrowing = parse_exception_specification(parser) is True
    if parser._peek().value != "{":
        _unsupported("only conversion functions defined in their class are implemented", parser._peek().coord)
    if definition.dtype.internal_linkage and not static_definitions(definition.dtype):
        raise CppDiagnostic("cpp.unsupported.class-linkage",
                            "in-class methods of internal-linkage classes require distinct definition ownership", coord)
    symbol = declare_member_function(definition, Symbol(
        name_for(dtype), "function", coord, arity=0, dtype=dtype, parameters=()), const)
    symbol.nonthrowing = nonthrowing
    own_definition(symbol)
    parser.function_projection_names.add(symbol.c_name)
    this = Symbol("this", "value", coord, c_name=parser._local_projection_name("this"),
                  dtype=object_pointer_type(symbol))
    declaration = parser._decl(symbol.c_name, dtype, coord)
    declaration.type = c_ast.FuncDecl(
        c_ast.ParamList([parser._decl(this.c_name, this.dtype, coord)], coord), declaration.type, coord)
    definition.inline_methods.append(DeferredMethod(
        symbol, dtype, Scope(parser.scope), [], declaration, this, collect_body(parser), coord))
    return declaration


def convert(parser, expression, target, coord):
    """The explicit conversion of a class value to `target`, or None."""
    from pcc.frontends.cpp.class_values import available, through_temporary
    from pcc.frontends.cpp.members import call_member
    from pcc.frontends.cpp.references import ordinary_class_result_context
    owner = unqualified(expression.dtype)
    target = unqualified(target)
    if (not is_class_type(owner) or not isinstance(target, str) or owner.definition is None
            or not ordinary_class_result_context(parser)):
        return None
    group = owner.definition.scope.names.get(name_for(target))
    if group is None:
        return None
    if not expression.lvalue:
        if not available(parser, owner):
            return None
        return through_temporary(parser, expression, coord,
                                 lambda held: convert(parser, held, target, coord))
    return call_member(parser, group, parser._unary_expression("&", expression, coord), [], coord)
