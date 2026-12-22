"""Composable Itanium encoding for supported typed template signatures.

The caller owns the declaring function/member prefix and passes its shared
substitution list. This module does not turn concrete substituted signatures
into template declarations or erase their dependent parameter identity.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.types import (
    ArrayType, FunctionType, PointerType, ReferenceType, _mangle_type, _substitution,
    qualifier_code, unqualified,
)


def require_encoded_signature(function, arguments):
    """The expression in a retained type has no encoding yet, so no other unit may need the name."""
    from pcc.frontends.cpp.function_arguments import internal
    from pcc.frontends.cpp.retained_types import holds_tokens
    from pcc.frontends.cpp.templates import TypeParameter
    if function.internal_linkage or internal(arguments):
        return
    for dtype in (function.dtype, *function.parameters, *(
            parameter.dtype for parameter in function.template_parameters if not isinstance(parameter, TypeParameter))):
        kept = holds_tokens(dtype)
        if kept is not None:
            raise CppDiagnostic('cpp.unsupported.template-abi',
                                'the symbol name of an external function template with a dependent expression in its '
                                'signature is not implemented', kept.coord)


def mangle_function_arguments(parameters, arguments, substitutions):
    """Encode the declaration of a dependent non-type parameter before its value."""
    from pcc.frontends.cpp.templates import VALUE_ARGUMENTS, ValueParameter, dependent, mangle_argument

    parts = []
    for index, argument in enumerate(arguments):
        if isinstance(argument, VALUE_ARGUMENTS):
            parameter = parameters[index]
            if isinstance(parameter, ValueParameter) and dependent(parameter.dtype):
                # The declaration's type can be substituted again in later
                # arguments, the return type and the function parameters.
                parts.append('Tn' + mangle_template_type(parameter.dtype, substitutions))
            parts.append(mangle_argument(argument, substitutions))
        else:
            parts.append(_mangle_type(argument, substitutions))
    return ''.join(parts)


def mangle_function_argument(symbol, substitutions):
    """The encoding of a function that is a template argument, 5.1.5.4.

    It shares the substitution table of the symbol around it.
    """
    from pcc.frontends.cpp.member_template_instances import mangle_member_instance
    from pcc.frontends.cpp.members import mangle_member
    from pcc.frontends.cpp.templates import mangle_instance
    from pcc.frontends.cpp.types import mangle_function
    owner = getattr(symbol, 'class_owner', None)
    origin = getattr(symbol, 'template_origin', None)
    if symbol.language_linkage == 'C':
        return '_Z' + str(len(symbol.name)) + symbol.name
    if origin is not None and origin.template_parameters:
        encode = mangle_instance if owner is None else mangle_member_instance
        return encode(origin, symbol.template_arguments, substitutions)
    if owner is not None:
        return mangle_member(owner, symbol.name, symbol.parameters, False, symbol.variadic, substitutions)
    return mangle_function(symbol.name, symbol.parameters, symbol.owner.namespace_path(), symbol.variadic,
                           symbol.internal_linkage, substitutions)


def mangle_template_type(dtype, substitutions):
    from pcc.frontends.cpp.templates import TypeParameter, ValueParameter, VALUE_ARGUMENTS, mangle_argument, type_key
    if isinstance(dtype, VALUE_ARGUMENTS):
        return mangle_argument(dtype, substitutions)
    if isinstance(dtype, ValueParameter):
        return 'X' + ('T_' if dtype.index == 0 else 'T' + str(dtype.index - 1) + '_') + 'E'
    from pcc.frontends.cpp.templates import dependent, Pattern
    if not dependent(dtype) and not isinstance(dtype, Pattern):
        return _mangle_type(dtype, substitutions)
    if (getattr(dtype, 'cpp_retained_type', False) or getattr(dtype, 'cpp_retained_argument', False)
            or getattr(dtype, 'cpp_omitted_default', False)):
        name = dtype.private_name()  # mangle_instance has checked the linkage.
        return 'u' + str(len(name)) + name
    key = ('template-pattern', type_key(dtype))
    if key in substitutions:
        return _substitution(substitutions.index(key))
    if isinstance(dtype, TypeParameter):
        encoded = 'T_' if dtype.index == 0 else 'T' + str(dtype.index - 1) + '_'
    elif isinstance(dtype, ReferenceType):
        encoded = ('O' if dtype.rvalue else 'R') + mangle_template_type(dtype.referent, substitutions)
    elif not isinstance(dtype, ArrayType) and qualifier_code(dtype):
        encoded = qualifier_code(dtype) + mangle_template_type(unqualified(dtype), substitutions)
    elif isinstance(dtype, FunctionType):
        encoded = ('F' + ('Y' if dtype.language_linkage == 'C' else '') + mangle_template_type(dtype.result, substitutions)
                   + (''.join(mangle_template_type(p, substitutions) for p in dtype.parameters) or 'v') + 'E')
    elif isinstance(dtype, PointerType):
        encoded = 'P' + mangle_template_type(dtype.pointee, substitutions)
    elif getattr(dtype, 'cpp_template_member_type_pattern', False):
        owner = mangle_template_type(dtype.owner, substitutions)
        if owner.startswith('N'):  # one nested-name holds the whole prefix
            owner = owner[1:-1]
        encoded = 'N' + owner + str(len(dtype.name)) + dtype.name + 'E'
    elif getattr(dtype, 'cpp_template_id_pattern', False):
        parts = dtype.symbol.dtype.qualified_name
        namespaces = parts[:-1]
        prefix_key = ('class-template-prefix', dtype.symbol)
        if prefix_key in substitutions:
            prefix = _substitution(substitutions.index(prefix_key))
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
        args = ''.join(mangle_template_type(a, substitutions) for a in dtype.arguments)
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
