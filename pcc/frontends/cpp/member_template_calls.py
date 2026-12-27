"""Overload and call boundary for templates on an ordinary (non-template) class.

The implicit object participates in overload ranking, not in deduction of the
source template's explicit parameter list. Do not register or emit a body while
forming candidates. The selected concrete member reuses the ordinary call path.
"""
from copy import copy

from pcc.frontends.cpp.array_references import argument_types, lvalue_arrays, separate
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.sema import Symbol, resolve_overload
from pcc.frontends.cpp.templates import deduce, names_member_types
from pcc.frontends.cpp.types import PointerType, unqualified


def has_templates(group):
    return any(method.template_parameters for method in group.overloads)


def active_definition(parser):
    return bool(getattr(getattr(parser, 'template_function', None),
                        'ordinary_member_template', False))


def active_instance(parser):
    origin = getattr(getattr(parser, 'member_function', None), 'template_origin', None)
    return getattr(origin, 'class_owner', None) is not None


def select(parser, group, receiver, arguments, coord, explicit=None):
    survey, binding_errors = candidates(parser, group, arguments, coord, explicit, rvalue=receiver.rvalue_object)
    if not survey.overloads and binding_errors and all(
            exc.code == binding_errors[0].code for exc in binding_errors):
        raise binding_errors[0]
    actuals = [receiver] + arguments
    selected = resolve_overload(survey, argument_types(actuals), parser.types, coord,
                                [a.null_pointer for a in actuals],
                                [a.lvalue or a.assignment_result for a in actuals])
    return selected.member_origin


def candidates(parser, group, arguments, coord, explicit=None, rvalue=False):
    """The candidates, with the object as first parameter, and the errors of those that were not examined.

    `rvalue`: the object is that of an rvalue.
    """
    from pcc.frontends.cpp.member_template_instances import make_candidate
    from pcc.frontends.cpp.members import accepting_object, object_pointer_type
    from pcc.frontends.cpp.parameter_packs import expanded
    survey = Symbol(group.name, 'function', coord)
    decayed = argument_types(arguments)
    _types, arrays = separate(decayed)
    lvalues = [a.lvalue or a.assignment_result or array for a, array in zip(arguments, lvalue_arrays(decayed))]
    binding_errors = []
    for origin in accepting_object(expanded(group, _types, explicit).overloads, rvalue):
        method = origin
        defaults = tuple(getattr(origin, 'default_arguments', (None,) * len(origin.parameters)))
        if origin.template_parameters:
            omitted = len(arguments) < len(origin.parameters)
            if omitted and any(default is None for default in defaults[len(arguments):]):
                continue
            try:
                bindings = deduce(origin, [a.dtype for a in arguments[:len(origin.parameters)]], explicit, parser.types,
                                 unbound_is_nonviable=True, omitted_arguments=omitted, arrays=arrays,
                                 lvalues=lvalues if origin.bind_signature_type is not None else ())
            except SubstitutionFailure:
                continue
            except CppDiagnostic as exc:
                # A capability error is not a substitution failure. This
                # candidate could be the best, so never silently discard it.
                if exc.code.startswith('cpp.unsupported.'):
                    raise
                binding_errors.append(exc)
                continue
            if bindings is None:
                continue
            from pcc.frontends.cpp.member_template_substitution import immediate_reference_to_void
            if immediate_reference_to_void(origin, bindings) or not names_member_types(origin, bindings):
                continue
            try:
                method = make_candidate(parser, origin.used_member or origin, bindings)
            except SubstitutionFailure:
                continue
            if origin.used_member is not None:
                view = copy(method)
                view.used_member, view.class_owner, view.access = method, origin.class_owner, origin.access
                method = view
        elif explicit is not None:
            continue
        # Reuse ordinary conversion ranking, including reference value category
        # and const object, with non-template preference only on tied ranks.
        candidate = Symbol(method.name, 'function', coord, dtype=method.dtype,
                           parameters=(object_pointer_type(method),) + method.parameters)
        candidate.neutral_object = getattr(method, 'method_static', False)
        candidate.template_origin = method.template_origin
        candidate.explicitly_specialized = getattr(method, 'explicitly_specialized', False)
        candidate.variadic = method.variadic
        candidate.member_origin = method
        candidate.deleted = getattr(method, 'deleted', False)
        candidate.default_arguments = (None,) + defaults
        survey.overloads.append(candidate)
    return survey, binding_errors


def selected_member(parser, group, receiver, arguments, coord):
    """The member of the overload set, which can have templates, for these arguments."""
    from pcc.frontends.cpp.members import select_member_overload
    choose = select if has_templates(group) else select_member_overload
    return choose(parser, group, receiver, arguments, coord)


def _check_access(parser, selected, receiver, owner, coord, naming=None):
    """[class.access.base]/5, [class.protected]: through the class of the object, or of the qualified name."""
    if receiver is None and getattr(selected, 'method_static', False):
        from pcc.frontends.cpp.members import check_static_access
        check_static_access(parser.scope, selected, naming, coord)
        return
    if receiver is None:
        parser.scope.check_named_member_access(selected, coord)
        return
    owner = owner or unqualified(unqualified(receiver.dtype).pointee)
    if owner is selected.class_owner:
        parser.scope.check_member_access(selected, coord)
        return
    from pcc.frontends.cpp.inheritance import require_member_access
    require_member_access(parser.scope, selected, owner, owner, coord)


def call(parser, group, receiver, arguments, coord, *, explicit=None, named=False,
         virtual_dispatch=True, object_class=None, naming=None):
    from pcc.frontends.cpp.member_template_instances import request_selected
    from pcc.frontends.cpp.members import call_member, call_static_member, single_overload
    from pcc.frontends.cpp.parser import Expression
    if active_definition(parser) and named:
        from pcc.frontends.cpp.member_template_patterns import pattern_named_call
        return pattern_named_call(parser, group, arguments, coord, virtual_dispatch, explicit=explicit)
    if active_definition(parser) or getattr(parser, 'class_template_method', None) is not None:
        raise CppDiagnostic('cpp.unsupported.member-templates',
                            'a member template-id in a dependent call requires call replay', coord)
    if named:
        try:
            receiver = parser._implicit_object(group.class_owner, coord)
        except CppDiagnostic as exc:
            if exc.code not in ('cpp.nonstatic-member-without-object', 'cpp.lambda-uncaptured'):
                raise
            receiver, missing = None, exc
    actuals = [parser._decay_array(arg) for arg in arguments]
    probe = receiver if receiver is not None else Expression(None, PointerType(group.class_owner))
    selected = select(parser, group, probe, actuals, coord, explicit)
    _check_access(parser, selected, None if named else receiver, object_class, coord, naming)
    is_static = getattr(selected, 'method_static', False)
    if receiver is None and not is_static:
        raise missing
    from pcc.frontends.cpp.member_using import selected as used_member
    selected, receiver = used_member(parser, selected, receiver, coord)
    parser._check_call_value_abi(selected, coord)
    if (parser.constant_manifest and selected.template_origin is not None
            and selected.template_origin.constexpr_function):
        parser.constant_calls.used.add((selected.template_origin, selected.template_arguments))
        parser.lowered.select(selected, lambda at: request_selected(parser, selected, at))
    elif selected.template_origin is not None and not parser.unevaluated_depth:
        selected = request_selected(parser, selected, coord)
    if parser.unevaluated_depth:
        from pcc.frontends.cpp.exceptions import declare_nonthrowing
        declare_nonthrowing(parser, selected)
    single = single_overload(group, selected, coord)
    if is_static:
        return call_static_member(parser, single, actuals, coord,
                                  None if named or receiver is None else receiver.node, check_access=False)
    return call_member(parser, single, receiver, actuals, coord, True,
                       virtual_dispatch=virtual_dispatch, check_access=False)


def signature_operation(parser, operation, *args, **kwargs):
    """Admit only the header type operators owned by this declaration."""
    previous = getattr(parser, 'function_template_type_patterns', False)
    parser.function_template_type_patterns = True
    try:
        return operation(*args, **kwargs)
    finally:
        parser.function_template_type_patterns = previous
