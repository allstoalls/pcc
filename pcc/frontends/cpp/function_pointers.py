"""Pointers to functions: designators, conversions and indirect calls.

N4659 [conv.func], [over.over], [expr.unary.op], [expr.call]. A function name
is an lvalue of its function type; every value use converts it to a pointer.
An overloaded name has no type until a target selects one function.

A call through a pointer binds its arguments with the rules of a direct call
to one function of the pointed-to type. Nothing is known about the callee, so
no analysis may treat the call as one that cannot throw.

Definition-time template Patterns have no replay rules for these values and
keep their diagnostic. So do functions with an ellipsis and functions that
take or return a class by value for which class_result_abi.py has no convention.
"""
from pcc.frontends.c.ast import c_ast
from pcc.frontends.cpp.classes import is_class_type
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.sema import Symbol
from pcc.frontends.cpp.types import (
    FunctionType, PointerType, ReferenceType, array_type, contains_function, function_type,
    unqualified,
)


def unsupported(coord, detail):
    raise CppDiagnostic("cpp.unsupported.function-pointers", detail, coord)


def pointer_to_function(dtype):
    dtype = unqualified(dtype)
    return isinstance(dtype, PointerType) and function_type(dtype.pointee)


def _in_pattern(parser):
    return (getattr(parser, "parsing_template", False) or getattr(parser, "template_function", None) is not None
            or getattr(parser, "instantiating_template", False))


def require_object(parser, dtype, coord):
    """An object or parameter holds pointers to functions, never a function."""
    if not contains_function(dtype):
        return
    if _in_pattern(parser):
        unsupported(coord, "function pointers in template definitions are not implemented")
    leaf = unqualified(dtype)
    while array_type(leaf):
        leaf = unqualified(leaf.element)
    if isinstance(leaf, ReferenceType):
        return
    if function_type(leaf):
        unsupported(coord, "a declaration through a function type alias is not implemented")


def require_value(parser, dtype, coord):
    if contains_function(dtype) and _in_pattern(parser):
        unsupported(coord, "function pointers in template definitions are not implemented")


def require_class_operands(parser, types, coord):
    """The by-value classes of a function type: C aggregates, and empty classes that no register holds.

    `types` are the result and the parameters.
    """
    from pcc.frontends.cpp.class_result_abi import in_memory
    from pcc.frontends.cpp.class_values import available
    from pcc.frontends.cpp.empty_values import left_out, returned
    for position, dtype in enumerate(types):
        owner = unqualified(dtype)
        if not is_class_type(owner):
            continue
        complete_layout = getattr(owner, "complete_layout", None)
        if complete_layout is not None and not owner.complete:
            complete_layout(coord)
        if not available(parser, owner) and not (
                left_out(parser, owner, coord) if position else returned(parser, owner)) and not in_memory(owner, coord):
            unsupported(coord, "function types with by-value classes require their call ABI")


def _type_of(parser, selected, coord):
    from pcc.frontends.cpp.deduced_results import use
    use(selected, coord)
    if selected.variadic:
        unsupported(coord, "pointers to functions with an ellipsis are not implemented")
    require_class_operands(parser, (selected.dtype,) + selected.parameters, coord)
    return FunctionType(selected.dtype, selected.parameters, selected.language_linkage or "C++")


def _designated(parser, selected, coord):
    from pcc.frontends.cpp.deleted_functions import require_usable
    from pcc.frontends.cpp.parser import Expression
    require_usable(selected, coord)
    dtype = _type_of(parser, selected, coord)
    return Expression(c_ast.ID(selected.c_name, coord), dtype, True, static_address=selected, decltype_entity=dtype)


def overloaded(expression):
    """A function name that still needs a target to select its function."""
    return expression.symbol is not None and expression.symbol.kind == "function"


def designator(parser, group, coord):
    """The value of a function name that is not called directly."""
    from pcc.frontends.cpp.parser import Expression
    if not _in_pattern(parser) and len(group.overloads) == 1 and not group.overloads[0].template_parameters:
        selected = group.overloads[0]
        if getattr(selected, "class_owner", None) is None:
            from pcc.frontends.cpp.class_template_members import request_body
            request_body(parser, selected, coord)
            return _designated(parser, selected, coord)
        if getattr(selected, "method_static", False):
            # [class.static.mfct]: an ordinary function in the class's scope.
            parser.scope.check_named_member_access(selected, coord)
            if not parser.unevaluated_depth:
                from pcc.frontends.cpp.class_template_members import request_body
                request_body(parser, selected, coord)
            return _designated(parser, selected, coord)
    return Expression(c_ast.ID(group.c_name, coord), group.dtype, symbol=group)


def _mentions(key, index):
    """Whether a type_key() names the template parameter at `index`."""
    if not isinstance(key, tuple):
        return False
    return key[:2] in (("parameter", index), ("value-parameter", index)) or any(_mentions(part, index) for part in key)


def _partial_arguments(parser, candidate, explicit, coord):
    """[over.over]/2: the arguments that `f<A>` leaves out.

    The target type can supply those that the function type names. The others
    take their defaults, and without one the template is no candidate.
    """
    from pcc.frontends.cpp.retained_templates import default_argument
    from pcc.frontends.cpp.templates import bind_explicit, type_key
    signature = tuple(map(type_key, (candidate.dtype,) + candidate.parameters))
    bindings = bind_explicit(candidate.template_parameters, explicit, parser.types, candidate.bind_signature_type)
    named = False
    for parameter in candidate.template_parameters[len(explicit):]:
        if _mentions(signature, parameter.index):
            named = True
            continue
        bindings[parameter.index] = default_argument(candidate, parameter, bindings)
        if bindings[parameter.index] is None:
            return None
    if named:
        raise CppDiagnostic("cpp.unsupported.template-id-values",
                            "deducing the other arguments of a function template-id from its target type is not implemented",
                            coord)
    return tuple(bindings)


def template_id_designator(parser, group, explicit, coord):
    """[over.over]/4: `f<int>` as a value, when it names one specialization."""
    members = getattr(group, "class_owner", None) is not None
    if _in_pattern(parser) or members and not all([candidate.method_static for candidate in group.overloads]):
        raise CppDiagnostic("cpp.unsupported.template-id-values",
                            "a function template-id is implemented only as a direct call here", coord)
    from pcc.frontends.cpp.deleted_functions import require_usable
    from pcc.frontends.cpp.member_template_instances import make_candidate, request_selected
    from pcc.frontends.cpp.parameter_packs import expanded
    from pcc.frontends.cpp.sema import function_specialization
    from pcc.frontends.cpp.templates import deduce, names_member_types
    found, errors = [], []
    for candidate in expanded(group, None, explicit).overloads:
        parameters = candidate.template_parameters
        if len(parameters) < len(explicit) or not parameters:
            continue
        try:
            if len(parameters) == len(explicit):
                bindings = deduce(candidate, candidate.parameters, explicit, parser.types)
            else:
                bindings = _partial_arguments(parser, candidate, explicit, coord)
            if bindings is not None and names_member_types(candidate, bindings):
                found.append(make_candidate(parser, candidate, bindings) if members
                             else function_specialization(candidate, bindings, explicit))
        except CppDiagnostic as error:  # [temp.deduct]/8
            if error.code.startswith("cpp.unsupported."):
                raise
            errors.append(error)
    if not found and errors:
        raise errors[0]
    if not found:
        raise CppDiagnostic("cpp.no-matching-function",
                            "no function template '" + group.name + "' accepts these arguments", coord)
    if len(found) > 1:
        raise CppDiagnostic("cpp.unsupported.template-id-values",
                            "selecting an overloaded function template-id by its target type is not implemented", coord)
    selected = found[0]
    if members:
        parser.scope.check_named_member_access(selected, coord)
        selected = request_selected(parser, selected, coord)
        parser._check_call_value_abi(selected, coord)
        return _designated(parser, selected, coord)
    require_usable(selected, coord)
    parser._check_call_value_abi(selected, coord)
    origin = selected.template_origin
    if origin.bind_signature_type is not None:
        from pcc.frontends.cpp.retained_templates import require_specialization
        require_specialization(parser, selected, coord)
    if not parser.unevaluated_depth:
        selected = parser.instance_registry.request((origin, selected.template_arguments), selected,
                                                    context=coord).value
    return _designated(parser, selected, coord)


def same_function(first, second):
    """Equal apart from language linkage, which no pcc target's ABI uses."""
    return (first.result == second.result and first.parameters == second.parameters)


def select(parser, expression, dtype, coord):
    """[over.over]: the overload whose type is the target's function type."""
    if not overloaded(expression) or not pointer_to_function(dtype) or _in_pattern(parser):
        return expression
    target = unqualified(dtype).pointee
    candidates = [candidate for candidate in expression.symbol.overloads
                  if not candidate.variadic and candidate.parameters == target.parameters
                  and candidate.dtype == target.result]
    if any(candidate.template_parameters for candidate in expression.symbol.overloads) and not any(
            not candidate.template_parameters for candidate in candidates):
        unsupported(coord, "the address of a function template specialization is not implemented")
    candidates = [candidate for candidate in candidates if not candidate.template_parameters]
    if any(getattr(candidate, "class_owner", None) is not None for candidate in expression.symbol.overloads):
        unsupported(coord, "the address of a member function is not implemented")
    if not candidates:
        raise CppDiagnostic("cpp.no-matching-function",
                            "no overload of '" + expression.symbol.name + "' has the target function type", coord)
    return _designated(parser, candidates[0], coord)


def decay(parser, expression):
    """[conv.func]: an lvalue of function type becomes a pointer."""
    if not function_type(expression.dtype):
        return expression
    from pcc.frontends.cpp.constants import unmodeled
    from pcc.frontends.cpp.parser import Expression
    node, dtype = expression.node, PointerType(unqualified(expression.dtype))
    if isinstance(node, c_ast.UnaryOp) and node.op == "*":
        node = node.expr
    result = Expression(node, dtype, static_address=expression.static_address, constant_fact=unmodeled(
        dtype, "function address constant proof is not implemented", expression.node.coord))
    result.array_object = expression
    return result


def names_function(parser, expression, dtype, coord):
    """Whether the value is one named function's address, a constant ([expr.const]/5)."""
    if not pointer_to_function(dtype):
        return False
    selected = select(parser, expression, dtype, coord)
    if function_type(selected.dtype):
        return isinstance(selected.node, c_ast.ID)  # not `*pointer`
    return (pointer_to_function(selected.dtype) and isinstance(selected.node, c_ast.UnaryOp)
            and selected.node.op == "&" and isinstance(selected.node.expr, c_ast.ID))


def linkage_conversion(source, destination):
    """[dcl.link]/1 makes the types distinct; the supported ABIs do not."""
    return (pointer_to_function(source) and pointer_to_function(destination)
            and same_function(unqualified(source).pointee, unqualified(destination).pointee))


def callable_value(dtype):
    return function_type(dtype) or pointer_to_function(dtype)


def _named_function(callee):
    """The name of the function when the callee is only its address.

    A cast can give the address another type, and a comma has another effect.
    """
    node = callee.node
    if isinstance(node, c_ast.UnaryOp) and node.op == "&":
        node = node.expr
    name = getattr(callee.static_address, "c_name", None)
    return name if isinstance(node, c_ast.ID) and node.name == name else None


def plan_result(parser, candidate, coord):
    """Give the unnamed function behind a pointer the ABI of a class result in memory."""
    from pcc.frontends.cpp.class_result_abi import in_memory
    from pcc.frontends.cpp.class_result_declarations import plan_for
    if in_memory(candidate.dtype, coord):
        plan_for(parser, candidate, coord)


def call(parser, callee, coord):
    """Call through `callee`; the opening parenthesis is already consumed."""
    if _in_pattern(parser):
        unsupported(coord, "calls through function pointers in template definitions are not implemented")
    arguments = parser._call_arguments()
    callee = parser._decay_array(callee)
    target = unqualified(callee.dtype).pointee
    name, declaration = _named_function(callee), None
    if name is None:
        # [expr.call]/5: the callee is evaluated before every argument.
        name = parser._fresh_projection_name("__pcc_cpp_callee_")
        declaration = parser._decl(name, callee.dtype, coord, callee.node)
    candidate = Symbol(name, "function", coord, dtype=target.result, parameters=target.parameters)
    candidate.language_linkage = target.language_linkage
    require_class_operands(parser, (target.result, *target.parameters), coord)
    plan_result(parser, candidate, coord)
    group = Symbol(name, "function", coord)
    group.overloads = [candidate]
    return parser._call_expression(group, arguments, coord, callee=[] if declaration is None else [declaration])
