"""The storage of a base subobject, Itanium C++ ABI 2.4.

A base at offset 0 is a leading C field of the derived record. The members of
the derived class can start inside the tail padding of a base that is no POD
for the purpose of layout. The field is then an array of the bytes up to the
end of the data of the base, with the alignment of the base, and an access goes
through a pointer to the class.

Assignment to such a base must not touch its tail padding, which can hold a
member of another object. store() therefore copies the data alone.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.types import ReferenceType, array_type, unqualified

BASE_FIELD = "__pcc_cpp_base"


def _element(dtype):
    dtype = unqualified(dtype)
    while array_type(dtype):
        dtype = unqualified(dtype.element)
    return dtype


def _pod_member(member, pod):
    from pcc.frontends.cpp.classes import is_class_type
    element = _element(member.dtype)
    return (not isinstance(element, ReferenceType) and getattr(member, "default_initializer_tokens", None) is None
            and (not is_class_type(element) or pod(element)))


def _pod_cxx03(dtype):
    """An aggregate of C++03 without a constructor, a copy assignment or a destructor of its own."""
    from pcc.frontends.cpp.inheritance import base_specifier
    definition = unqualified(dtype).definition
    return (base_specifier(definition) is None and not definition.polymorphic and not definition.constructors.overloads
            and not definition.defaulted_copies and definition.destructor is None
            and definition.scope.names.get("operator=") is None
            and all(member.access == "public" and _pod_member(member, _pod_cxx03) for member in definition.members))


def _trivial_default(definition):
    constructors = definition.constructors.overloads
    return not constructors or any(
        not constructor.parameters and getattr(constructor, "constructor_trivial", False)
        and not constructor.constructor_deleted for constructor in constructors)


def _pod_cxx11(dtype):
    """A trivial class of standard layout."""
    from pcc.frontends.cpp.implicit_members import copies_memory
    from pcc.frontends.cpp.inheritance import base_chain
    owner = unqualified(dtype)
    definition, bases = owner.definition, base_chain(owner)
    return (not definition.polymorphic and _trivial_default(definition)
            and (definition.destructor is None or bool(getattr(definition.destructor, "destructor_trivial", False)))
            and copies_memory(definition, False) and copies_memory(definition, True)
            and len({member.access for member in definition.members}) <= 1
            and sum(bool(item.definition.members) for item in [owner, *bases]) <= 1
            and all(_pod_member(member, _pod_cxx11) for member in definition.members)
            and all(_pod_cxx11(base) for base in bases[:1]))


def pod_for_layout(dtype, types):
    """Whether the tail padding of the class stays unused. Apple's arm64 ABI asks for a POD of C++11."""
    return (_pod_cxx11 if types.target_triple.startswith(("arm64-apple", "aarch64-apple")) else _pod_cxx03)(dtype)


def _record_fields(dtype, types, coord):
    """Storage facts in ClassDefinition.c_declaration order: (layout, data size)."""
    from pcc.frontends.c.c_abi_layout import pointer_scalar_layout
    from pcc.frontends.cpp.inheritance import base_specifier, is_empty_class
    from pcc.frontends.cpp.size_queries import member_layout
    from pcc.frontends.cpp.virtual_functions import owns_vptr
    definition = unqualified(dtype).definition
    fields = []
    if owns_vptr(definition):
        fields.append(pointer_scalar_layout())
    specifier = base_specifier(definition)
    if specifier is not None and not is_empty_class(specifier.dtype):
        fields.append(field_layout(definition, types, coord, end=True))
    # The tail padding of a member is never reused.
    return fields + [member_layout(member, types) for member in definition.members]


def data_size(dtype, types, coord):
    """The end of the data of the class, where a member of a derived class can start."""
    from pcc.frontends.c.c_abi_layout import natural_record_layout
    from pcc.frontends.cpp.size_queries import object_layout
    if unqualified(dtype).is_union or pod_for_layout(dtype, types):
        return object_layout(dtype, types, coord).size
    fields = _record_fields(dtype, types, coord)
    record = natural_record_layout(fields, minimum_size=1)
    return max((offset + field.size for offset, field in zip(record.offsets, fields)), default=0)


def reuses_tail_padding(definition, types, coord):
    """Whether the first member starts inside the storage of the base."""
    from pcc.frontends.cpp.inheritance import base_specifier
    from pcc.frontends.cpp.size_queries import member_layout, object_layout
    if not definition.members:
        return False
    base = base_specifier(definition).dtype
    end, size = data_size(base, types, coord), object_layout(base, types, coord).size
    alignment = member_layout(definition.members[0], types).alignment
    return end < size and -(-end // alignment) * alignment < size


def field_layout(definition, types, coord, end=False):
    """The storage of the leading field, or with `end` that of the data of the base."""
    from pcc.frontends.c.c_abi_layout import CAbiScalarLayout
    from pcc.frontends.cpp.inheritance import base_specifier
    from pcc.frontends.cpp.size_queries import object_layout
    base = base_specifier(definition).dtype
    layout = object_layout(base, types, coord)
    if not end and not reuses_tail_padding(definition, types, coord):
        return layout
    return CAbiScalarLayout(data_size(base, types, coord), layout.alignment)


def base_field(definition):
    """The leading C field holding a nonempty base subobject, if any."""
    from pcc.frontends.cpp.classes import c_class_type
    from pcc.frontends.cpp.inheritance import base_specifier, is_empty_class
    specifier = base_specifier(definition)
    if specifier is None or is_empty_class(specifier.dtype):
        return None
    coord, types = specifier.coord, definition.layout_types
    if not reuses_tail_padding(definition, types, coord):
        return c_ast.Decl(BASE_FIELD, [], [], [], c_class_type(BASE_FIELD, specifier.dtype, coord), None, None, coord)
    layout = field_layout(definition, types, coord)
    dtype = c_ast.ArrayDecl(c_ast.TypeDecl(BASE_FIELD, [], c_ast.IdentifierType(["unsigned", "char"], coord), coord),
                            c_ast.Constant("int", str(layout.size), coord), [], coord)
    return c_ast.Decl(BASE_FIELD, [], [], [], dtype, None, None, coord, align=(
        c_ast.Alignas(c_ast.Constant("int", str(layout.alignment), coord), coord),))


def base_address(definition, field, dtype, coord):
    """The address of the base that the leading field `field` holds."""
    from pcc.frontends.cpp.classes import c_class_type
    address = c_ast.UnaryOp("&", field, coord)
    if not reuses_tail_padding(definition, definition.layout_types, coord):
        return address
    pointer = c_ast.PtrDecl([], c_class_type(None, dtype, coord), coord)
    return c_ast.Cast(c_ast.Typename(None, [], pointer, coord), address, coord)


def overlaps(dtype, types, coord):
    """Whether an object of this class can have foreign data in its tail padding."""
    from pcc.frontends.cpp.inheritance import is_empty_class
    from pcc.frontends.cpp.size_queries import object_layout
    owner = unqualified(dtype)
    return (not owner.is_final and not is_empty_class(owner)
            and data_size(owner, types, coord) < object_layout(owner, types, coord).size)


def store(parser, dtype, target, value, coord):
    """The address of `target` after the data of `value` is copied to it. `value` is evaluated first."""
    from pcc.frontends.cpp.types import PointerType
    stored = parser._fresh_projection_name("__pcc_cpp_assigned_")
    pointer = parser._fresh_projection_name("__pcc_cpp_assigned_to_")
    address = (target.expr if isinstance(target, c_ast.UnaryOp) and target.op == "*"
               else c_ast.UnaryOp("&", target, coord))
    named = c_ast.ID(pointer, coord)
    copy = c_ast.FuncCall(c_ast.ID("__builtin_memcpy", coord), c_ast.ExprList([
        named, c_ast.UnaryOp("&", c_ast.ID(stored, coord), coord),
        c_ast.Constant("int", str(data_size(dtype, parser.types, coord)), coord)], coord), coord)
    return c_ast.StmtExpr(c_ast.Compound([
        parser._decl(stored, unqualified(dtype), coord, value),
        parser._decl(pointer, PointerType(dtype), coord, address), copy, named], coord), coord)
