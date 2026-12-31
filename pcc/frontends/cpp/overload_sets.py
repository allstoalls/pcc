"""Function names whose function a target type selects, N4659 [over.over].

The name of several functions or of a function template has no type. Overload
resolution sees an OverloadSet in its place: it converts to a pointer or a
reference to function if one function of the set has that type ([over.ics.rank]
gives an exact match), and it deduces nothing if the set has a template
([temp.deduct.call]/6). The arguments of a template follow from the target type
([temp.deduct.funcaddr]).
"""
from copy import copy

from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.types import (
    FunctionType, MemberPointerType, PointerType, ReferenceType, function_type, unqualified,
)


class OverloadSet:
    """What overload resolution knows about the argument `name`."""

    cpp_overload_set = True

    def __init__(self, parser, group, naming=None, declaring=None):
        self.parser, self.group = parser, group
        # `&C::f`: the class that names the member functions, and the one that declares them.
        self.naming, self.declaring = naming, declaring

    def __str__(self):
        return "overloaded function '" + self.group.name + "'"


def target_function(dtype):
    """The function type that a pointer or reference of this type refers to, or None.

    For a pointer to a member function it is the type of the pointer.
    """
    if isinstance(dtype, ReferenceType):
        return dtype.referent if function_type(dtype.referent) else target_function(dtype.referent)
    dtype = unqualified(dtype)
    if isinstance(dtype, MemberPointerType) and isinstance(dtype.function, FunctionType):
        return dtype
    return dtype.pointee if isinstance(dtype, PointerType) and function_type(dtype.pointee) else None


def _member(parser, origin, bindings):
    """The specialization of a member function template, seen through a using-declaration if that names it."""
    from pcc.frontends.cpp.member_template_instances import make_candidate
    member = make_candidate(parser, origin.used_member or origin, bindings)
    if origin.used_member is None:
        return member
    view = copy(member)
    view.used_member, view.class_owner, view.access = member, origin.class_owner, origin.access
    return view


def _specialization(parser, candidate, target):
    from pcc.frontends.cpp.retained_templates import default_argument
    from pcc.frontends.cpp.sema import function_specialization
    from pcc.frontends.cpp.templates import _deduce_type_pattern, declared_pair, names_member_types
    if len(candidate.parameters) != len(target.parameters):
        return None
    bindings = [None] * len(candidate.template_parameters)
    pairs = [declared_pair(*pair) for pair in zip(candidate.parameters, target.parameters)]
    pattern, matched = [FunctionType(result, tuple([pair[side] for pair in pairs]), target.language_linkage, target.form)
                        for side, result in enumerate((candidate.dtype, target.result))]
    if not _deduce_type_pattern(pattern, matched, bindings, 0):
        return None
    for parameter in candidate.template_parameters:
        if bindings[parameter.index] is None:
            bindings[parameter.index] = default_argument(candidate, parameter, bindings)
    if any([binding is None for binding in bindings]) or not names_member_types(candidate, tuple(bindings)):
        return None
    if getattr(candidate, "class_owner", None) is not None:
        selected = _member(parser, candidate, tuple(bindings))
    else:
        selected = function_specialization(candidate, tuple(bindings))
    parameters = tuple(map(unqualified, selected.parameters))
    return selected if (selected.dtype, parameters) == (target.result, target.parameters) and _throws_no_more(
        selected, target) else None


def _throws_no_more(function, target):
    """[over.over]/1: the function pointer conversion can only leave out a `noexcept`."""
    return not target.nothrow or function.nonthrowing


def nonstatic(candidate):
    return getattr(candidate, "class_owner", None) is not None and not getattr(candidate, "method_static", False)


def member_type(candidate):
    """The type of a non-static member function with its qualifiers."""
    return FunctionType(candidate.dtype, candidate.parameters, form=(
        bool(candidate.nonthrowing), ("const",) if candidate.method_const else (), candidate.method_ref_qualifier or ""))


def candidates(source, target):
    """The functions of the set that have the function type `target`. A template yields to a function."""
    group = source.group
    from pcc.frontends.cpp.deduced_results import use
    functions, specializations = [], []
    member, target = isinstance(target, MemberPointerType), getattr(target, "member", target)
    for candidate in group.overloads:
        # [over.over]/3: only a pointer to member function selects a non-static member function.
        if candidate.variadic or member != nonstatic(candidate):
            continue
        if member and candidate.template_parameters:
            if (("const",) if candidate.method_const else (), candidate.method_ref_qualifier or "") != target.form[1:]:
                continue
        elif member:
            use(candidate, candidate.coord)
            if member_type(candidate).formed(nothrow=False) == target.formed(nothrow=False) and _throws_no_more(
                    candidate, target):
                functions.append(candidate)
            continue
        if candidate.template_parameters:
            try:
                selected = _specialization(source.parser, candidate, target)
            except SubstitutionFailure:
                continue
            if selected is not None:
                specializations.append(selected)
        elif tuple(map(unqualified, candidate.parameters)) == target.parameters:
            use(candidate, candidate.coord)
            if candidate.dtype == target.result and _throws_no_more(candidate, target):
                functions.append(candidate)
    from pcc.frontends.cpp.template_ordering import most_specialized
    return functions or most_specialized(specializations)


def rank(source, destination):
    """The rank of converting the set to `destination`, or None."""
    target = target_function(destination)
    if target is None or not candidates(source, target):
        return None
    # [conv.mem]/2: a pointer to a member of a base converts to one of a derived class.
    return 0 if not isinstance(target, MemberPointerType) or unqualified(target.owner) is unqualified(source.declaring) else 2


def deduce(formal, source, bindings, explicit_count, matches):
    """[temp.deduct.call]/6: deduce from the one function that fits. `matches` deduces from one type."""
    if any([candidate.template_parameters for candidate in source.group.overloads]):
        return
    found = []
    for candidate in source.group.overloads:
        trial = list(bindings)
        dtype = FunctionType(candidate.dtype, candidate.parameters, candidate.language_linkage or "C++",
                             (bool(candidate.nonthrowing), (), ""))
        if nonstatic(candidate):
            dtype = MemberPointerType(source.declaring, member_type(candidate))
        elif not isinstance(formal, ReferenceType):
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
    found = candidates(expression.dtype, target)
    if not found:
        raise CppDiagnostic("cpp.no-matching-function",
                            "no overload of '" + group.name + "' has the target function type", coord)
    if len(found) > 1:
        raise CppDiagnostic("cpp.ambiguous-overload",
                            "several overloads of '" + group.name + "' have the target function type", coord)
    return found[0]
