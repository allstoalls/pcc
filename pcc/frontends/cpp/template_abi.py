"""Composable Itanium encoding for supported typed template signatures.

The caller owns the declaring function/member prefix and passes its shared
substitution list. This module does not turn concrete substituted signatures
into template declarations or erase their dependent parameter identity.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ArrayType, FunctionType, MemberPointerType, PlaceholderType, PointerType, ReferenceType, Substitutions, _mangle_type,
    _substitution,
    function_code, in_function, qualifier_code, unqualified,
)


def has_private_name(function, arguments):
    """Whether no other unit can refer to this specialization, so that its symbol needs no standard name."""
    from pcc.frontends.cpp.function_arguments import internal
    owner = getattr(function, 'class_owner', None)
    return (function.internal_linkage or internal(arguments)
            or owner is not None and getattr(owner, 'internal_linkage', False))


def mangle_function_arguments(parameters, arguments, substitutions, private=False, packs=(), overloadable=True):
    """Encode the declaration of a dependent non-type parameter before its value.

    `packs` has the position, the length and, for a pack of values, the type of each argument pack. The values
    do not show that type if there are none or if it is dependent. Only a template that can be overloaded
    needs the declaration.
    """
    from pcc.frontends.cpp.templates import VALUE_ARGUMENTS, ValueParameter, dependent, mangle_argument

    parts, ends = [], []

    def opening(index):
        for first, count, pack_type in packs:
            if index == first:
                parts.append('J' if pack_type is None or not overloadable or count and not dependent(pack_type) else
                             'TpTn' + mangle_template_type(pack_type, substitutions, private) + 'J')
                if count:
                    ends.append(first + count - 1)
                else:
                    parts.append('E')
    for index, argument in enumerate(arguments):
        opening(index)
        if isinstance(argument, VALUE_ARGUMENTS):
            parameter = parameters[index] if index < len(parameters) else None
            if (overloadable and isinstance(parameter, ValueParameter)
                    and (dependent(parameter.dtype) or parameter.names_alias) and not ends):
                # The declaration's type can be substituted again in later
                # arguments, the return type and the function parameters.
                known = len(substitutions)
                parts.append('Tn' + mangle_template_type(parameter.dtype, substitutions, private))
                if not dependent(parameter.dtype):
                    del substitutions[known:]  # A type that is written with an alias is not the same component.
            pack = next((dtype for first, count, dtype in packs if first <= index < first + count), None)
            parts.append(mangle_argument(argument, substitutions, overloadable or _deduced(parameter, pack)))
        else:
            parts.append(_mangle_type(argument, substitutions))
        if ends and index == ends[-1]:
            ends.pop()
            parts.append('E')
    opening(len(arguments))
    return ''.join(parts)


def _deduced(parameter, pack_type):
    """Whether the type of a value parameter has a placeholder."""
    from pcc.frontends.cpp.placeholder_parameters import placeholder
    return placeholder(getattr(parameter, 'dtype', pack_type)) is not None


def mangle_class_arguments(pattern, arguments, substitutions):
    """The arguments of a specialization of the class template `pattern`."""
    from pcc.frontends.cpp.templates import VALUE_ARGUMENTS, mangle_argument
    fixed = len(pattern.parameters)
    encoded = [mangle_argument(argument, substitutions, _deduced(
        pattern.parameters[index] if index < fixed else None, getattr(pattern, 'pack_type', None)))
               if isinstance(argument, VALUE_ARGUMENTS) else _mangle_type(argument, substitutions)
               for index, argument in enumerate(arguments)]
    if getattr(pattern, 'variadic', False):
        return ''.join(encoded[:fixed]) + 'J' + ''.join(encoded[fixed:]) + 'E'
    return ''.join(encoded)


def mangle_address_argument(argument, substitutions, exact):
    """The address of an object, function or member, or what a reference parameter names (Itanium 5.1.5.4).

    An array that decays is the subobject `&array[0]`, so that it differs from the address of the array.
    """
    symbol, dtype = argument.symbol, argument.dtype
    reference = isinstance(dtype, ReferenceType)

    def named():
        return 'L' + mangle_function_argument(symbol, substitutions) + 'E'
    if isinstance(dtype, PointerType) and isinstance(unqualified(symbol.dtype), ArrayType) and symbol.kind == 'value' and (
            not isinstance(unqualified(dtype.pointee), ArrayType)
            or unqualified(symbol.dtype).element == unqualified(dtype.pointee)):
        return 'Xadso' + _mangle_type(dtype.pointee, substitutions) + named() + 'EE'
    if exact and _converted(symbol, dtype):
        conversion = 'cv' + _mangle_type(dtype, substitutions)
        return 'X' + conversion + ('' if reference else 'ad') + named() + 'E'
    return named() if reference else 'Xad' + named() + 'E'


def _converted(symbol, dtype):
    """Whether the parameter's type is not exactly that of what it designates."""
    if isinstance(dtype, MemberPointerType):
        return (isinstance(dtype.function, FunctionType) and bool(symbol.nonthrowing) != bool(dtype.function.nothrow))
    target = dtype.referent if isinstance(dtype, ReferenceType) else dtype.pointee
    if isinstance(unqualified(target), FunctionType):
        return bool(symbol.nonthrowing) != bool(unqualified(target).nothrow)
    return target != symbol.dtype


def mangle_function_argument(symbol, substitutions):
    """The encoding of a function that is a template argument, 5.1.5.4.

    It shares the substitution table of the symbol around it.
    """
    from pcc.frontends.cpp.member_template_instances import mangle_member_instance
    from pcc.frontends.cpp.members import mangle_member
    from pcc.frontends.cpp.templates import mangle_instance
    from pcc.frontends.cpp.types import mangle_function
    owner = getattr(symbol, 'class_owner', None)
    if symbol.kind == 'member':
        from pcc.frontends.cpp.members import mangle_data_member
        return mangle_data_member(owner, symbol.name, substitutions)
    if symbol.kind == 'value':
        from pcc.frontends.cpp.object_arguments import encoding
        return encoding(symbol, substitutions)
    origin = getattr(symbol, 'template_origin', None)
    if symbol.language_linkage == 'C':
        return '_Z' + str(len(symbol.name)) + symbol.name
    if origin is not None and origin.template_parameters:
        encode = mangle_instance if owner is None else mangle_member_instance
        return in_function(substitutions, lambda: encode(origin, symbol.template_arguments, substitutions))
    if owner is not None:
        return in_function(substitutions, lambda: mangle_member(
            owner, symbol.name, symbol.parameters, symbol.method_const, symbol.variadic, substitutions,
            reference=symbol.method_ref_qualifier))
    return in_function(substitutions, lambda: mangle_function(
        symbol.name, symbol.parameters, symbol.owner.namespace_path(), symbol.variadic, symbol.internal_linkage,
        substitutions))


def mangle_template_type(dtype, substitutions, private=False):
    """The encoding of a signature type of a function template.

    `private`: an expression becomes a digest of its tokens, for a symbol that
    no other unit can refer to. Without a list of substitutions the result is the
    encoding that is written out in full, which identifies the type.
    """
    from pcc.frontends.cpp.templates import (
        ArrayBoundParameter, TypeParameter, ValueParameter, VALUE_ARGUMENTS, mangle_argument, type_key,
    )
    if isinstance(dtype, VALUE_ARGUMENTS):
        return mangle_argument(dtype, Substitutions() if substitutions is None else substitutions)
    if isinstance(dtype, ValueParameter):
        return 'X' + ('T_' if dtype.index == 0 else 'T' + str(dtype.index - 1) + '_') + 'E'
    if getattr(dtype, 'cpp_pack_expansion', False) and (
            isinstance(dtype.pattern, ValueParameter) or getattr(dtype.pattern, 'cpp_retained_argument', False)):
        return 'Xsp' + mangle_template_type(dtype.pattern, substitutions, private)[1:]
    from pcc.frontends.cpp.templates import dependent, Pattern
    if not dependent(dtype) and not isinstance(dtype, Pattern) or isinstance(dtype, PlaceholderType):
        return _mangle_type(dtype, Substitutions() if substitutions is None else substitutions)
    kept_type = getattr(dtype, 'cpp_retained_type', False)
    if private:
        if (kept_type or getattr(dtype, 'cpp_retained_argument', False)
                or getattr(dtype, 'cpp_omitted_default', False)):
            name = dtype.private_name()
            return 'u' + str(len(name)) + name
        key = ('template-pattern', type_key(dtype))
    else:
        from pcc.frontends.cpp import expression_abi
        if getattr(dtype, 'cpp_retained_argument', False):
            return expression_abi.encode_argument(dtype, substitutions)
        if kept_type and not expression_abi.is_decltype(dtype):
            return mangle_template_type(expression_abi.expanded_type(dtype), substitutions)
        key = None if substitutions is None else ('template-encoding', mangle_template_type(dtype, None))
    complete = substitutions is None
    if complete:
        substitutions = Substitutions()
    elif key in substitutions:
        return _substitution(substitutions.index(key))

    def encode(part):
        return mangle_template_type(part, None if complete else substitutions, private)

    def member_prefix(part):
        """The class `part` before `::name`. As the reference compiler does, `T::a` here is no repetition of the type `T::a`."""
        if not getattr(part, 'cpp_template_member_type_pattern', False) or part.arguments is not None:
            encoded = encode(part)
            return encoded[1:-1] if encoded.startswith('N') else encoded  # One nested-name holds the whole prefix.
        key = ('member-prefix', mangle_template_type(part, None, private))
        if key in substitutions:
            return _substitution(substitutions.index(key))
        encoded = member_prefix(part.owner) + str(len(part.name)) + part.name
        substitutions.append(key)
        return encoded
    if getattr(dtype, 'cpp_pack_expansion', False):
        encoded = 'Dp' + encode(dtype.pattern)
    elif kept_type:
        encoded = expression_abi.encode_decltype(dtype, None if complete else substitutions)
    elif isinstance(dtype, TypeParameter):
        encoded = 'T_' if dtype.index == 0 else 'T' + str(dtype.index - 1) + '_'
    elif isinstance(dtype, ReferenceType):
        encoded = ('O' if dtype.rvalue else 'R') + encode(dtype.referent)
    elif not isinstance(dtype, ArrayType) and qualifier_code(dtype):
        encoded = qualifier_code(dtype) + encode(unqualified(dtype))
    elif isinstance(dtype, FunctionType):
        encoded = function_code(dtype, encode, None if complete else substitutions)
    elif isinstance(dtype, MemberPointerType):
        encoded = 'M' + encode(dtype.owner) + encode(dtype.member)
    elif isinstance(dtype, PointerType):
        encoded = 'P' + encode(dtype.pointee)
    elif isinstance(dtype, ArrayType) and isinstance(dtype.bound, ArrayBoundParameter):
        # The dimension is an expression, which is no substitution candidate.
        index = dtype.bound.parameter.index
        encoded = 'A' + ('T_' if index == 0 else 'T' + str(index - 1) + '_') + '_' + encode(dtype.element)
    elif isinstance(dtype, ArrayType) and getattr(dtype.bound, 'cpp_retained_argument', False):
        if private:
            bound = encode(dtype.bound)
        else:
            from pcc.frontends.cpp.expression_abi import encode_bound
            bound = encode_bound(dtype.bound, None if complete else substitutions)
        encoded = 'A' + bound + '_' + encode(dtype.element)
    elif isinstance(dtype, ArrayType) and (dtype.bound is None or isinstance(dtype.bound, int)):
        encoded = 'A' + ('' if dtype.bound is None else str(dtype.bound)) + '_' + encode(dtype.element)
    elif getattr(dtype, 'cpp_template_member_type_pattern', False):
        prefix_key = ('member-template-prefix', mangle_template_type(dtype.owner, None, private), dtype.name)
        if dtype.arguments is not None and prefix_key in substitutions:
            encoded = _substitution(substitutions.index(prefix_key))
        else:
            encoded = member_prefix(dtype.owner) + str(len(dtype.name)) + dtype.name
            if dtype.arguments is not None:
                substitutions.append(prefix_key)
        if dtype.arguments is not None:
            encoded += expression_abi.encode_arguments(dtype.arguments, Substitutions() if complete else substitutions)
        encoded = 'N' + encoded + 'E'
    elif getattr(dtype, 'cpp_template_id_pattern', False):
        parts = dtype.symbol.dtype.qualified_name
        namespaces = parts[:-1]
        prefix_key = ('class-template-prefix', dtype.symbol)
        if dtype.symbol.template_parameter is not None:
            prefix = encode(dtype.symbol.template_parameter)
        elif prefix_key in substitutions:
            prefix = _substitution(substitutions.index(prefix_key))
        elif dtype.symbol.dtype.enclosing_class is not None:
            prefix = _mangle_type(dtype.symbol.dtype.enclosing_class, substitutions)
            prefix = (prefix[1:-1] if prefix.startswith('N') else prefix) + str(len(parts[-1])) + parts[-1]
            substitutions.append(prefix_key)
        else:
            prefix, start = '', 0
            for count in range(len(namespaces), 0, -1):
                ns_key = ('namespace-prefix', namespaces[:count])
                if ns_key in substitutions:
                    prefix, start = _substitution(substitutions.index(ns_key)), count
                    break
            if not prefix and namespaces and namespaces[0] == 'std':
                prefix, start = 'St', 1
            for i in range(start, len(namespaces)):
                prefix += str(len(namespaces[i])) + namespaces[i]
                substitutions.append(('namespace-prefix', namespaces[:i + 1]))
            prefix += str(len(parts[-1])) + parts[-1]
            substitutions.append(prefix_key)
        args = [encode(a) for a in _written_arguments(dtype, private)]
        if dtype.symbol.dtype.variadic:
            args.insert(len(dtype.symbol.dtype.parameters), 'J')
            args.append('E')
        args = ''.join(args)
        encoded = prefix + 'I' + args + 'E'
        if namespaces and namespaces != ('std',):
            encoded = 'N' + encoded + 'E'
    else:
        from pcc.frontends.cpp.templates import dependent, Pattern
        if dependent(dtype) or isinstance(dtype, Pattern):
            raise CppDiagnostic('cpp.unsupported.template-abi',
                                'this dependent signature has no supported ABI encoding', getattr(dtype, 'coord', None))
        return _mangle_type(dtype, substitutions)
    substitutions.append(key)
    return encoded


def _written_arguments(dtype, private):
    """The arguments of a dependent template-id with the defaults that it omits."""
    if private or not any(getattr(argument, 'cpp_omitted_default', False) for argument in dtype.arguments):
        return dtype.arguments
    from pcc.frontends.cpp.expression_abi import omitted_argument
    arguments = []
    for argument in dtype.arguments:
        arguments.append(omitted_argument(argument, tuple(arguments))
                         if getattr(argument, 'cpp_omitted_default', False) else argument)
    return arguments
