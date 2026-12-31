"""Default-initialization through an implicit default constructor that calls others.

N4659 [class.ctor]/4-7, [class.base.init]/13. A class without a declared
constructor, whose members have constructors, gets a default constructor that
runs those of its members in declaration order. implicit_members.py declares
that constructor. This module serves the classes for which it cannot: a local
class whose functions cannot be static. The object that needs the constructor
gets the calls in place, and scalar members stay indeterminate.

Bases, default member initializers, virtual functions and members that need
destruction keep their own boundaries.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ConstType, unqualified


def _unsupported(coord, message):
    raise CppDiagnostic("cpp.unsupported.constructor-subobjects", message, coord)


def needed(dtype):
    """Whether a member, at any depth, of this class without constructors has one that does anything."""
    from pcc.frontends.cpp.variant_members import constructs_trivially
    definition = unqualified(dtype).definition
    return not definition.constructors.overloads and not constructs_trivially(definition) and any(
        unqualified(member.dtype).definition.constructors.overloads or needed(member.dtype)
        for member in definition.members if is_class_type(member.dtype))


def _construct(parser, dtype, node, coord, statements):
    from pcc.frontends.cpp.constructors import constructor_call
    from pcc.frontends.cpp.default_member_initializers import has_initializers
    definition = unqualified(dtype).definition
    if definition.bases or definition.dynamic or has_initializers(definition):
        _unsupported(coord, "an implicit default constructor of this class requires its own definition")
    if definition.default_constructor_deleted:
        raise CppDiagnostic("cpp.deleted-default-constructor",
                            "default constructor of '" + unqualified(dtype).name + "' is deleted", coord)
    previous = parser.scope
    # [class.ctor]/5: the constructor has the access of a member of its class.
    parser.scope = definition.scope
    try:
        for member in definition.members:
            if not is_class_type(member.dtype):
                continue
            field = c_ast.StructRef(node, ".", c_ast.ID(member.c_name, coord), coord)
            nested = unqualified(member.dtype)
            if nested.definition.constructors.overloads:
                statements.append(constructor_call(parser, nested, [], c_ast.UnaryOp("&", field, coord), coord,
                                                   object_type=member.dtype))
            else:
                _construct(parser, member.dtype, field, coord, statements)
    finally:
        parser.scope = previous


def initialize_local(parser, symbol):
    """The declaration of `symbol` and the calls that initialize it."""
    from pcc.frontends.cpp.member_initialization import requires_destruction
    coord = symbol.coord
    definition = unqualified(symbol.dtype).definition
    if requires_destruction(symbol.dtype):
        _unsupported(coord, "implicit construction of members that need destruction is not implemented")
    if isinstance(symbol.dtype, ConstType) and not definition.const_default_constructible:
        raise CppDiagnostic("cpp.const-initializer", "const class requires initialization of its subobjects", coord)
    statements = [parser._decl(symbol.c_name, symbol.dtype, coord)]
    _construct(parser, symbol.dtype, c_ast.ID(symbol.c_name, coord), coord, statements)
    parser._end_init_declarator()
    symbol.initialization_complete = True
    symbol.jump_entry = "class-default"
    return statements
