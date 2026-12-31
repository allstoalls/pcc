"""Partial ordering of the function templates that a call selects from.

N4659 [temp.func.order]/3 and [temp.deduct.partial]/3,5-10,12:
https://timsong-cpp.github.io/cppwp/n4659/temp.func.order
https://timsong-cpp.github.io/cppwp/n4659/temp.deduct.partial

This is symbolic transformed-type deduction, not actual-argument conversion
ranking. It is called only after ordinary conversion sequences tie. Source
parameters omit `this`; argument_count counts explicitly supplied source call
arguments, not default arguments or the implicit object.

It orders function templates of a namespace and member templates
whose parameters are template parameters, types without one, and pointers,
const, arrays, functions and class template-ids of them, and member types of these. A template-id may
have expressions as arguments. Other shapes return None, which must
preserve the caller's explicit unsupported boundary.
"""
from pcc.frontends.cpp.diagnostics import CppDiagnostic
from pcc.frontends.cpp.templates import (
    VALUE_ARGUMENTS, ArrayBoundParameter, TemplateParameter, TypeParameter, ValueParameter, dependent, same_type,
    type_key,
)
from pcc.frontends.cpp.types import ArrayType, ConstType, FunctionType, PointerType, ReferenceType


def _shape(dtype, parameters, packed=()):
    """`packed` has the indexes of the parameters that are elements of a pack."""
    if type(dtype) in (TypeParameter, TemplateParameter, ValueParameter):
        for index, parameter in enumerate(parameters):
            if dtype is parameter:
                return ('parameter', index, index in packed)
        return None
    if isinstance(dtype, VALUE_ARGUMENTS):
        return ('value', dtype)
    if getattr(dtype, 'cpp_retained_argument', False) or getattr(dtype, 'cpp_omitted_default', False):
        # Nothing is deduced from an expression, and it equals only itself.
        return ('expression', type_key(dtype))
    if getattr(dtype, 'cpp_template_member_type_pattern', False):
        owner = _shape(dtype.owner, parameters, packed)
        return None if owner is None else ('member', dtype.name, owner)
    if type(dtype) is ConstType:
        inner = _shape(dtype.base, parameters, packed)
        return None if inner is None else ('const', inner)
    if type(dtype) is PointerType:
        inner = _shape(dtype.pointee, parameters, packed)
        return None if inner is None else ('pointer', inner)
    if isinstance(dtype, ReferenceType):
        inner = _shape(dtype.referent, parameters, packed)
        return None if inner is None else ('reference', inner, dtype.rvalue)
    if type(dtype) is ArrayType:
        bound, element = dtype.bound, _shape(dtype.element, parameters, packed)
        bound = (_shape(bound.parameter, parameters, packed) if isinstance(bound, ArrayBoundParameter)
                 else ('expression', type_key(bound)) if getattr(bound, 'cpp_retained_argument', False) else ('bound', bound))
        if element is None or bound is None:
            return None
        # [basic.type.qualifier]/5: an array of const elements is a const array.
        shape = ('array', bound, _unqualified(element))
        return ('const', shape) if element[0] == 'const' else shape
    if type(dtype) is FunctionType and dependent(dtype):
        inner = [_shape(part, parameters, packed) for part in (dtype.result, *dtype.parameters)]
        return None if None in inner else ('template', ('type', FunctionType, dtype.form), *inner)  # Matched part by part as well.
    template, arguments = template_id(dtype)
    if template is not None:
        named = ('type', template) if template.template_parameter is None else _shape(
            template.template_parameter, parameters, packed)
        inner = [_shape(argument, parameters, packed) for argument in arguments]
        return None if named is None or None in inner else ('template', named, *inner)
    # Functions and packs have their own rules.
    return None if dependent(dtype) else ('type', dtype)


def template_id(dtype):
    """The class template and the arguments that a type names, or (None, ())."""
    if getattr(dtype, 'cpp_template_id_pattern', False):
        return dtype.symbol, dtype.arguments
    if getattr(dtype, 'template_origin', None) is not None:
        return dtype.template_origin, dtype.template_arguments
    return None, ()


def _unqualified(shape):
    return shape[1] if shape[0] == 'const' else shape


def _normalized(shape):
    """The type without a reference and const, the kind of the reference, and whether it was const."""
    kind = None if shape[0] != 'reference' else '&&' if shape[2] else '&'
    referred = shape[1] if kind else shape
    return _unqualified(referred), kind, referred[0] == 'const'


def _unique(parameter):
    # Distinct declarations become distinct arbitrary types; repeated
    # occurrences retain identity. No size/name/depth estimate is used.
    return ('unique-type', *parameter[1:])


def _transform(shape, replace=_unique):
    if shape[0] == 'parameter':
        return replace(shape)
    if shape[0] in ('type', 'value', 'expression', 'bound'):
        return shape
    if shape[0] in ('array', 'template'):
        return (shape[0], *(_transform(part, replace) for part in shape[1:]))
    if shape[0] == 'reference':
        return ('reference', _transform(shape[1], replace), shape[2])
    if shape[0] == 'member':
        return ('member', shape[1], _transform(shape[2], replace))
    return (shape[0], _transform(shape[1], replace))


def _parameters(shape, member=False):
    """The indexes of the parameters in this shape: those that its member types name, or the others."""
    if shape[0] == 'parameter':
        return set() if member else {shape[1]}
    if shape[0] == 'member':
        return _parameters(shape[2]) if member else set()
    if shape[0] in ('array', 'template'):
        return set().union(*(_parameters(part, member) for part in shape[1:]))
    return _parameters(shape[1], member) if shape[0] in ('const', 'pointer', 'reference') else set()


def _match(parameter, argument, bindings, members):
    if parameter[0] == 'member':  # [temp.deduct.type]/5.1: nothing is deduced from it.
        members.append((parameter, argument))
        return True
    if parameter[0] == 'parameter':
        index = parameter[1]
        if not parameter[2] and argument[0] == 'unique-type' and argument[2]:
            return False  # [temp.deduct.type]/9: an expansion gives no argument for another parameter.
        if index in bindings:
            return _equal(bindings[index], argument)
        bindings[index] = argument
        return True
    if parameter[0] != argument[0]:
        return False
    if parameter[0] in ('type', 'value', 'expression', 'bound'):
        return _equal(parameter, argument)
    if parameter[0] == 'array':
        return all(_match(p, a, bindings, members) for p, a in zip(parameter[1:], argument[1:]))
    if parameter[0] == 'template':
        return (len(parameter) == len(argument)
                and all(_match(p, a, bindings, members) for p, a in zip(parameter[1:], argument[1:])))
    if parameter[0] == 'reference' and parameter[2] != argument[2]:
        return False
    return _match(parameter[1], argument[1], bindings, members)


def _members_agree(members, bindings):
    """[temp.deduct.type]/1: with the deduced values each member type is the one of the argument."""
    return all(_parameters(parameter, True) <= bindings.keys()
               and _equal(_transform(parameter, lambda named: bindings[named[1]]), argument)
               for parameter, argument in members)


def _equal(first, second):
    if first[0] != second[0] or len(first) != len(second):
        return False
    if first[0] == 'type':
        return same_type(first[1], second[1])
    if first[0] in ('value', 'unique-type', 'expression', 'bound'):
        return first[1] == second[1]
    if first[0] == 'member':
        return first[1] == second[1] and _equal(first[2], second[2])
    if first[0] in ('array', 'template'):
        return all(map(_equal, first[1:], second[1:]))
    if first[0] == 'reference' and first[2] != second[2]:
        return False
    return _equal(first[1], second[1])


def _at_least(argument_shapes, parameter_shapes, argument_pack, parameter_pack):
    bindings, members = {}, []
    for index, (argument, parameter) in enumerate(zip(argument_shapes, parameter_shapes)):
        # [temp.deduct.type]/10: a function parameter pack gives no argument for another parameter.
        if index in argument_pack and index not in parameter_pack:
            return False
        if _parameters(parameter, True) and not _parameters(parameter):
            continue  # [temp.deduct.partial]/4: nothing in it takes part in deduction.
        a, a_ref, a_const = _normalized(argument)
        p, p_ref, p_const = _normalized(parameter)
        if not _match(p, _transform(a), bindings, members):
            return False
        # [temp.deduct.partial]/9 applies only if this pair deduces both ways:
        # an lvalue reference is more specialized than an rvalue reference,
        # and among references of one kind the one to a const type is.
        loses = (p_const and not a_const) if a_ref == p_ref else a_ref == '&&'
        if a_ref and p_ref and loses:
            back, back_members = {}, []
            if _match(a, _transform(p), back, back_members) and _members_agree(back_members, back):
                return False
    # [temp.deduct.partial]/12: a parameter that only a member type names has no value.
    return (_members_agree(members, bindings)
            and all(_parameters(parameter, True) <= bindings.keys() for parameter in parameter_shapes))


def compare_template_order(first, second, argument_count, reversed_parameters=(False, False)):
    """-1: first more specialized; +1: second; 0: no winner; None: unsupported.

    Pass declaration origins (survey.template_origin), not instantiated method
    parameter lists. Both functions must be members, or none, and have identical
    object qualifiers, or both are static. A member of a base that a
    using-declaration names counts as one of the derived class
    ([over.match.funcs]/4). The member templates of a class
    template specialization that has its own declarations are such members too.
    Return types do not affect
    ordering. A 0 result is proved equality/incomparability, never permission to
    pick one. An ellipsis has no parameter type, so only the arguments that parameters take are compared
    ([temp.deduct.partial]/3). `reversed_parameters` tells which one is a rewritten candidate with
    its two parameters in reversed order ([temp.func.order] in C++20).
    """
    owner, other = getattr(first, 'class_owner', None), getattr(second, 'class_owner', None)
    if ((owner is None) is not (other is None)
            or any([getattr(item, 'template_origin', None) is not None and getattr(item, 'instantiation', None) is None
                    for item in (owner, other)])
            or type(argument_count) is not int or argument_count < 0):
        return None
    if getattr(first, 'method_static', False) != getattr(second, 'method_static', False):
        return None
    for item in (first, second):
        if (getattr(item, 'method_volatile', False)
                or not item.template_parameters
                or argument_count > len(item.parameters) and not getattr(item, 'variadic', False)
                or any(reversed_parameters) and (owner is not None or item.pack_elements)):
            return None
    if (getattr(first, 'method_const', False) != getattr(second, 'method_const', False)
            or first.method_ref_qualifier != second.method_ref_qualifier):
        return None
    shapes = []
    for item, backwards in zip((first, second), reversed_parameters):
        parameters = tuple(reversed(item.parameters)) if backwards else item.parameters
        selected = tuple(_shape(t, item.template_parameters, item.pack_parameters)
                         for t in parameters[:argument_count])
        if any(t is None for t in selected):
            return None
        shapes.append(selected)
    packs = first.pack_elements, second.pack_elements
    first_at_least = _at_least(*shapes, *packs)
    second_at_least = _at_least(*reversed(shapes), *reversed(packs))
    if first_at_least == second_at_least:
        # [temp.deduct.partial]/11: the template without a trailing pack.
        trailing = [item.pack_variant is not None and item.pack_variant[0].position is not None
                    for item in (first, second)]
        return 0 if not first_at_least or trailing[0] == trailing[1] else 1 if trailing[0] else -1
    return -1 if first_at_least else 1


def most_specialized(functions):
    """[over.over]/4, [temp.deduct.decl]/2: the specialization whose template is more specialized than the others, or all."""
    if len(functions) < 2:
        return functions
    for function in functions:
        orders = [compare_template_order(function.template_origin, other.template_origin, len(function.parameters))
                  for other in functions if other is not function]
        if None in orders:
            raise CppDiagnostic("cpp.unsupported.template-ordering",
                                "partial ordering of these function templates is not implemented", function.coord)
        if all([order == -1 for order in orders]):
            return [function]
    return functions
