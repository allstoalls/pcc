"""Function names whose function a target type selects, N4659 [over.over].

The name of several functions or of a function template has no type. Overload
resolution sees an OverloadSet in its place: it converts to a pointer or a
reference to function if one function of the set has that type ([over.ics.rank]
gives an exact match), and it deduces nothing if the set has a template
([temp.deduct.call]/6). The arguments of a template follow from the target type
([temp.deduct.funcaddr]).
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.types import FunctionType, PointerType, ReferenceType, function_type, unqualified


class OverloadSet:
    """What overload resolution knows about the argument `name`."""

    cpp_overload_set = True

    def __init__(self, group):
        self.group = group

    def __str__(self):
        return "overloaded function '" + self.group.name + "'"


def target_function(dtype):
    """The function type that a pointer or reference of this type refers to, or None."""
    if isinstance(dtype, ReferenceType):
        return dtype.referent if function_type(dtype.referent) else target_function(dtype.referent)
    dtype = unqualified(dtype)
    return dtype.pointee if isinstance(dtype, PointerType) and function_type(dtype.pointee) else None


def _specialization(candidate, target):
    from pcc.frontends.cpp.retained_templates import default_argument
    from pcc.frontends.cpp.sema import function_specialization
    from pcc.frontends.cpp.templates import _deduce_type_pattern, names_member_types
    bindings = [None] * len(candidate.template_parameters)
    pattern = FunctionType(candidate.dtype, candidate.parameters, target.language_linkage)
    if not _deduce_type_pattern(pattern, target, bindings, 0):
        return None
    for parameter in candidate.template_parameters:
        if bindings[parameter.index] is None:
            bindings[parameter.index] = default_argument(candidate, parameter, bindings)
    if any([binding is None for binding in bindings]) or not names_member_types(candidate, tuple(bindings)):
        return None
    selected = function_specialization(candidate, tuple(bindings))
    parameters = tuple(map(unqualified, selected.parameters))
    return selected if (selected.dtype, parameters) == (target.result, target.parameters) else None


def candidates(group, target):
    """The functions of the set that have the function type `target`. A template yields to a function."""
    from pcc.frontends.cpp.deduced_results import use
    functions, specializations = [], []
    for candidate in group.overloads:
        if candidate.variadic:
            continue
        if candidate.template_parameters:
            try:
                selected = _specialization(candidate, target)
            except SubstitutionFailure:
                continue
            if selected is not None:
                specializations.append(selected)
        elif tuple(map(unqualified, candidate.parameters)) == target.parameters:
            use(candidate, candidate.coord)
            if candidate.dtype == target.result:
                functions.append(candidate)
    return functions or specializations


def rank(source, destination):
    """The rank of converting the set to `destination`, or None."""
    target = target_function(destination)
    return 0 if target is not None and candidates(source.group, target) else None


def deduce(formal, source, bindings, explicit_count, matches):
    """[temp.deduct.call]/6: deduce from the one function that fits. `matches` deduces from one type."""
    if any([candidate.template_parameters for candidate in source.group.overloads]):
        return
    found = []
    for candidate in source.group.overloads:
        trial = list(bindings)
        dtype = FunctionType(candidate.dtype, candidate.parameters, candidate.language_linkage or "C++")
        if not isinstance(formal, ReferenceType):
            dtype = PointerType(dtype)
        if matches(formal, dtype, trial, explicit_count):
            found.append(trial)
    if len(found) == 1:
        bindings[:] = found[0]


def select(expression, dtype, coord):
    """The function that the initialization of `dtype` selects, or None if that is no function type."""
    target, group = target_function(dtype), expression.symbol
    if target is None:
        return None
    found = candidates(group, target)
    if not found:
        raise CppDiagnostic("cpp.no-matching-function",
                            "no overload of '" + group.name + "' has the target function type", coord)
    if len(found) > 1:
        raise CppDiagnostic("cpp.unsupported.function-pointers",
                            "ordering function templates for a target type is not implemented", coord)
    return found[0]
