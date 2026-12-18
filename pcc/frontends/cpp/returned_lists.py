"""`return {...};`, N4659 [stmt.return]/2, [dcl.init.list]/3.

The list copy-list-initializes the returned object. An aggregate class takes
its elements as `return T{...};` does: the prvalue of that expression denotes
the same object. A scalar takes at most one element, which must not narrow, and
`{}` is its zero value.

Explicit gaps: classes whose list calls a constructor, which copy-list
initialization selects by its own rules, references, and templates that bind
their body once, at the definition.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType, unqualified


def parse(parser, coord):
    """The value of the list ahead, in the type that the function returns."""
    from pcc.frontends.cpp.initializers import _lower_scalar, parse_initializer_list
    from pcc.frontends.cpp.parser import Expression
    dtype = unqualified(parser.return_type)
    if getattr(parser.member_function, "constructor", False) or getattr(parser.member_function, "destructor", False):
        dtype = "void"
    if dtype == "void":
        raise CppDiagnostic("cpp.return-value-in-void", "void function cannot return a braced list", coord)
    if parser.template_function is not None or isinstance(dtype, ReferenceType):
        raise CppDiagnostic("cpp.unsupported.returned-lists", "this returned braced list is not implemented", coord)
    if is_class_type(dtype):
        from pcc.frontends.cpp.class_values import temporary
        if getattr(dtype, "complete_layout", None) is not None and not dtype.complete:
            dtype.complete_layout(coord)
        if not dtype.complete or not dtype.definition.aggregate:
            raise CppDiagnostic("cpp.unsupported.returned-lists",
                                "a returned braced list that calls a constructor is not implemented", coord)
        return temporary(parser, dtype, coord)
    initializer = parse_initializer_list(parser)
    node = _lower_scalar(dtype, initializer, parser.types, parser._convert, coord)
    typename = c_ast.Typename(None, [], parser._scalar_type(None, dtype, coord), coord)
    return Expression(c_ast.Cast(typename, node, coord), dtype)
