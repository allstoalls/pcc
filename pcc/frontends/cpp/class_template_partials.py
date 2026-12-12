"""Bounded data-free class partial patterns; no guessing partial ordering.

Supports direct template-parameter slots, repeated type identities, and
concrete type/integral slots. Overlapping matching partials are explicit gaps;
no token rewriting, different nominal type, or use-site name lookup.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.templates import TypeParameter, ValueParameter, IntegralArgument, dependent, same_type, type_key


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.class-templates', message, coord)


def parse_partial(parser, previous, parameters, parent, keyword, name):
    from pcc.frontends.cpp.class_templates import ClassTemplatePattern, bind_arguments
    if previous is None or previous.kind != 'class-template' or previous.owner is not parent:
        unsupported(name.coord, 'partial class template requires its primary declaration in this namespace')
    primary = previous.dtype
    if any(getattr(param, 'default_type', None) is not None for param in parameters):
        unsupported(name.coord, 'partial class template defaults are not implemented')
    if any(key[0] is previous for key in parser.instance_registry.entries):
        unsupported(name.coord, 'partial class template after any use requires instantiation-point tracking')
    args = bind_arguments(parser, primary, allow_dependent=True, allow_function_patterns=True)
    if len(args) != len(primary.parameters):
        unsupported(name.coord, 'partial class template requires complete direct argument list')
    seen = set()
    for arg in args:
        if isinstance(arg, (TypeParameter, ValueParameter)):
            if arg.index >= len(parameters) or parameters[arg.index] is not arg:
                unsupported(name.coord, 'partial class template argument has foreign parameter identity')
            seen.add(arg.index)
        elif not isinstance(arg, IntegralArgument) and dependent(arg):
            unsupported(name.coord, 'nested dependent partial class patterns require recursive deduction')
    if seen != set(range(len(parameters))):
        unsupported(name.coord, 'all partial template parameters must be directly deducible')
    if len(seen) == len(args):
        unsupported(name.coord, 'partial template must constrain at least one primary argument')
    key = tuple(type_key(arg) for arg in args)
    if any(tuple(type_key(arg) for arg in old.partial_arguments) == key for old in primary.partial_patterns):
        raise CppDiagnostic('cpp.redeclaration', 'duplicate class template partial specialization', name.coord)
    result = ClassTemplatePattern(name.value, parameters, parent, keyword.value, name.coord)
    result.partial_arguments = args
    result.full_specialization = not parameters
    return result


def select(primary, arguments, coord):
    matches = []
    for partial in primary.partial_patterns:
        bindings = [None] * len(partial.parameters)
        for pattern, actual in zip(partial.partial_arguments, arguments):
            if isinstance(pattern, (TypeParameter, ValueParameter)):
                if isinstance(pattern, ValueParameter) != isinstance(actual, IntegralArgument):
                    break
                prior = bindings[pattern.index]
                if prior is not None and not same_type(prior, actual):
                    break
                bindings[pattern.index] = actual
            elif not same_type(pattern, actual):
                break
        else:
            if any(binding is None for binding in bindings):
                unsupported(coord, 'partial class template deduction remained incomplete')
            matches.append((partial, tuple(bindings)))
    full = [match for match in matches if getattr(match[0], 'full_specialization', False)]
    if len(full) == 1:
        return full[0]
    if len(matches) > 1:
        unsupported(coord, 'overlapping class partial specializations require partial ordering')
    return matches[0] if matches else (primary, arguments)
