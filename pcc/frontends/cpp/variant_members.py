"""The members of a union, which share their storage (N4659 [class.union]).

A constructor initializes at most one of them: the one that a mem-initializer
names, or else the one with a default member initializer ([class.base.init]/8
and /9). Every other one is left alone, also if its class has a constructor.

A member can have a class with any special members. The one that is not
trivial deletes the implicit special member of the same kind of the union, and
through it the one of a class with an anonymous union ([class.ctor]/5,
[class.copy.ctor]/10, [class.copy.assign]/7, [class.dtor]/5). A default member
initializer keeps the default constructor. No destructor destroys a member of
a union ([class.dtor]/9): the program ends the lifetime of the active one.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic


def default_member(definition):
    """The member with a default member initializer, or None."""
    return next((member for member in definition.members
                 if getattr(member, "default_initializer_tokens", None) is not None), None)


def initialized(definition, initializers):
    """The members of a class that a constructor with these mem-initializers can initialize."""
    if not definition.dtype.is_union:
        return definition.members
    named = [member for member in definition.members if member in initializers]
    default = default_member(definition)
    return named or ([] if default is None else [default])


def check_initializers(definition, initializers, coord):
    """The mem-initializers of members read so far. A pattern of a class template has no list of members."""
    if definition.dtype.is_union and len(initializers) > 1:
        raise CppDiagnostic("cpp.duplicate-member-initializer", "two members of one union are initialized", coord)


def check_default(definition, symbol):
    """[class.mem]/9: at most one variant member has a default member initializer."""
    if default_member(definition) is not None:
        raise CppDiagnostic("cpp.invalid-default-member-initializer",
                            "two members of one union have a default member initializer", symbol.coord)


def destroyed(definition):
    """The members that a destructor of this class destroys."""
    from pcc.frontends.cpp.anonymous_unions import is_unnamed
    return [] if definition.dtype.is_union else [member for member in definition.members if not is_unnamed(member)]


def copy_deleted(definition, assignment):
    """Whether a member of this union deletes its implicit copies and moves."""
    from pcc.frontends.cpp.classes import element_class
    from pcc.frontends.cpp.implicit_members import trivially_copies
    if not definition.dtype.is_union:
        return False
    owners = [element_class(member.dtype) for member in definition.members]
    return any([owner is not None and not trivially_copies(owner.definition, assignment) for owner in owners])


def destructor_deleted(definition):
    """Whether a member of this union deletes its implicit destructor."""
    from pcc.frontends.cpp.member_initialization import requires_destruction
    return definition.dtype.is_union and any([requires_destruction(member.dtype) for member in definition.members])


def default_constructor_deleted(definition):
    """[class.ctor]/5 for a union without a constructor of its own."""
    from pcc.frontends.cpp.classes import element_class, trivial_special_members
    from pcc.frontends.cpp.types import ConstType
    if default_member(definition) is not None:
        return False
    if definition.members and all([isinstance(member.dtype, ConstType) for member in definition.members]):
        return True
    return any([element_class(member.dtype) is not None and not trivial_special_members(member.dtype)
                for member in definition.members])
