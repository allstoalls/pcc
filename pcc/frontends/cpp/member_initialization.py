"""Declared C1 construction of class members.

N4659 [class.base.init]/7,9,13: initialize the actual member subobject in
declaration order, before the enclosing constructor body. This is neither
aggregate assignment nor synthesis of an implicit special member. A member
whose class has only implicit, trivial special members needs no call. Class-element
arrays remain gaps.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import element_class, is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ConstType, PointerType, array_type, unqualified


class MemberArguments:
    """Typed original arguments, not an aggregate value."""

    def __init__(self, expressions, direct_list=False):
        self.expressions = tuple(expressions)
        self.direct_list = direct_list


def requires_destruction(dtype):
    """No emitted member D1 is needed only if the complete tree is trivial."""
    if array_type(dtype):
        # [class.dtor]/12: an array needs destruction exactly when its
        # elements do. Only class elements whose special members are all
        # trivial are declarable (arrays.require_trivial_member_array).
        while array_type(dtype):
            dtype = dtype.element
        return requires_destruction(dtype)
    if not is_class_type(dtype):
        return False
    definition = unqualified(dtype).definition
    found = definition.requires_destruction
    if found is None:
        destructor = definition.destructor
        trivial = getattr(destructor, 'destructor_trivial', False)
        found = (destructor is not None and not trivial) or any(
            [requires_destruction(part.dtype) for part in (*definition.bases, *definition.members)])
        if unqualified(dtype).complete and (destructor is None or trivial is not None):  # None: not known yet.
            definition.requires_destruction = found
    return found


def _constructed_trivially(dtype):
    """Whether no part of this object needs a constructor. Its destructor can do something."""
    owner = element_class(dtype)
    if owner is None:
        return True
    definition = owner.definition
    return (not definition.constructors.overloads and not definition.dynamic
            and all([_constructed_trivially(specifier.dtype) for specifier in definition.bases])
            and all([getattr(member, "default_initializer_tokens", None) is None
                     and _constructed_trivially(member.dtype) for member in definition.members]))


def require_declared_constructor(member):
    definition = element_class(member.dtype).definition
    if requires_destruction(member.dtype) and definition.destructor is None:
        raise CppDiagnostic("cpp.unsupported.destructor-subobjects",
                            "member construction requires a declared destructor, not implicit D1 synthesis", member.coord)
    if not definition.constructors.overloads and not _constructed_trivially(member.dtype):
        raise CppDiagnostic("cpp.unsupported.constructor-subobjects",
                            "implicit member default/value/copy construction requires special-member semantics", member.coord)


def _initialize_trivially(parser, member, field, initializer):
    """[dcl.init]/7, /8 and /17 for a class whose constructors are implicit and trivial."""
    from pcc.frontends.cpp.class_values import same_class_value
    from pcc.frontends.cpp.classes import default_initialize
    coord = member.coord
    if initializer is None or not initializer.expressions:
        default_initialize(member.dtype, coord)
        if initializer is None:
            if isinstance(member.dtype, ConstType) and not unqualified(member.dtype).definition.const_default_constructible:
                raise CppDiagnostic("cpp.const-initializer", "const data member requires initialization", coord)
            return None
        typename = c_ast.Typename(None, [], parser._scalar_type(None, unqualified(member.dtype), coord), coord)
        value = c_ast.CompoundLiteral(typename, c_ast.InitList([], coord), coord)
    else:
        value = (same_class_value(parser, initializer.expressions[0], member.dtype, direct=True)
                 if len(initializer.expressions) == 1 else None)
        if value is None:
            raise CppDiagnostic("cpp.unsupported.constructor-subobjects",
                                "this initialization of a member without a constructor is not implemented", coord)
    return c_ast.Assignment("=", field, value, coord)


def initialize(parser, member, this, initializer):
    """Call a selected C1 directly at the member's address; never zero/copy it.

    Returns None where the initialization has nothing to do.
    """
    require_declared_constructor(member)
    from pcc.frontends.cpp.constructors import constructor_call
    from pcc.frontends.cpp.anonymous_unions import field as member_field
    field = member_field(c_ast.ID(this.c_name, member.coord), "->", member, member.coord)
    arguments = [] if initializer is None else list(initializer.expressions)
    if initializer is not None and arguments:
        from pcc.frontends.cpp.conversion_functions import argument
        arguments = argument(parser, unqualified(member.dtype), arguments, member.coord, direct=True,
                             braces=initializer.direct_list)
        initializer = MemberArguments(arguments, initializer.direct_list)
    address = c_ast.UnaryOp("&", field, member.coord)
    if len(arguments) == 1 and unqualified(arguments[0].dtype) is unqualified(member.dtype):
        from pcc.frontends.cpp.class_result_guards import pending_node
        if pending_node(arguments[0].node):
            # [dcl.init]/17.6.1: the prvalue constructs the member itself.
            from pcc.frontends.cpp.class_result_lifetimes import construct
            from pcc.frontends.cpp.parser import Expression
            storage = Expression(address, PointerType(unqualified(member.dtype)))
            return construct(parser, arguments[0], member.dtype, storage, member.coord)
    elif not unqualified(member.dtype).definition.constructors.overloads:
        return _initialize_trivially(parser, member, field, initializer)
    # Omission default-initializes; an explicit empty () value-initializes.
    # The selected C1 owns whether value initialization first zeroes storage;
    # this must not be guessed from the mere presence of a declaration.
    return constructor_call(parser, unqualified(member.dtype), arguments, address, member.coord,
                            direct_list=initializer is not None and initializer.direct_list,
                            initialization_kind="value" if initializer is not None and not arguments else "default",
                            object_type=member.dtype, temporaries=True)
