"""Data members of reference type.

N4659 [class.base.init]/8, [class.ctor]/5, [class.copy.assign]/7, [expr.ref]/4.
The C record holds the address of the referent, so a copied object refers to
the same one. A constructor binds the member in a mem-initializer, or an
aggregate list does. Without one the class cannot be default-initialized, and
it never has an implicit assignment. A member of rvalue reference type also
deletes the implicit copy constructor ([class.copy.ctor]/10). The implicit move
binds it to the same object.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import ReferenceType, array_type, contains_function, unqualified


def reference(dtype):
    return isinstance(unqualified(dtype), ReferenceType)


def rvalue_reference(dtype):
    return reference(dtype) and unqualified(dtype).rvalue


def check_declared(owner, symbol, mutable):
    """Reject the reference members that are ill-formed or not implemented."""
    if mutable:
        raise CppDiagnostic("cpp.invalid-mutable", "a mutable member cannot be a reference", symbol.coord)
    if owner.is_union:
        raise CppDiagnostic("cpp.invalid-union-member", "a union cannot have a reference member", symbol.coord)


def named(expression_type, node, symbol, coord):
    """The referent, for the record's field `node`. It is an lvalue and has only its own qualifiers."""
    from pcc.frontends.cpp.classes import is_class_type
    referent = unqualified(symbol.dtype).referent
    no_fetch = is_class_type(referent) or unqualified(referent) == "nullptr"
    return expression_type(c_ast.UnaryOp("*", node, coord), referent, True, decltype_entity=symbol.dtype,
                           discarded_known=no_fetch, discarded_node=node if no_fetch else None)


def bound(parser, member, expression, coord):
    """The address that initializes the member."""
    from pcc.frontends.cpp.references import bind
    dtype = unqualified(member.dtype)
    if expression is None:
        raise CppDiagnostic("cpp.reference-initializer-required", "a reference member needs an object to refer to", coord)
    if contains_function(dtype):
        from pcc.frontends.cpp.function_pointers import select
        expression = select(parser, expression, dtype, coord)
    expression = _given(parser, expression, dtype, coord)
    if _temporary(parser, expression, dtype):
        raise CppDiagnostic("cpp.invalid-reference-binding",
                            "a reference member cannot refer to a temporary object", coord)
    return bind(parser, expression, dtype, coord, allow_class=True)


def _given(parser, expression, dtype, coord):
    """What a conversion function of a class gives to a reference of this type, or the expression itself."""
    from pcc.frontends.cpp.conversion_functions import converted, referent
    from pcc.frontends.cpp.references import binds_temporary
    expression = referent(parser, expression, dtype, coord)
    if contains_function(dtype) or array_type(dtype.referent) or not (dtype.rvalue or binds_temporary(dtype.referent)):
        return expression
    return converted(parser, expression, unqualified(dtype.referent), coord)


def _temporary(parser, expression, dtype):
    """Whether a reference of this type binds to a temporary object that the initialization creates."""
    from pcc.frontends.cpp.references import base_compatible, conversion_rank, directly_compatible, referred_object
    expression = referred_object(expression, dtype)
    if dtype.rvalue:
        return not expression.materialized and conversion_rank(
            expression.dtype, dtype, expression.lvalue, parser.types, expression.null_pointer) is not None
    return not expression.lvalue and not (directly_compatible(expression.dtype, dtype, expression.lvalue)
                                          or base_compatible(expression.dtype, dtype, expression.lvalue))


def element(parser, expression, dtype, coord):
    """The address that initializes a reference member of an aggregate from an element of its list."""
    from pcc.frontends.cpp.references import bind
    expression = _given(parser, expression, unqualified(dtype), coord)
    if _temporary(parser, expression, unqualified(dtype)):
        raise CppDiagnostic("cpp.unsupported.references",
                            "a reference member of an aggregate that extends a temporary object is not implemented", coord)
    return bind(parser, expression, dtype, coord, allow_class=True)
