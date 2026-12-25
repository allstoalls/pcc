"""The members of a union, which share their storage (N4659 [class.union]).

A constructor initializes at most one of them: the one that a mem-initializer
names, or else the one with a default member initializer ([class.base.init]/8
and /9). Every other one is left alone, also if its class has a constructor.

A member can have a class with constructors if its copies and its destruction
are trivial. The union then copies as a C union. Its default constructor is
deleted unless the union declares one or has a default member initializer
([class.ctor]/5). A member with other special members would delete those of
the union, or need the ones that the union defines, and stays a gap.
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


def copies_and_dies_trivially(owner):
    from pcc.frontends.cpp.class_values import trivially_copied
    from pcc.frontends.cpp.classes import element_class
    from pcc.frontends.cpp.empty_values import empty_value
    from pcc.frontends.cpp.implicit_members import _declared
    definition = owner.definition
    if (definition is None or definition.calls_destructor() or _declared(definition) - set(definition.defaulted_copies)
            or not (trivially_copied(owner) or empty_value(owner))):
        return False
    owners = [element_class(member.dtype) for member in definition.members]
    owners += [specifier.dtype for specifier in definition.bases]
    return all([owner is None or copies_and_dies_trivially(owner) for owner in owners])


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
