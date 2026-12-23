"""Structural deduction for class partial specializations.

Direct and nested parameters use the same bindings. Compare matching
type patterns by deduction in both directions. An argument from which nothing
can be deduced is formed from the other bindings (retained_types.py).
Incomparable matches, overlapping pack patterns and overlapping patterns with
such an argument remain explicit diagnostics.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.template_ordering import template_id
from pcc.frontends.cpp.templates import (
    ArrayBoundParameter, IntegralArgument, TypeParameter, ValueParameter, dependent, same_type, type_key,
)
from pcc.frontends.cpp.types import (
    ArrayType, ConstType, FunctionType, PointerType, ReferenceType, VolatileType, without_qualifier,
)


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.class-templates', message, coord)


def parse_partial(parser, previous, parameters, parent, keyword, name, pack=None):
    """The pattern of the template-id ahead. `pack` is the declaration of its own pack."""
    from pcc.frontends.cpp.class_templates import ClassTemplatePattern, bind_arguments
    if previous is None or previous.kind != 'class-template' or previous.owner is not parent:
        unsupported(name.coord, 'partial class template requires its primary declaration in this namespace')
    primary = previous.dtype
    from pcc.frontends.cpp.template_defaults import has_default
    if any(map(has_default, parameters)):
        unsupported(name.coord, 'partial class template defaults are not implemented')
    parser.partial_template_patterns = (parameters, parent, pack)
    try:
        args = bind_arguments(parser, primary, allow_dependent=True, allow_function_patterns=True,
                              partial_pattern=True)
    finally:
        parser.partial_template_patterns = None
    expansion = bool(args) and args[-1] is pack and pack is not None
    if pack is not None and not expansion:
        # [temp.class.spec]/8.3 and [temp.deduct.type]/5: nothing would deduce it.
        raise CppDiagnostic('cpp.invalid-pack', 'the pack of a partial specialization must end its argument list',
                            name.coord)
    if expansion:
        args = args[:-1]
    if len(args) != len(primary.parameters) and not primary.variadic:
        unsupported(name.coord, 'partial class template requires complete direct argument list')
    seen = set()
    constrained = False
    pending = list(args)
    while pending:
        arg = pending.pop()
        if isinstance(arg, ReferenceType):
            constrained = True
            pending.append(arg.referent)
        elif isinstance(arg, (ConstType, VolatileType)):
            constrained = True
            pending.append(arg.base)
        elif isinstance(arg, PointerType):
            constrained = True
            pending.append(arg.pointee)
        elif isinstance(arg, ArrayType):
            constrained = True
            pending.append(arg.element)
            if isinstance(arg.bound, ArrayBoundParameter):
                pending.append(arg.bound.parameter)
        elif isinstance(arg, FunctionType):
            constrained = True
            pending.extend((arg.result, *arg.parameters))
        elif getattr(arg, 'cpp_template_id_pattern', False):
            constrained = True
            pending.extend(arg.arguments)
        elif getattr(arg, 'cpp_nondeduced_argument', False):
            constrained = True
        elif isinstance(arg, (TypeParameter, ValueParameter)):
            if arg.index >= len(parameters) or parameters[arg.index] is not arg:
                unsupported(name.coord, 'partial class template argument has foreign parameter identity')
            seen.add(arg.index)
        elif not isinstance(arg, IntegralArgument) and dependent(arg):
            unsupported(name.coord, 'nested dependent partial class patterns require recursive deduction')
    if seen != set(range(len(parameters))):
        unsupported(name.coord, 'all partial template parameters must be directly deducible')
    if (not constrained and len(seen) == len(args) and expansion == primary.variadic
            and len(args) == len(primary.parameters)):
        unsupported(name.coord, 'partial template must constrain at least one primary argument')
    key = tuple(type_key(arg) for arg in args) + (expansion,)
    if any(tuple(type_key(arg) for arg in old.partial_arguments) + (old.argument_expansion,) == key
           for old in primary.partial_patterns):
        raise CppDiagnostic('cpp.redeclaration', 'duplicate class template partial specialization', name.coord)
    result = ClassTemplatePattern(name.value, parameters, parent, keyword.value, name.coord)
    result.partial_arguments, result.argument_expansion = args, expansion
    if expansion:
        result.variadic, result.pack_name, result.pack_type = True, pack.name, pack.dtype
    result.full_specialization = not parameters
    if any(key[0] is previous and match(result, key[1]) is not None
           for key in parser.instance_registry.entries):
        unsupported(name.coord, 'a specialization of a class template after a use that it matches '
                                'requires instantiation-point tracking')
    return result


def match(partial, arguments):
    """The bindings with which `partial` names these arguments, or None."""
    count = len(partial.partial_arguments)
    if len(arguments) < count or len(arguments) > count and not partial.argument_expansion:
        return None
    bindings = [None] * len(partial.parameters)
    pending, formed = [], []
    for pattern, actual in zip(partial.partial_arguments, arguments):
        (formed if getattr(pattern, 'cpp_nondeduced_argument', False) else pending).append((pattern, actual))
    while pending:
        pattern, actual = pending.pop()
        while isinstance(pattern, (ConstType, VolatileType, PointerType, ReferenceType)):
            if isinstance(pattern, ReferenceType):
                if not isinstance(actual, ReferenceType) or pattern.rvalue != actual.rvalue:
                    return None
                pattern, actual = pattern.referent, actual.referent
            elif isinstance(pattern, (ConstType, VolatileType)):
                actual = without_qualifier(actual, type(pattern))
                if actual is None:
                    return None
                pattern = pattern.base
            else:
                if not isinstance(actual, PointerType) or pattern.restricted != actual.restricted:
                    return None
                pattern, actual = pattern.pointee, actual.pointee
        if isinstance(pattern, ArrayType):
            if not isinstance(actual, ArrayType):
                return None
            pending.append((pattern.element, actual.element))
            if isinstance(pattern.bound, ArrayBoundParameter):
                bound = pattern.bound.argument(actual.bound)
                if bound is None:
                    return None
                pending.append((pattern.bound.parameter, bound))
            elif pattern.bound != actual.bound:
                return None
        elif isinstance(pattern, FunctionType):
            if (not isinstance(actual, FunctionType)
                    or pattern.language_linkage != actual.language_linkage
                    or len(pattern.parameters) != len(actual.parameters)):
                return None
            pending.append((pattern.result, actual.result))
            pending.extend(zip(pattern.parameters, actual.parameters))
        elif getattr(pattern, 'cpp_template_id_pattern', False):
            symbol, named = template_id(actual)
            if symbol is not pattern.symbol or len(named) != len(pattern.arguments):
                return None
            pending.extend(zip(pattern.arguments, named))
        elif isinstance(pattern, (TypeParameter, ValueParameter)):
            if isinstance(pattern, ValueParameter) != isinstance(actual, IntegralArgument):
                return None
            prior = bindings[pattern.index]
            if prior is not None and not same_type(prior, actual):
                return None
            bindings[pattern.index] = actual
        elif not same_type(pattern, actual):
            return None
    for pattern, actual in formed:
        dtype = pattern.bind(bindings)
        if dtype is None or not same_type(dtype, actual):
            return None
    return tuple(bindings) + tuple(arguments[count:])


def _more_specialized(candidate, other):
    """[temp.class.order] A narrower type pattern deduces only one way."""
    if (candidate.argument_expansion or other.argument_expansion
            or any(getattr(argument, 'cpp_nondeduced_argument', False)
                   for argument in (*candidate.partial_arguments, *other.partial_arguments))
            or any(isinstance(param, ValueParameter)
                   for param in (*candidate.parameters, *other.parameters))):
        return False
    return (match(other, candidate.partial_arguments) is not None
            and match(candidate, other.partial_arguments) is None)


def select(primary, arguments, coord):
    matches = []
    for partial in primary.partial_patterns:
        bindings = match(partial, arguments)
        if bindings is None:
            continue
        if any(binding is None for binding in bindings):
            unsupported(coord, 'partial class template deduction remained incomplete')
        matches.append((partial, bindings))
    full = [match for match in matches if getattr(match[0], 'full_specialization', False)]
    if len(full) == 1:
        return full[0]
    if len(matches) > 1:
        for candidate, bindings in matches:
            if all(candidate is other or _more_specialized(candidate, other)
                   for other, _ in matches):
                return candidate, bindings
        unsupported(coord, 'overlapping class partial specializations require partial ordering')
    return matches[0] if matches else (primary, arguments)
