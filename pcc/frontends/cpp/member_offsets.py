"""`offsetof(type, designator)`, N4659 [support.types.layout].

The macro expands to `__builtin_offsetof`, whose first operand is a type-id. A
designator is a member name, then `.name` and `[constant]`. The value is a
constant of type std::size_t from the layout that sizeof uses.

A class that is not of standard layout is conditionally supported. Its members
have an offset too, and so have those of a base class that is not virtual.
"""
from pcc.frontends.cpp.classes import is_class_type, require_complete
from pcc.frontends.cpp.constants import KNOWN
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType, array_type, unqualified


def parse(parser, token):
    """The rest of the expression after `__builtin_offsetof`."""
    from pcc.frontends.cpp.templates import dependent
    parser._expect("(")
    dtype = parser._sizeof_type_id()
    if dependent(dtype):
        raise CppDiagnostic("cpp.unsupported.offsetof", "offsetof a dependent type is not implemented", token.coord)
    parser._expect(",")
    position, dtype = _member(parser, dtype)
    while not parser._accept(")"):
        if parser._accept("["):
            step, dtype = _element(parser, dtype)
        else:
            parser._expect(".")
            step, dtype = _member(parser, dtype)
        position += step
    return parser._sizeof_result(position, token.coord)


def _member(parser, dtype):
    """The offset of the member at the cursor in an object of this class, and its type."""
    from pcc.frontends.cpp.base_graph import route
    from pcc.frontends.cpp.inheritance import find_member, require_member_access
    from pcc.frontends.cpp.virtual_tables import static_offset
    name, owner = parser._identifier(), unqualified(dtype)
    if not is_class_type(owner):
        raise CppDiagnostic("cpp.invalid-member-access", "offsetof requires a class", name.coord)
    require_complete(owner, name.coord)
    symbol, declaring = find_member(owner, name.value)
    if symbol is None:
        raise CppDiagnostic("cpp.no-member", "class '" + owner.name + "' has no member '" + name.value + "'", name.coord)
    if symbol.kind != "member" or getattr(symbol, "static_member", False):
        raise CppDiagnostic("cpp.invalid-offsetof", "offsetof requires a non-static data member", name.coord)
    require_member_access(parser.scope, symbol, owner, owner, name.coord)
    if symbol.used_member is not None:
        symbol = symbol.used_member
        declaring = symbol.class_owner
    if symbol.bit_width:
        raise CppDiagnostic("cpp.invalid-offsetof", "a bit-field has no offset", name.coord)
    position = 0
    if declaring is not owner:
        path = route(owner, declaring, name.coord)
        if any([step.virtual for step in path]):
            raise CppDiagnostic("cpp.invalid-offsetof", "a member of a virtual base class has no constant offset",
                                name.coord)
        position = static_offset(owner, path)
    return position + offset_in_class(unqualified(declaring), symbol, parser.types, name.coord), symbol.dtype


def offset_in_class(owner, symbol, types, coord):
    """The offset of the data member in the class that declares it, or whose anonymous union does."""
    from pcc.frontends.cpp.anonymous_unions import unnamed_path
    position = 0
    for member in (*unnamed_path(symbol), symbol):
        position += _field_offset(unqualified(owner), member, types, coord)
        owner = member.dtype
    return position


def _field_offset(owner, member, types, coord):
    from pcc.frontends.cpp.base_layout import record
    if owner.is_union:
        return 0
    # The name that an unnamed structure gives to its class is another symbol for the same C field.
    index = [item.c_name == member.c_name for item in owner.definition.members].index(True)
    return record(owner, types, coord).members[index]


def _element(parser, dtype):
    """The offset of the array element whose index follows, and its type."""
    from pcc.frontends.cpp.lowered_unit import constant_argument
    from pcc.frontends.cpp.size_queries import object_layout
    coord = parser._peek().coord
    if isinstance(dtype, ReferenceType) or not array_type(dtype):
        raise CppDiagnostic("cpp.invalid-subscript", "this member of an offsetof is no array", coord)
    index = parser._constant_fact(constant_argument(parser, parser._expression, coord))
    parser._expect("]")
    if index.status != KNOWN or not isinstance(index.value, int):
        raise CppDiagnostic("cpp.unsupported.offsetof", "an array index in offsetof must be a constant", coord)
    element = unqualified(dtype).element
    return index.value * object_layout(element, parser.types, coord).size, element
