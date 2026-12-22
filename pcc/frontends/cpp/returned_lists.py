"""`return {...};`, N4659 [stmt.return]/2, [dcl.init.list]/3.

The list copy-list-initializes the returned object. An aggregate class takes
its elements as `return T{...};` does: the prvalue of that expression denotes
the same object. Another class takes the list as arguments of a constructor
that is not explicit (braced_lists.py). A scalar takes at most one element,
which must not narrow, and `{}` is its zero value.

Explicit gaps: references, and templates that bind their body once, at the
definition.
"""
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType, unqualified


def parse(parser, coord):
    """The value of the list ahead, in the type that the function returns."""
    from pcc.frontends.cpp.braced_lists import initialized
    from pcc.frontends.cpp.initializers import parse_initializer_list
    dtype = unqualified(parser.return_type)
    if getattr(parser.member_function, "constructor", False) or getattr(parser.member_function, "destructor", False):
        dtype = "void"
    if dtype == "void":
        raise CppDiagnostic("cpp.return-value-in-void", "void function cannot return a braced list", coord)
    if parser.template_function is not None or isinstance(dtype, ReferenceType):
        raise CppDiagnostic("cpp.unsupported.returned-lists", "this returned braced list is not implemented", coord)
    if is_class_type(dtype):
        require_complete(dtype, coord)
    return initialized(parser, parse_initializer_list(parser), dtype, coord)
