"""Structural deduction for class partial specializations.

Direct and nested parameters use the same bindings. Compare matching
type patterns by deduction in both directions. A type or an expression from
which nothing can be deduced ([temp.deduct.type]/5) is formed from the other
bindings (retained_types.py).
Such an argument follows from the deduced ones in partial ordering as well.
Incomparable matches and overlapping pack patterns remain explicit diagnostics.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.template_ordering import template_id
from pcc.frontends.cpp.template_template_parameters import accepts, bind, matched_arguments, takes_pack
from pcc.frontends.cpp.templates import (
    VALUE_ARGUMENTS, ArrayBoundParameter, TemplateParameter, TypeParameter, ValueParameter, _kept, dependent, same_type,
    substitute, type_key,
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
    from pcc.frontends.cpp.inheritance import unchecked_access
    start, coord = parser.cursor.position, parser._peek().coord
    parser.partial_template_patterns = (parameters, parent)
    # [temp.expl.spec] An empty template header introduces no dependent
    # names. Its template-id may contain a concrete decltype expression,
    # including one that performs class template argument deduction.
    previous = parser.parsing_template
    if not parameters:
        parser.parsing_template = False
    try:
        for parser.partial_template_ids in (False, True):
            parser.cursor.position = start
            with unchecked_access(parser):
                args = bind_arguments(parser, primary, allow_dependent=True, allow_function_patterns=True,
                                      partial_pattern=True)
            if len(_examined(args, parameters, coord)[0]) == len(parameters):
                break
        return args
    finally:
        parser.parsing_template = previous
        parser.partial_template_patterns, parser.partial_template_ids = None, False


def _examined(args, parameters, coord):
    """The positions of the parameters that these arguments give, and whether an argument is more than a parameter."""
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
            elif _kept(arg.bound):
                pending.append(arg.bound)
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
        elif (getattr(arg, 'cpp_nondeduced_argument', False) or getattr(arg, 'cpp_omitted_default', False)
              or _kept(arg)):
            constrained = True
        elif isinstance(arg, (TypeParameter, ValueParameter)):
            if arg.index >= len(parameters) or parameters[arg.index] is not arg:
                unsupported(coord, 'partial class template argument has foreign parameter identity')
            if isinstance(arg, ValueParameter) and _deduces_type(arg):
                pending.append(arg.dtype)
            seen.add(arg.index)
        elif _names_member(arg):  # [temp.deduct.type]/5: it deduces nothing.
            constrained = True
        elif not isinstance(arg, VALUE_ARGUMENTS) and dependent(arg):
            unsupported(coord, 'nested dependent partial class patterns require recursive deduction')
    return seen, constrained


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
    seen, constrained = _examined(args, parameters, name.coord)
    if seen != set(range(len(parameters))):
        unsupported(name.coord, 'all partial template parameters must be directly deducible')
    direct = {arg.index for arg in args if isinstance(arg, (TypeParameter, ValueParameter))}
    if not constrained and len(direct) == len(args) and not _constrains_type(primary, args) and (
            packs is None and not primary.variadic
            or packs is not None and packs.names_all and packs.declared == len(primary.parameters) + 1):
        unsupported(name.coord, 'partial template must constrain at least one primary argument')
    key = tuple(type_key(arg) for arg in args)
    defining = parser._peek().value != ';'
    for old in primary.partial_patterns:
        if isinstance(old, ClassTemplatePattern) and tuple(type_key(arg) for arg in old.partial_arguments) == key:
            if defining and old.members is not None:
                raise CppDiagnostic('cpp.redeclaration', 'duplicate class template partial specialization', name.coord)
            if defining:
                old.parameters, old.partial_arguments, old.coord = parameters, args, name.coord
            return old
    result = ClassTemplatePattern(name.value, parameters, parent, keyword.value, name.coord)
    result.partial_arguments = args
    if packs is not None:
        return result
    result.full_specialization = not parameters
    require_unused(parser, previous, lambda arguments: match(result, arguments) is not None, name.coord)
    return result


def require_unused(parser, primary, matches, coord):
    """[temp.expl.spec]/6, [temp.class.spec]/1: no class that the new specialization matches is instantiated yet."""
    if any(key[0] is primary and entry.value.layout_state != 'incomplete' and not _declared_fully(entry.value)
           and matches(key[1])
           for key, entry in list(parser.instance_registry.entries.items())):
        raise CppDiagnostic('cpp.specialization-after-instantiation',
                            "this specialization of '" + primary.name + "' follows the instantiation of a class that it "
                            "matches", coord)


def _declared_fully(dtype):
    """Whether an explicit specialization defines this class, which no partial one can replace."""
    instantiation = getattr(dtype, 'instantiation', None)
    return instantiation is not None and instantiation.pattern.full_specialization


def declared(parser, primary, partial, coord):
    """Add a specialization, or the definition of a declared one, which also defines the classes only named so far."""
    if partial not in primary.dtype.partial_patterns:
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
            if _kept(pattern.bound):
                formed.append((pattern.bound, actual.bound))
            elif isinstance(pattern.bound, ArrayBoundParameter):
                bound = pattern.bound.argument(actual.bound)
                if bound is None:
                    return None
                pending.append((pattern.bound.parameter, bound))
            elif pattern.bound != actual.bound:
                return None
        elif isinstance(pattern, FunctionType):
            if (not isinstance(actual, FunctionType)
                    or len(pattern.parameters) != len(actual.parameters) or pattern.form != actual.form):
                return None
            pending.append((pattern.result, actual.result))
            pending.extend(zip(pattern.parameters, actual.parameters))
        elif isinstance(pattern, MemberPointerType):
            if not isinstance(actual, MemberPointerType):
                return None
            whole = pattern.const != actual.const and isinstance(pattern.function, TypeParameter)
            if pattern.const != actual.const and not whole:
                return None
            pending += [(pattern.owner, actual.owner), (pattern.function, actual.member if whole else actual.function)]
        elif getattr(pattern, 'cpp_template_id_pattern', False):
            symbol, named = template_id(actual)
            if pattern.symbol.template_parameter is not None:
                named = matched_arguments(pattern, symbol, named)
                if named is None or not bind(pattern, symbol, bindings):
                    return None
            elif symbol is not pattern.symbol or len(named) != len(pattern.arguments):
                return None
            for expected, given in zip(pattern.arguments, named):
                if getattr(expected, 'cpp_converted_parameter', False):
                    return None  # [temp.deduct.type]/17: the parameter of the named template has another type.
                if not getattr(expected, 'cpp_omitted_default', False):
                    pending.append((expected, given))
                elif type_key(expected) != type_key(given) and (
                        dependent(given) or not same_type(expected.value(named[:expected.index]), given)):
                    return None
        elif _kept(pattern) or _names_member(pattern) or getattr(pattern, 'cpp_nondeduced_argument', False):
            formed.append((pattern, actual))
        elif isinstance(pattern, (TypeParameter, ValueParameter)):
            if isinstance(pattern, ValueParameter) != (
                    isinstance(actual, (*VALUE_ARGUMENTS, ValueParameter)) or _kept(actual)):
                return None
            prior = bindings[pattern.index]
            if prior is not None and not same_type(prior, actual):
                return None
            if isinstance(pattern, TemplateParameter) and not accepts(pattern, actual):
                return None
            bindings[pattern.index] = actual
            if isinstance(pattern, ValueParameter) and not _kept(actual) and not _takes(pattern, actual, pending):
                return None
        elif not same_type(pattern, actual):
            return None
    if not all([_agrees(pattern, actual, bindings) for pattern, actual in formed]):
        return None
    return tuple(bindings)


def _constrains_type(primary, arguments):
    """Whether a value parameter among these arguments has another type than the `auto` of the primary template."""
    from pcc.frontends.cpp.placeholder_parameters import placeholder
    for index, argument in enumerate(arguments):
        declared = primary.parameters[index].dtype if index < len(primary.parameters) and isinstance(
            primary.parameters[index], ValueParameter) else primary.pack_type if index >= len(primary.parameters) else None
        if placeholder(declared) is not None and isinstance(argument, ValueParameter) and not (
                isinstance(argument.dtype, TypeParameter) or type_key(argument.dtype) == type_key(declared)):
            return True
    return False


def _deduces_type(parameter):
    """[temp.deduct.type]/13: whether the type of an argument gives parameters that the type of this one names."""
    from pcc.frontends.cpp.placeholder_parameters import placeholder
    return dependent(parameter.dtype) and placeholder(parameter.dtype) is None and not getattr(
        parameter.dtype, 'cpp_retained_type', False)


def _takes(parameter, argument, pending):
    """Whether the parameter can have this argument. `pending` gets what the type of the argument deduces."""
    from pcc.frontends.cpp.placeholder_parameters import argument_type, placeholder
    if placeholder(parameter.dtype) is not None:
        try:
            return same_type(argument_type(parameter.dtype, argument.dtype, parameter.coord), argument.dtype)
        except CppDiagnostic:
            return False
    if _deduces_type(parameter):
        pending.append((parameter.dtype, argument.dtype))
        return True
    # [temp.deduct.type]/17: the types agree, which only a placeholder in the primary template leaves open.
    return dependent(parameter.dtype) or same_type(parameter.dtype, argument.dtype)


def _names_member(dtype):
    """Whether this is `T::name` for a template parameter T, or `C<T>::name`, from which nothing is deduced."""
    return getattr(dtype, 'cpp_template_member_type_pattern', False)


def _agrees(pattern, actual, bindings):
    """Whether what a nondeduced argument gives for these bindings is the actual argument."""
    if _names_member(pattern):
        from pcc.frontends.cpp.template_id_members import TemplateMemberTypePattern, names_member_type
        if not isinstance(pattern.owner, TypeParameter):
            from pcc.frontends.cpp.retained_types import _named
            if any([bindings[index] is None for index in _named(pattern.owner)]):
                return False
            owner = _substituted(pattern.parser, pattern.owner, bindings)
        else:
            owner = bindings[pattern.owner.index]
        if owner is None or dependent(owner):
            return owner is not None and type_key(actual) == type_key(
                TemplateMemberTypePattern(owner, pattern.name, pattern.scope, pattern.coord))
        return names_member_type(owner, pattern.name, pattern.coord) and same_type(
            _substituted(pattern.parser, pattern, bindings), actual)
    if not _kept(pattern):
        if any([_open(bindings[index]) for index in pattern.named]):  # Only partial ordering gives such bindings.
            return getattr(actual, 'cpp_retained_type', False) and pattern.stands_for(bindings, actual)
        dtype = pattern.bind(bindings)
        return dtype is not None and same_type(dtype, actual)
    if _kept(actual):
        return pattern.stands_for(bindings, actual)
    if any([_open(bindings[index]) for index in pattern.named]):
        return False
    try:
        if actual is None or isinstance(actual, int):  # The bound of an array.
            return pattern.extent(bindings) == actual
        return isinstance(actual, VALUE_ARGUMENTS) and pattern.value(bindings, actual.dtype) == actual
    except SubstitutionFailure as error:
        if error.code == 'cpp.incomplete-class':
            pattern.parser.undefined_in_substitution += 1
        return False


def _substituted(parser, dtype, bindings):
    """The type with these arguments, which other partial specializations can leave dependent."""
    from pcc.frontends.cpp.retained_templates import bind_type
    from pcc.frontends.cpp.templates import dependent_template_id
    if any([binding is not None and not isinstance(binding, VALUE_ARGUMENTS) and dependent(binding)
            for binding in bindings]):
        return substitute(dtype, bindings, dependent_template_id)
    return bind_type(parser, dtype, bindings)


def _open(binding):
    """Whether this argument is missing, or depends on the parameters of another partial specialization."""
    return (binding is None or _kept(binding) or isinstance(binding, ValueParameter)
            or not isinstance(binding, VALUE_ARGUMENTS) and dependent(binding))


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
