"""Structural deduction for class partial specializations.

Direct and nested parameters use the same bindings. Compare matching
type patterns by deduction in both directions. An argument from which nothing
can be deduced is formed from the other bindings (retained_types.py).
Incomparable matches, overlapping pack patterns and overlapping patterns with
such an argument remain explicit diagnostics.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.template_ordering import template_id
from pcc.frontends.cpp.template_template_parameters import accepts, bind, matched_arguments, takes_pack
from pcc.frontends.cpp.templates import (
    ArrayBoundParameter, IntegralArgument, TemplateParameter, TypeParameter, ValueParameter, dependent, same_type, type_key,
)
from pcc.frontends.cpp.types import (
    ArrayType, ConstType, FunctionType, MemberPointerType, PointerType, ReferenceType, VolatileType,
    without_qualifier,
)


def unsupported(coord, message):
    raise CppDiagnostic('cpp.unsupported.class-templates', message, coord)


def parse_arguments(parser, primary, parameters, parent):
    """The arguments ahead, which can name these template parameters."""
    from pcc.frontends.cpp.class_templates import bind_arguments
    parser.partial_template_patterns = (parameters, parent)
    try:
        return bind_arguments(parser, primary, allow_dependent=True, allow_function_patterns=True,
                              partial_pattern=True)
    finally:
        parser.partial_template_patterns = None


def parse_partial(parser, previous, parameters, parent, keyword, name, packs=None):
    """The pattern of the template-id ahead. `packs` is the PartialPack that it is a variant of."""
    from pcc.frontends.cpp.class_templates import ClassTemplatePattern
    if previous is None or previous.kind != 'class-template' or previous.owner is not parent:
        unsupported(name.coord, 'partial class template requires its primary declaration in this namespace')
    from pcc.frontends.cpp.class_templates import check_class_key
    primary = previous.dtype
    check_class_key(primary, keyword.value, name)
    from pcc.frontends.cpp.template_defaults import has_default
    if any(map(has_default, parameters)):
        unsupported(name.coord, 'partial class template defaults are not implemented')
    args = parse_arguments(parser, primary, parameters, parent)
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
        elif isinstance(arg, MemberPointerType):
            constrained = True
            pending.extend((arg.owner, arg.function))
        elif getattr(arg, 'cpp_template_id_pattern', False):
            constrained = True
            pending.extend(arg.arguments)
            if arg.symbol.template_parameter is not None:
                pending.append(arg.symbol.template_parameter)
        elif getattr(arg, 'cpp_nondeduced_argument', False) or getattr(arg, 'cpp_omitted_default', False):
            constrained = True
        elif isinstance(arg, (TypeParameter, ValueParameter)):
            if arg.index >= len(parameters) or parameters[arg.index] is not arg:
                unsupported(name.coord, 'partial class template argument has foreign parameter identity')
            seen.add(arg.index)
        elif not isinstance(arg, IntegralArgument) and dependent(arg):
            unsupported(name.coord, 'nested dependent partial class patterns require recursive deduction')
    if seen != set(range(len(parameters))):
        unsupported(name.coord, 'all partial template parameters must be directly deducible')
    if not constrained and len(seen) == len(args) and (
            packs is None and not primary.variadic
            or packs is not None and packs.names_all and packs.declared == len(primary.parameters) + 1):
        unsupported(name.coord, 'partial template must constrain at least one primary argument')
    key = tuple(type_key(arg) for arg in args)
    if any(tuple(type_key(arg) for arg in old.partial_arguments) == key
           for old in primary.partial_patterns if isinstance(old, ClassTemplatePattern)):
        raise CppDiagnostic('cpp.redeclaration', 'duplicate class template partial specialization', name.coord)
    result = ClassTemplatePattern(name.value, parameters, parent, keyword.value, name.coord)
    result.partial_arguments = args
    if packs is not None:
        return result
    result.full_specialization = not parameters
    require_unused(parser, previous, lambda arguments: match(result, arguments) is not None, name.coord)
    return result


def require_unused(parser, primary, matches, coord):
    """[temp.expl.spec]/6, [temp.class.spec]/1: no class that the new specialization matches is instantiated yet."""
    if any(key[0] is primary and entry.value.layout_state != 'incomplete' and matches(key[1])
           for key, entry in list(parser.instance_registry.entries.items())):
        raise CppDiagnostic('cpp.specialization-after-instantiation',
                            "this specialization of '" + primary.name + "' follows the instantiation of a class that it "
                            "matches", coord)


def declared(parser, primary, partial, coord):
    """Add a specialization, which also defines the classes that are only named so far."""
    primary.dtype.partial_patterns.append(partial)
    for key, entry in list(parser.instance_registry.entries.items()):
        if key[0] is primary and entry.value.layout_state == 'incomplete' and any(
                match(variant, key[1]) is not None for variant in partial.variants(key[1])):
            entry.value.layout_pattern, entry.value.layout_arguments = select(primary.dtype, key[1], coord)


def match(partial, arguments):
    """The bindings with which `partial` names these arguments, or None."""
    if len(arguments) != len(partial.partial_arguments):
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
        elif isinstance(pattern, MemberPointerType):
            if not isinstance(actual, MemberPointerType) or pattern.const != actual.const:
                return None
            pending += [(pattern.owner, actual.owner), (pattern.function, actual.function)]
        elif getattr(pattern, 'cpp_template_id_pattern', False):
            symbol, named = template_id(actual)
            if pattern.symbol.template_parameter is not None:
                named = matched_arguments(pattern, symbol, named)
                if named is None or not bind(pattern, symbol, bindings):
                    return None
            elif symbol is not pattern.symbol or len(named) != len(pattern.arguments):
                return None
            for expected, given in zip(pattern.arguments, named):
                if not getattr(expected, 'cpp_omitted_default', False):
                    pending.append((expected, given))
                elif type_key(expected) != type_key(given) and (
                        dependent(given) or not same_type(expected.value(named[:expected.index]), given)):
                    return None
        elif isinstance(pattern, (TypeParameter, ValueParameter)):
            if isinstance(pattern, ValueParameter) != isinstance(actual, (IntegralArgument, ValueParameter)):
                return None
            prior = bindings[pattern.index]
            if prior is not None and not same_type(prior, actual):
                return None
            if isinstance(pattern, TemplateParameter) and not accepts(pattern, actual):
                return None
            bindings[pattern.index] = actual
        elif not same_type(pattern, actual):
            return None
    for pattern, actual in formed:
        dtype = pattern.bind(bindings)
        if dtype is None or not same_type(dtype, actual):
            return None
    return tuple(bindings)


def _accepts(partial, other):
    """Whether `partial` matches the arguments of `other`, as in partial ordering."""
    # [temp.deduct.type]/10: a parameter that is no pack cannot be deduced from an expansion, for which
    # one element stands in the canonical variant.
    arguments, elements = other.canonical.partial_arguments, other.canonical.pack_elements
    for variant in partial.variants(arguments):
        bindings = match(variant, arguments)
        if bindings is not None and not any([
                index not in variant.pack_elements and isinstance(binding, (TypeParameter, ValueParameter))
                and binding.index in elements for index, binding in enumerate(bindings)]):
            return True
    return False


def _more_specialized(candidate, other):
    """[temp.class.order] A narrower type pattern deduces only one way."""
    if any(getattr(argument, 'cpp_nondeduced_argument', False)
           for argument in (*candidate.canonical.partial_arguments, *other.canonical.partial_arguments)):
        return False
    return _accepts(other, candidate) and not _accepts(candidate, other)


def select(primary, arguments, coord):
    matches, found = [], []
    packed = takes_pack(primary.parameters, arguments)
    for declared in primary.partial_patterns:
        chosen = None
        for partial in declared.variants(arguments):
            bindings = match(partial, arguments)
            if bindings is None or not packed and takes_pack(partial.parameters, bindings):
                continue
            if any(binding is None for binding in bindings):
                unsupported(coord, 'partial class template deduction remained incomplete')
            chosen = partial, bindings  # A pack takes all arguments, also those that are defaults.
        if chosen is not None:
            matches.append(chosen)
            found.append(declared)
    full = [match for match in matches if getattr(match[0], 'full_specialization', False)]
    if len(full) == 1:
        return full[0]
    if len(matches) > 1:
        for candidate, chosen in zip(found, matches):
            if all(candidate is other or _more_specialized(candidate, other) for other in found):
                return chosen
        unsupported(coord, 'overlapping class partial specializations require partial ordering')
    return matches[0] if matches else (primary, arguments)
