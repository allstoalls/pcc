"""Local converting/list C1 arguments, N4659 [dcl.init.list], [over.match.copy].

The candidate-set guard excludes initializer-list/class-parameter constructors;
class-value arguments and nested braced clauses remain explicit boundaries.
Existing overload selection owns candidate ranking. This owner applies list
constraints afterward and sequences the selected parameter initializations.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.initializers import (
    ListInitializer,
    check_list_conversion,
    parse_initializer_list,
)
from pcc.frontends.cpp.types import ReferenceType, array_type, unqualified


def converting_candidates(group):
    """Copy-initialization excludes explicit constructors before ranking.

    Reuse the canonical symbols; the filtered overload view neither changes
    declaration identity/access nor makes an explicit constructor implicit.
    Copy-list-initialization does not use this filter.
    """
    from pcc.frontends.cpp.sema import Symbol
    candidates = Symbol(group.name, group.kind, group.coord)
    candidates.overloads = [candidate for candidate in group.overloads
                            if not getattr(candidate, "constructor_explicit", False)]
    return candidates


def parse_arguments(parser):
    initializer = parse_initializer_list(parser)
    arguments = []
    for clause in initializer.clauses:
        if isinstance(clause, ListInitializer):
            raise CppDiagnostic(
                "cpp.unsupported.constructor-list-initialization",
                "braced constructor arguments require list-specific overload resolution", clause.coord,
            )
        if is_class_type(clause.dtype) and len(initializer.clauses) == 1:
            # [over.match.list] reaches the copy constructor of this class.
            # The construction owner rejects every other class argument.
            return [clause]
        if is_class_type(clause.dtype):
            raise CppDiagnostic(
                "cpp.unsupported.class-initialization",
                "class constructor arguments require copy/conversion lifetime semantics", clause.node.coord,
            )
        arguments.append(parser._decay_array(clause))
    return arguments


def require_simple_candidates(group, coord, arguments, owner):
    # A declaration-only class-reference parameter is representable already.
    # Do not silently ignore such a candidate: it could be an initializer-list
    # constructor whose first-phase viability differs from scalar argument ranks.
    # A copy or move constructor takes a scalar only through a converting
    # constructor, which is then a better candidate itself.
    from pcc.frontends.cpp.constructors import is_copy_constructor
    scalars = not any(is_class_type(argument.dtype) or array_type(argument.dtype) for argument in arguments)
    for candidate in group.overloads:
        if scalars and is_copy_constructor(candidate, owner):
            continue
        for dtype in candidate.parameters:
            plain = unqualified(dtype.referent if isinstance(dtype, ReferenceType) else dtype)
            if is_class_type(plain) or array_type(plain):
                raise CppDiagnostic(
                    "cpp.unsupported.constructor-list-initialization",
                    "class/array constructor candidates require list-specific overload resolution", coord,
                )


def check_arguments(parser, arguments, parameters):
    """Apply narrowing after overload resolution, before parameter lowering."""
    from pcc.frontends.cpp.references import direct_binding
    for expression, dtype in zip(arguments, parameters):
        if isinstance(dtype, ReferenceType):
            if direct_binding(expression, dtype) or expression.xvalue_object is not None:
                continue
            dtype = unqualified(dtype.referent)  # The temporary that the reference binds.
        if not is_class_type(dtype):
            check_list_conversion(expression, dtype, parser.types, expression.node.coord)


def sequence_arguments(parser, arguments, parameters, *, result_type=None):
    """Evaluate each original clause/conversion once, in brace order.

    The caller already checked scalar copy-initialization/list conversions
    (including no implicit nullptr-to-bool conversion). A reference that
    cannot bind directly gets a temporary, as in an ordinary call. Saving the
    bound address, not the referent value, preserves aliasing across clauses.
    """
    from pcc.frontends.cpp.references import materialize_arguments
    declarations, values = [], []
    for expression, dtype in zip(arguments, parameters):
        coord = expression.node.coord
        if isinstance(dtype, ReferenceType):
            bound, (expression,) = materialize_arguments(parser, [expression], [dtype], coord, result_type=result_type)
            declarations.extend(bound)
        converted = parser._convert(expression, dtype, coord)
        name = parser._fresh_projection_name("__pcc_cpp_constructor_arg_")
        declarations.append(parser._decl(name, dtype, coord, converted))
        values.append(c_ast.ID(name, coord))
    return declarations, values
