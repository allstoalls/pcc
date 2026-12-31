"""Anonymous union and structure members of a class (N4659 [class.union.anon]).

`union { T a; U b; };` in a class adds one unnamed member object. The members
of the union are named like members of the enclosing class, so each of them is
declared again in the class scope with the path of unnamed objects that leads
to it. Only the unnamed object is a member for layout, copies and aggregate
initialization.

One of the members can have a default member initializer ([class.mem]/9),
which a constructor or an aggregate uses if nothing else initializes the
union. The unnamed object then counts as a member with such an initializer,
and `default_variant()` names the member that it initializes.

The union has public non-static data members only. variant_members.py describes
what a member with special members does to those of the class.

`struct { T a; U b; };` is a GNU extension with the same rules for names. A
constructor can initialize any number of its members, and leaves the others
alone. As in GCC, no member can have a class with special members of its own.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import ConstType, ReferenceType, array_type, unqualified


def _what(union):
    return "an anonymous union" if union.dtype.is_union else "an anonymous structure"


def declare(parser, definition, union, keyword):
    """Add the unnamed object, then its members' names, to the class."""
    from pcc.frontends.cpp.classes import is_class_type, trivial_special_members
    if any(symbol.kind != "member" for symbol in union.scope.names.values()):
        raise CppDiagnostic("cpp.invalid-anonymous-union",
                            _what(union) + " can declare only non-static data members", keyword.coord)
    if not union.scope.names:
        raise CppDiagnostic("cpp.unsupported.classes", _what(union).replace("an ", "an empty ", 1) + " is not implemented",
                            keyword.coord)
    storage = Symbol("<unnamed>", "member", keyword.coord, dtype=union.dtype,
                     c_name=parser._fresh_projection_name("__pcc_cpp_anonymous_"))
    definition.add_unnamed_member(storage)
    owner = definition.dtype
    for symbol in union.scope.names.values():
        if symbol.access != "public":
            raise CppDiagnostic("cpp.invalid-anonymous-union",
                                "a member of " + _what(union) + " must be public", symbol.coord)
        element = symbol.dtype
        while array_type(element):
            element = element.element
        if isinstance(element, ConstType):
            raise CppDiagnostic("cpp.unsupported.classes",
                                "a const member of " + _what(union) + " is not implemented", symbol.coord)
        if isinstance(element, ReferenceType):
            raise CppDiagnostic("cpp.unsupported.classes",
                                "a reference member of an anonymous structure is not implemented", symbol.coord)
        if symbol.name == owner.name:
            raise CppDiagnostic("cpp.class-name-member",
                                "a member of " + _what(union) + " cannot have the name of the class", symbol.coord)
        if not union.dtype.is_union and is_class_type(element) and not trivial_special_members(element, True):
            raise CppDiagnostic("cpp.unsupported.classes", "a member of an anonymous structure whose class has special "
                                "members is not implemented", symbol.coord)
        member = Symbol(symbol.name, "member", symbol.coord, dtype=symbol.dtype, c_name=symbol.c_name)
        member.access, member.mutable, member.class_owner = definition.access, symbol.mutable, owner
        member.unnamed_path, member.bit_width = (storage,) + unnamed_path(symbol), symbol.bit_width
        definition.scope.declare(member)
        tokens = getattr(symbol, "variant_initializer_tokens", None)
        if tokens is not None:
            if default_variant(storage) is not storage:
                raise CppDiagnostic("cpp.invalid-default-member-initializer",
                                    "two members of one union have a default member initializer", symbol.coord)
            member.default_initializer_tokens = storage.default_initializer_tokens = tokens
            storage.default_variant = member
        if definition.dtype.is_union and default_variant(storage) is not storage or (
                getattr(symbol, "default_initializer_tokens", None) is not None):
            raise CppDiagnostic("cpp.unsupported.classes", "a default member initializer in an anonymous union that is "
                                "itself a member of a union or of an anonymous structure is not implemented", symbol.coord)


def default_variant(member):
    """The member that the default member initializer of `member` initializes."""
    return getattr(member, "default_variant", member)


def unnamed_path(member):
    """The unnamed objects between the class object and this member."""
    return getattr(member, "unnamed_path", ())


def field(node, operator, member, coord):
    """The C expression of a named member of the object `node`."""
    for storage in unnamed_path(member):
        node, operator = c_ast.StructRef(node, operator, c_ast.ID(storage.c_name, coord), coord), "."
    return c_ast.StructRef(node, operator, c_ast.ID(member.c_name, coord), coord)


def initialized_in_place(definition, member, initializers):
    """The members that a constructor initializes in the place of `member`, in the order of their declarations.

    For an unnamed object these are the members that mem-initializers name,
    or else the union member with a default member initializer. Without any,
    the object is left uninitialized.
    """
    if not is_unnamed(member):
        return [member]
    declared_order = list(definition.scope.names.values()).index
    named = sorted([target for target in initializers if unnamed_path(target)[:1] == (member,)], key=declared_order)
    variant = default_variant(member)
    return named or ([] if variant is member else [variant])


def left_out(definition, initializers):
    """Whether a constructor leaves a member of an anonymous structure uninitialized that is not in a union."""
    return any([unnamed_path(member) and member not in initializers
                and not any([unqualified(storage.dtype).is_union for storage in unnamed_path(member)])
                for member in definition.scope.names.values()])


def is_unnamed(member):
    return getattr(member, "unnamed_object", False)


def require_single_initializer(target, initializers, coord):
    """[class.base.init]/8: one initializer for all members of the same union."""
    path = unnamed_path(target)
    for other in initializers:
        shared = [mine for mine, theirs in zip(path, unnamed_path(other)) if mine is theirs]
        if not shared or not unqualified(shared[-1].dtype).is_union:
            continue
        raise CppDiagnostic("cpp.duplicate-member-initializer",
                            "two members of one anonymous union are initialized", coord)
