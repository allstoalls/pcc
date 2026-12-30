"""Local converting/list C1 arguments, N4659 [dcl.init.list], [over.match.copy].

The candidate-set guard excludes initializer-list/class-parameter constructors;
class-value arguments and nested braced clauses remain explicit boundaries.
Existing overload selection owns candidate ranking. This owner applies list
constraints afterward and sequences the selected parameter initializations.
"""

from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.initializers import (
    check_list_conversion,
    parse_initializer_list,
)
from pcc.frontends.cpp.types import ReferenceType, array_type, function_type, unqualified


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
    """The clauses of the list ahead, as the arguments of a constructor."""
    return list_arguments(parser, parse_initializer_list(parser))


def list_arguments(parser, initializer):
    from pcc.frontends.cpp.braced_lists import arguments_of
    return [parser._decay_array(argument) for argument in arguments_of(initializer)]


def check_arguments(parser, arguments, parameters):
    """Apply narrowing after overload resolution, before parameter lowering."""
    from pcc.frontends.cpp.references import direct_binding
    for expression, dtype in zip(arguments, parameters):
        if isinstance(dtype, ReferenceType):
            if direct_binding(expression, dtype) or expression.xvalue_object is not None:
                continue
            if array_type(unqualified(dtype.referent)) or function_type(dtype.referent):
                continue  # No conversion makes an array or a function for the reference to bind.
            dtype = unqualified(dtype.referent)  # The temporary that the reference binds.
        if not is_class_type(dtype) and not getattr(expression.dtype, "cpp_braced_list", False):
            check_list_conversion(expression, dtype, parser.types, expression.node.coord)


def sequence_arguments(parser, arguments, parameters, *, result_type=None):
    """Evaluate each original clause/conversion once, in brace order.

    The caller already checked scalar copy-initialization/list conversions
    (including no implicit nullptr-to-bool conversion). A reference that
    cannot bind directly gets a temporary, as in an ordinary call. Saving the
    bound address, not the referent value, preserves aliasing across clauses.
    """
    from pcc.frontends.cpp.class_parameters import passed
    from pcc.frontends.cpp.constructors import convert_constructor_argument
    from pcc.frontends.cpp.empty_values import omitted
    from pcc.frontends.cpp.references import materialize_arguments
    declarations, values = [], []
    for expression, dtype in zip(arguments, parameters):
        coord = expression.node.coord
        bound, (expression,) = materialize_arguments(parser, [expression], [dtype], coord, result_type=result_type)
        declarations.extend(bound)
        if expression is None:
            values += omitted(dtype, coord)
            continue
        if expression.parameter_object:
            values.append(passed(expression, coord))
            continue
        converted = convert_constructor_argument(parser, expression, dtype, coord)
        name = parser._fresh_projection_name("__pcc_cpp_constructor_arg_")
        declarations.append(parser._decl(name, dtype, coord, converted))
        values.append(c_ast.ID(name, coord))
    return declarations, values
