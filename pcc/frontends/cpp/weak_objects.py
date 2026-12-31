"""Objects of a namespace with the GNU attribute `weak`.

GCC manual, "Common Function Attributes": a definition with the attribute gives way to one without it in another
unit. No use may therefore assume its initializer, so a const object stays a gap. So does an object that code
initializes before main: the code would write to the object that won.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ConstType, ReferenceType


def define(parser, name, dtype, declare):
    """The declarations of the weak object `name` that `declare` parses."""
    code = len(parser.dynamic_initializers)
    declarations = declare()
    if (len(declarations) != 1 or declarations[0].init is None or declarations[0].storage
            or declarations[0].definition_linkage != "external" or len(parser.dynamic_initializers) != code
            or isinstance(dtype, (ConstType, ReferenceType))):
        raise CppDiagnostic("cpp.unsupported.attributes", "the GNU attribute 'weak' is implemented for functions and for "
                            "the definition of a mutable object with external linkage and a constant initializer",
                            name.coord)
    declarations[0].attributes = (*(declarations[0].attributes or ()), c_ast.GnuAttribute("weak", (), name.coord))
    return declarations
