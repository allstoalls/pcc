"""Typed function-template patterns, independent of token/source replay.

Patterns retain definition-point bindings and dependent type identity. They are
not C AST nodes: only a successfully substituted and checked instance may enter
the existing C lowering path.
"""

from dataclasses import dataclass, field

from pcc.frontends.cpp.constants import KNOWN, NOT_CONSTANT, converted_fact
from pcc.frontends.cpp.diagnostics import CppDiagnostic, SubstitutionFailure
from pcc.frontends.cpp.types import (
    ArrayType, ConstType, FunctionType, MemberPointerType, PointerType, ReferenceType, VolatileType, _mangle_type, _substitution,
    const_qualified, encode_namespaces, encoded_operator, is_enum_type, scalar_mangling_code, unqualified,
    volatile_qualified, without_qualifier,
)


class TypeParameter:
    def __init__(self, index, name, coord):
        self.index = index
        self.name = name
        self.coord = coord
        self.default_type = None
        self.default_value = None
        # A default that is bound per template-id (template_defaults.py).
        self.retained_default = None


class TemplateParameter(TypeParameter):
    """`template <...> class name`. `symbol` is a class template with that list of parameters.

    It is also the argument that names this parameter in the template around it (template_template_parameters.py).
    """

    def __init__(self, index, name, coord, symbol, parser):
        super().__init__(index, name, coord)
        self.symbol, self.parser = symbol, parser


@dataclass(frozen=True)
class TemplateName:
    """The class template or alias template that is the argument of a template template parameter."""

    symbol: object
    cpp_template_name = True

    @property
    def internal_linkage(self):
        return self.symbol.owner.internal_linkage

    @property
    def declaration_scope(self):
        return self.symbol.owner


class ValueParameter:
    """A declaration identity; index is in the complete mixed parameter list."""

    def __init__(self, index, name, dtype, coord):
        self.index = index
        self.name = name
        self.dtype = unqualified(dtype)
        self.coord = coord
        self.default_type = None
        # The converted IntegralArgument of a nondependent default.
        self.default_value = None
        self.retained_default = None


@dataclass(frozen=True)
class IntegralArgument:
    """Converted target value identity, never an untyped Python-int cache key.

    The expression and its original tokens belong to TemplateArgument, not to
    equality: f<1+1> and f<2> denote the same specialization after conversion.
    """

    dtype: object
    value: int
    width: int
    unsigned: bool


@dataclass(frozen=True)
class FunctionArgument:
    """The address of the function `name`, or a null pointer without a name.

    `dtype` is the pointer type of the parameter. The C name identifies the
    function; `symbol` is its declaration.
    """

    dtype: object
    name: object
    symbol: object = field(default=None, compare=False)


# The template arguments that are values, not types.
VALUE_ARGUMENTS = (IntegralArgument, FunctionArgument)


class TemplateArgument:
    """Parsed type-id, typed expression or name of a template, preserving original source tokens."""

    template = None  # The template that the injected-class-name of a type argument also names.

    def __init__(self, kind, value, coord, tokens=()):
        self.kind = kind
        self.value = value
        self.coord = coord
        self.tokens = tuple(tokens)


class ArrayBoundPattern:
    """A typed definition-point expression, not a guessed concrete extent.

    Only the class-template owner currently substitutes these bounds. Array
    deduction and function-template array signatures remain separate gaps.
    """

    def __init__(self, expression):
        self.expression = expression
        self.coord = expression.node.coord


@dataclass(frozen=True)
class ArrayBoundParameter:
    """The `N` of `T[N]` in a partial specialization or a function parameter, with the range of its type."""

    parameter: object
    width: int
    unsigned: bool

    def argument(self, bound):
        """[temp.deduct.type]/17-18: the value that N has for this bound, or None."""
        limit = 1 if self.parameter.dtype == "bool" else (1 << (self.width - (not self.unsigned))) - 1
        if bound is None or bound > limit:
            return None
        return IntegralArgument(self.parameter.dtype, bound, self.width, self.unsigned)


def value_dependent(expression):
    if dependent(expression.dtype):
        return True
    pattern = expression.node
    if not isinstance(pattern, Pattern):
        return False
    if pattern.kind == "variable-template-value":
        return any(dependent(argument) for argument in pattern.value[1])
    if pattern.kind == "type-query":
        return any(map(dependent, pattern.value[1]))
    return (pattern.kind in ("template-value", "dependent-qualified-value")
            or pattern.kind == 'sizeof' and dependent(pattern.value)
            or any(value_dependent(child) for child in pattern.children))


def argument_dependent(argument):
    return (dependent(argument.value) if argument.kind in ("type", "template")
            else value_dependent(argument.value))


def convert_integral_argument(expression, destination, types, coord):
    """N4659 [temp.arg.nontype]/2, [expr.const]/4 converted constant expression.

    Only non-narrowing integral conversions are admitted. Ordinary assignment
    conversion (including modulo to unsigned or truth conversion to bool) is
    not enough. The existing typed ConstantFact proves evaluation eligibility.
    """
    destination = unqualified(destination)
    if is_enum_type(destination):
        return _enumeration_argument(expression, destination, types, coord)
    if not types.integral(destination):
        raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                            "only integral non-type template parameter types are implemented", coord)
    source = unqualified(expression.dtype)
    if not types.integral_operand(source):
        raise CppDiagnostic("cpp.invalid-template-argument",
                            "an integral template argument requires an integral converted constant expression", coord)
    fact = expression.constant_fact
    if fact is None or fact.status != KNOWN:
        code = ("cpp.nonconstant-template-argument" if fact is not None and fact.status == NOT_CONSTANT
                else "cpp.unsupported.template-constant-expression")
        reason = fact.reason if fact is not None else "constant-expression proof is unavailable"
        raise CppDiagnostic(code, reason, coord)
    # Validate the source fact on the active target before testing narrowing.
    checked = converted_fact(fact, source, types, coord)
    if checked.status != KNOWN:
        raise CppDiagnostic("cpp.unsupported.template-constant-expression", checked.reason, coord)
    width, unsigned = types.width(destination), types.unsigned(destination)
    minimum = 0 if unsigned else -(1 << (width - 1))
    maximum = (1 if destination == "bool" else
               (1 << width) - 1 if unsigned else (1 << (width - 1)) - 1)
    if not minimum <= checked.value <= maximum:
        raise CppDiagnostic("cpp.narrowing-template-argument",
                            "template argument is not representable in the parameter type", coord)
    converted = converted_fact(fact, destination, types, coord)
    if converted.status != KNOWN:
        raise CppDiagnostic("cpp.unsupported.template-constant-expression", converted.reason, coord)
    return IntegralArgument(destination, converted.value, width, unsigned)


def _enumeration_argument(expression, destination, types, coord):
    """No implicit conversion gives an enumeration type ([conv])."""
    if unqualified(expression.dtype) is not destination:
        raise CppDiagnostic("cpp.invalid-template-argument",
                            "this template argument requires a constant of its enumeration type", coord)
    fact = expression.constant_fact
    if fact is None or fact.status != KNOWN:
        code = ("cpp.nonconstant-template-argument" if fact is not None and fact.status == NOT_CONSTANT
                else "cpp.unsupported.template-constant-expression")
        raise CppDiagnostic(code, "an enumeration template argument requires a known constant", coord)
    underlying = destination.underlying
    return IntegralArgument(destination, fact.value, types.width(underlying), types.unsigned(underlying))


class Pattern:
    def __init__(self, kind, coord, value=None, children=None):
        self.kind = kind
        self.coord = coord
        self.value = value
        self.children = children if children is not None else []


def dependent(dtype):
    if (dtype is None or isinstance(dtype, TypeParameter) or getattr(dtype, 'cpp_class_pattern', False)
            or getattr(dtype, 'cpp_dependent_type', False)):
        return True
    if isinstance(dtype, (ConstType, VolatileType)):
        return dependent(dtype.base)
    if isinstance(dtype, PointerType):
        return dependent(dtype.pointee)
    if isinstance(dtype, ArrayType):
        return dependent(dtype.element) or isinstance(dtype.bound, (ArrayBoundPattern, ArrayBoundParameter))
    if isinstance(dtype, FunctionType):
        return dependent(dtype.result) or any(map(dependent, dtype.parameters))
    if isinstance(dtype, MemberPointerType):
        return dependent(dtype.owner) or dependent(dtype.function)
    return isinstance(dtype, ReferenceType) and dependent(dtype.referent)


def type_key(dtype):
    if isinstance(dtype, ReferenceType):
        return ("rvalue-reference" if dtype.rvalue else "lvalue-reference", type_key(dtype.referent))
    if isinstance(dtype, ConstType):
        return ("const", type_key(dtype.base))
    if isinstance(dtype, VolatileType):
        return ("volatile", type_key(dtype.base))
    if isinstance(dtype, PointerType):
        return ("restrict-pointer" if dtype.restricted else "pointer", type_key(dtype.pointee))
    if isinstance(dtype, ArrayType):
        bound = dtype.bound
        return ("array", type_key(dtype.element),
                type_key(bound.parameter) if isinstance(bound, ArrayBoundParameter) else bound)
    if isinstance(dtype, FunctionType):
        return ("function", type_key(dtype.result), tuple(map(type_key, dtype.parameters)))
    if isinstance(dtype, MemberPointerType):
        return ("member-pointer", type_key(dtype.owner), type_key(dtype.function), dtype.const)
    if getattr(dtype, 'cpp_template_id_pattern', False):
        parameter = getattr(dtype.symbol, 'template_parameter', None)
        return ('template-id', dtype.symbol if parameter is None else type_key(parameter),
                tuple(type_key(a) for a in dtype.arguments))
    if getattr(dtype, 'cpp_template_member_type_pattern', False):
        return ('member-type', type_key(dtype.owner), dtype.name)
    if getattr(dtype, 'cpp_pack_expansion', False):
        return ('pack-expansion', type_key(dtype.pattern))
    if getattr(dtype, 'cpp_retained_type', False) or getattr(dtype, 'cpp_retained_argument', False):
        return ('retained-type', dtype.key)
    if getattr(dtype, 'cpp_omitted_default', False):
        return ('omitted-default', dtype.index)
    if isinstance(dtype, ValueParameter):
        return ('value-parameter', dtype.index, type_key(dtype.dtype))
    if isinstance(dtype, VALUE_ARGUMENTS):
        return ('value-argument', dtype)
    return ("parameter", dtype.index) if isinstance(dtype, TypeParameter) else ("scalar", dtype)


def parameter_kind(parameter):
    """What must agree in the template-heads of two declarations of one template."""
    if isinstance(parameter, TemplateParameter):
        declared = parameter.symbol.dtype
        return ("template", tuple(map(parameter_kind, declared.parameters)), declared.variadic,
                type_key(declared.pack_type))
    return ("type",) if isinstance(parameter, TypeParameter) else ("value", type_key(parameter.dtype))


def same_type(lhs, rhs):
    return type_key(lhs) == type_key(rhs)


def substitute(dtype, arguments, instantiate_class=None):
    from pcc.frontends.cpp.types import qualify_const, qualify_volatile
    if isinstance(dtype, ReferenceType):
        from pcc.frontends.cpp.references import substitute_reference
        return substitute_reference(dtype, substitute(dtype.referent, arguments, instantiate_class), None)
    if isinstance(dtype, ConstType):
        return qualify_const(substitute(dtype.base, arguments, instantiate_class))
    if isinstance(dtype, VolatileType):
        return qualify_volatile(substitute(dtype.base, arguments, instantiate_class))
    if isinstance(dtype, PointerType):
        pointee = substitute(dtype.pointee, arguments, instantiate_class)
        if isinstance(unqualified(pointee), ReferenceType):
            raise CppDiagnostic('cpp.invalid-reference-type', 'substitution cannot form a pointer to a reference', None)
        return PointerType(pointee, restricted=dtype.restricted)
    if isinstance(dtype, ArrayType):
        if isinstance(dtype.bound, ArrayBoundPattern):
            raise CppDiagnostic('cpp.unsupported.array-templates',
                                'dependent array bounds require class-template substitution', dtype.bound.coord)
        element, bound = substitute(dtype.element, arguments, instantiate_class), dtype.bound
        if isinstance(bound, ArrayBoundParameter):
            bound = arguments[bound.parameter.index].value
            if bound <= 0:  # [temp.deduct]/8
                raise SubstitutionFailure('cpp.invalid-array-bound', 'array bound must be positive', None)
        return ArrayType(element, bound)
    if isinstance(dtype, FunctionType) and dependent(dtype):
        return _substitute_function(dtype, arguments, instantiate_class)
    if isinstance(dtype, MemberPointerType) and dependent(dtype):
        owner = substitute(dtype.owner, arguments, instantiate_class)
        if not dependent(owner) and not getattr(unqualified(owner), 'cpp_class_type', False):
            raise SubstitutionFailure('cpp.not-a-class', 'a member pointer requires a class', None)  # [temp.deduct]/8
        return MemberPointerType(owner if dependent(owner) else unqualified(owner),
                                 substitute(dtype.function, arguments, instantiate_class), dtype.const)
    if getattr(dtype, 'cpp_template_id_pattern', False):
        if instantiate_class is None:
            raise CppDiagnostic('cpp.unsupported.class-templates',
                                'dependent template-id substitution requires an instantiation context', dtype.coord)
        for arg in dtype.arguments:
            if not (isinstance(arg, (str, TypeParameter, ValueParameter, *VALUE_ARGUMENTS, TemplateName,
                                     ConstType, VolatileType, PointerType, ReferenceType, ArrayType, FunctionType))
                    or getattr(arg, 'cpp_class_type', False)
                    or getattr(arg, 'cpp_template_id_pattern', False) or is_enum_type(arg)
                    or getattr(arg, 'cpp_template_member_type_pattern', False)
                    or getattr(arg, 'cpp_retained_type', False) or getattr(arg, 'cpp_retained_argument', False)
                    or getattr(arg, 'cpp_omitted_default', False)):
                raise CppDiagnostic('cpp.unsupported.non-type-template-deduction',
                                    'class template value expression substitution is not implemented', dtype.coord)
        converted = []
        for arg in dtype.arguments:
            if getattr(arg, 'cpp_omitted_default', False):
                complete = not any(map(dependent, converted))
                converted.append(arg.value(tuple(converted)) if complete else arg)
            elif getattr(arg, 'cpp_retained_argument', False):
                converted.append(arg.value(arguments, substitute(arg.destination, converted, instantiate_class)))
            else:
                converted.append(substitute(arg, arguments, instantiate_class))
        converted = tuple(converted)
        if any(arg is None or dependent(arg) for arg in converted):
            raise CppDiagnostic('cpp.unsupported.class-templates',
                                'class template arguments remain dependent after substitution', dtype.coord)
        if getattr(dtype.symbol, 'template_parameter', None) is not None:
            from pcc.frontends.cpp.template_template_parameters import selected, template_id
            return template_id(dtype.symbol.template_parameter.parser, selected(dtype.symbol, arguments), converted,
                               dtype.coord)
        return instantiate_class(dtype.symbol, converted, dtype.coord)
    if getattr(dtype, 'cpp_template_member_type_pattern', False):
        from pcc.frontends.cpp.template_id_members import select_member_type
        return select_member_type(substitute(dtype.owner, arguments, instantiate_class), dtype.name,
                                  dtype.scope, dtype.coord)
    if getattr(dtype, 'cpp_retained_type', False):
        return dtype.bind(arguments)
    if isinstance(dtype, (TypeParameter, ValueParameter)):
        return arguments[dtype.index]
    if isinstance(dtype, Pattern):
        raise CppDiagnostic('cpp.unsupported.non-type-template-deduction',
                            'dependent value expressions require expression substitution', dtype.coord)
    return dtype


def _substitute_function(dtype, arguments, instantiate_class):
    """[temp.deduct]/8: the function type must be valid after substitution."""
    result = substitute(dtype.result, arguments, instantiate_class)
    parameters = [substitute(parameter, arguments, instantiate_class) for parameter in dtype.parameters]
    if isinstance(result, (ArrayType, FunctionType)) or any(
            isinstance(parameter, (ArrayType, FunctionType)) or unqualified(parameter) == "void"
            for parameter in parameters):
        raise CppDiagnostic("cpp.unsupported.non-type-template-parameters",
                            "this substituted function type is not implemented", None)
    return FunctionType(result, parameters, dtype.language_linkage)


def signature_key(function):
    parameters = tuple(map(parameter_kind, function.template_parameters))
    return (parameters, function.pack_position, type_key(function.dtype),
            tuple(type_key(p) for p in function.parameters))


def _fully_explicit_pattern(dtype, explicit_count):
    """Whether an entire parameter becomes nondependent after the prefix.

    This check belongs at the function-parameter boundary, not recursively at
    individual template-id arguments: fixed arguments inside a dependent
    template-id must still match during structural deduction.
    """
    if isinstance(dtype, (TypeParameter, ValueParameter)):
        return dtype.index < explicit_count
    if isinstance(dtype, ReferenceType):
        return _fully_explicit_pattern(dtype.referent, explicit_count)
    if isinstance(dtype, (ConstType, VolatileType)):
        return _fully_explicit_pattern(dtype.base, explicit_count)
    if isinstance(dtype, PointerType):
        return _fully_explicit_pattern(dtype.pointee, explicit_count)
    if isinstance(dtype, ArrayType) and dependent(dtype):
        return ((not isinstance(dtype.bound, ArrayBoundParameter) or dtype.bound.parameter.index < explicit_count)
                and _fully_explicit_pattern(dtype.element, explicit_count))
    if getattr(dtype, 'cpp_template_id_pattern', False):
        parameter = getattr(dtype.symbol, 'template_parameter', None)
        return ((parameter is None or parameter.index < explicit_count)
                and all(_fully_explicit_pattern(arg, explicit_count) for arg in dtype.arguments))
    if isinstance(dtype, (*VALUE_ARGUMENTS, TemplateName)):
        return True
    if getattr(dtype, 'cpp_retained_type', False) or getattr(dtype, 'cpp_retained_argument', False):
        return all(index < explicit_count for index in dtype.named)
    if getattr(dtype, 'cpp_omitted_default', False):
        return True  # It depends only on the arguments before it.
    # Unknown dependent value expressions must not masquerade as fixed types.
    if (isinstance(dtype, (str, PointerType, ArrayType))
            or getattr(dtype, 'cpp_class_type', False) or is_enum_type(dtype)):
        return not dependent(dtype)
    return False


def _innermost(dtype):
    while True:
        if isinstance(dtype, ReferenceType):
            dtype = dtype.referent
        elif isinstance(dtype, (ConstType, VolatileType)):
            dtype = dtype.base
        elif isinstance(dtype, PointerType):
            dtype = dtype.pointee
        elif isinstance(dtype, ArrayType):
            dtype = dtype.element
        else:
            return dtype


def parameter_members(dtype):
    """The `T::name` types in a pattern."""
    dtype = _innermost(dtype)
    if getattr(dtype, 'cpp_template_member_type_pattern', False):
        return [dtype] if isinstance(dtype.owner, TypeParameter) else parameter_members(dtype.owner)
    return [found for argument in getattr(dtype, 'arguments', ()) if getattr(dtype, 'cpp_template_id_pattern', False)
            for found in parameter_members(argument)]


def names_member_types(function, bindings):
    """[temp.deduct]/8: `T::name` in the signature must name a type.

    A template argument without that member type makes the candidate not
    viable. Every other substitution failure stays an error.
    """
    from pcc.frontends.cpp.template_id_members import names_member_type
    return all(names_member_type(bindings[member.owner.index], member.name, member.coord)
               for dtype in (function.dtype,) + tuple(function.parameters) for member in parameter_members(dtype))


def _deduce_array(formal, actual, bindings, explicit_count, exact):
    """`T (&)[N]`, `T (&)[4]` and, in a class argument, `T[]`.

    [temp.deduct.call]/4: the elements may lack a qualifier that P names.
    """
    if not isinstance(actual, ArrayType):
        return False
    if isinstance(formal.bound, ArrayBoundParameter):
        # [temp.deduct.type]/17: N may have any integral type.
        value, index = formal.bound.argument(actual.bound), formal.bound.parameter.index
        if value is None:
            return False
        if bindings[index] is None:
            bindings[index] = value
        elif bindings[index].value != value.value:
            return False
    elif formal.bound != actual.bound:
        return False
    element, inner = formal.element, actual.element
    while not exact and isinstance(element, (ConstType, VolatileType)):
        plain = without_qualifier(inner, type(element))
        element, inner = element.base, inner if plain is None else plain
    if not dependent(element):
        return same_type(element, inner)
    return _deduce_type_pattern(element, inner, bindings, explicit_count, True)


def _named_by_tokens(dtype):
    """The positions of the template parameters in the types that keep their tokens."""
    dtype = _innermost(dtype)
    if getattr(dtype, 'cpp_retained_type', False):
        return dtype.named
    if getattr(dtype, 'cpp_template_id_pattern', False):
        return frozenset().union(*map(_named_by_tokens, dtype.arguments))
    return frozenset()


def _deduces_nothing(dtype):
    """[temp.deduct.call]/4: a parameter with only non-deduced contexts takes any argument that converts to it."""
    dtype = _innermost(dtype)
    if getattr(dtype, 'cpp_retained_type', False):
        return True
    return (getattr(dtype, 'cpp_template_id_pattern', False) and getattr(dtype.symbol, 'template_parameter', None) is None
            and bool(_named_by_tokens(dtype))
            and all(getattr(argument, 'cpp_retained_argument', False) or not dependent(argument)
                    or _deduces_nothing(argument) for argument in dtype.arguments))


def _deduce_type_pattern(formal, actual, bindings, explicit_count, exact=False):
    """Match one supported type pattern, not arbitrary value expressions.

    Integral bindings come only from concrete class-specialization arguments.
    A direct ValueParameter inside a TemplateIdPattern or as an array bound is
    deducible; arithmetic expressions and dependent qualifiers are deliberately
    not added here, and deduce_parameter tries base classes. The caller still owns conversions and the
    source expression's reference binding/value category. A class argument is
    matched exactly: no conversion can change its const ([temp.deduct.type]/8).
    """
    if isinstance(formal, TypeParameter):
        if formal.index < explicit_count:
            return same_type(bindings[formal.index], actual)
        previous = bindings[formal.index]
        if previous is not None and not same_type(previous, actual):
            return False
        if isinstance(formal, TemplateParameter):
            from pcc.frontends.cpp.template_template_parameters import accepts
            if not accepts(formal, actual):
                return False
        bindings[formal.index] = actual
        return True
    if exact and isinstance(formal, (ConstType, VolatileType)) and dependent(formal):
        inner = without_qualifier(actual, type(formal))
        return inner is not None and _deduce_type_pattern(formal.base, inner, bindings, explicit_count, True)
    if exact and isinstance(formal, (ReferenceType, PointerType)) and dependent(formal):
        if type(formal) is not type(actual):
            return False
        inner = 'referent' if isinstance(formal, ReferenceType) else 'pointee'
        return _deduce_type_pattern(getattr(formal, inner), getattr(actual, inner), bindings, explicit_count, True)
    if isinstance(formal, ArrayType) and dependent(formal):
        return _deduce_array(formal, actual, bindings, explicit_count, exact)
    if isinstance(formal, ReferenceType):
        actual = actual.referent if isinstance(actual, ReferenceType) else actual
        return _deduce_type_pattern(formal.referent, actual, bindings, explicit_count)
    if isinstance(formal, (ConstType, VolatileType)):
        # [temp.deduct.call]/4: only the qualifiers that P names may be missing.
        inner = without_qualifier(actual, type(formal))
        inner = actual if inner is None else inner
        if not const_qualified(inner) and not volatile_qualified(inner):
            inner = unqualified(inner)
        return _deduce_type_pattern(formal.base, inner, bindings, explicit_count)
    if isinstance(formal, PointerType):
        actual = unqualified(actual)
        if not isinstance(actual, PointerType):
            return False
        return _deduce_type_pattern(formal.pointee, actual.pointee, bindings, explicit_count)
    if getattr(formal, 'cpp_template_id_pattern', False):
        actual = actual if exact else unqualified(actual)
        origin = getattr(actual, 'template_origin', None)
        actual_arguments = getattr(actual, 'template_arguments', ())
        if getattr(formal.symbol, 'template_parameter', None) is not None:
            from pcc.frontends.cpp.template_template_parameters import bind, matched_arguments
            actual_arguments = matched_arguments(formal, origin, actual_arguments)
            if actual_arguments is None or not bind(formal, origin, bindings, explicit_count):
                return False
        elif origin is not formal.symbol:
            return False
        if len(formal.arguments) != len(actual_arguments):
            return False
        for position, (parameter, argument) in enumerate(zip(formal.arguments, actual_arguments)):
            if (getattr(parameter, 'cpp_retained_argument', False) or getattr(parameter, 'cpp_retained_type', False)
                    or getattr(_innermost(parameter), 'cpp_template_member_type_pattern', False)):
                continue  # [temp.deduct.type]/5.1,5.2,5.4: the call checks the substituted type.
            if getattr(parameter, 'cpp_omitted_default', False):
                if not same_type(parameter.value(tuple(actual_arguments[:position])), argument):
                    return False
                continue
            if isinstance(parameter, ValueParameter):
                if parameter.index < explicit_count:
                    if bindings[parameter.index] != argument:
                        return False
                    continue
                if not isinstance(argument, VALUE_ARGUMENTS):
                    return False
                destination = substitute(parameter.dtype, bindings)
                if dependent(destination):
                    raise CppDiagnostic('cpp.unsupported.non-type-template-deduction',
                                        'deduced integral parameter type must be independently known', parameter.coord)
                # Unlike explicitly supplied converted constant expressions,
                # deduction from a template-id requires the same value type.
                if not same_type(destination, argument.dtype):
                    return False
                previous = bindings[parameter.index]
                if previous is not None and previous != argument:
                    return False
                bindings[parameter.index] = argument
            elif isinstance(parameter, (*VALUE_ARGUMENTS, TemplateName)):
                if parameter != argument:
                    return False
            elif dependent(parameter):
                if not _deduce_type_pattern(parameter, argument, bindings, explicit_count, True):
                    return False
            elif (isinstance(parameter, (str, ConstType, VolatileType, PointerType, ReferenceType))
                    or getattr(parameter, 'cpp_class_type', False)):
                if not same_type(parameter, argument):
                    return False
            else:
                raise CppDiagnostic('cpp.unsupported.non-type-template-deduction',
                                    'only direct class template arguments can be deduced', formal.coord)
        return True
    if isinstance(formal, FunctionType):
        return (isinstance(actual, FunctionType) and len(formal.parameters) == len(actual.parameters)
                and all(_deduce_type_pattern(parameter, argument, bindings, explicit_count, True)
                        if dependent(parameter) else same_type(parameter, argument)
                        for parameter, argument in zip((formal.result, *formal.parameters),
                                                       (actual.result, *actual.parameters))))
    if dependent(formal):
        raise CppDiagnostic('cpp.unsupported.non-type-template-deduction',
                            'this dependent parameter shape is not implemented', getattr(formal, 'coord', None))
    return same_type(formal, actual)


def class_pattern(formal):
    """The template-id `P` of a parameter `P`, `P &` or `P *`, whether it is behind a pointer, or (None, False)."""
    formal = unqualified(formal.referent if isinstance(formal, ReferenceType) else formal)
    pointer = isinstance(formal, PointerType)
    pattern = unqualified(formal.pointee) if pointer else formal
    return (pattern if getattr(pattern, 'cpp_template_id_pattern', False) else None), pointer


def deduce_parameter(formal, actual, bindings, explicit_count):
    """[temp.deduct.call]/4.3: the class template-id `P` also takes a class derived from one.

    The nearest base class that matches is the one ([temp.deduct.call]/4.3 with CWG 2303).
    """
    from pcc.frontends.cpp.inheritance import converted_chain
    pattern, pointer = class_pattern(formal)
    saved = list(bindings)
    if _deduce_type_pattern(formal, actual, bindings, explicit_count):
        return True
    actual = unqualified(actual)
    if pattern is None or pointer and not isinstance(actual, PointerType):
        return False
    actual = unqualified(actual.pointee) if pointer else actual
    for base in converted_chain(actual) if getattr(actual, 'cpp_class_type', False) else ():
        bindings[:] = saved
        if _deduce_type_pattern(pattern, base, bindings, explicit_count):
            return True
    return False


def bind_explicit(parameters, explicit, types, bind=None):
    """The converted explicit arguments, and None for the parameters after them."""
    bindings = [None] * len(parameters)
    for parameter, argument in zip(parameters, explicit):
        if isinstance(parameter, TemplateParameter):
            from pcc.frontends.cpp.template_template_parameters import bind_argument
            bindings[parameter.index] = bind_argument(parameter, argument)
        elif isinstance(parameter, TypeParameter):
            if argument.kind != "type":
                raise CppDiagnostic("cpp.template-argument-kind", "template parameter requires a type argument", argument.coord)
            bindings[parameter.index] = argument.value
        else:
            if argument.kind != "value":
                raise CppDiagnostic("cpp.template-argument-kind", "template parameter requires a value argument", argument.coord)
            dtype = (bind or substitute)(parameter.dtype, bindings)
            if dependent(dtype):
                raise CppDiagnostic("cpp.unsupported.non-type-template-deduction",
                                    "non-type parameter type requires an earlier explicit type argument", argument.coord)
            if isinstance(dtype, (PointerType, MemberPointerType)):
                from pcc.frontends.cpp.function_arguments import convert
                bindings[parameter.index] = convert(argument.value, dtype, argument.coord)
            else:
                bindings[parameter.index] = convert_integral_argument(argument.value, dtype, types, argument.coord)
    return bindings


def _forwarded(parameter, explicit_count):
    """[temp.deduct.call]/3: whether this is `T &&` for a T that the call deduces."""
    return (isinstance(parameter, ReferenceType) and parameter.rvalue and isinstance(parameter.referent, TypeParameter)
            and parameter.referent.index >= explicit_count)


def deduce(function, arguments, explicit_arguments=None, types=None, *, unbound_is_nonviable=False, lvalues=(),
           omitted_arguments=False, arrays=(), result=None):
    """Bind an explicit prefix, then deduce supported remaining type patterns.

    Values are inferred only from direct class-template argument positions,
    never runtime argument values or arithmetic expressions. Reference patterns
    preserve referent cv; the caller must supply the original argument type and
    separately enforce reference binding. Parameter ordinals survive renaming.
    `lvalues` tells which arguments of a call are lvalues, before an array decays. With
    `omitted_arguments` the parameters after the arguments have defaults,
    which take no part ([temp.deduct.call]/4, [temp.deduct.type]/5.6).
    `arrays` has the array type of each decayed argument, which a reference
    parameter sees ([temp.deduct.call]/2). A declaration of a specialization
    has its `result` type as well ([temp.deduct.decl]/1).
    """
    if len(function.parameters) != len(arguments) and not omitted_arguments:
        return None
    explicit = () if explicit_arguments is None else explicit_arguments
    if len(explicit) > len(function.template_parameters):
        raise CppDiagnostic("cpp.template-argument-count", "too many template arguments", explicit[-1].coord)
    bindings = bind_explicit(function.template_parameters, explicit, types,
                             getattr(function, 'bind_signature_type', None))
    # Once every template parameter is explicit, deduction is unnecessary.
    # The overload resolver checks substituted parameter conversions separately.
    if len(explicit) == len(function.template_parameters):
        return tuple(bindings)
    named_only = set()
    for position, (parameter, argument) in enumerate(zip(function.parameters, arguments)):
        if _fully_explicit_pattern(parameter, len(explicit)):
            continue
        if getattr(_innermost(parameter), 'cpp_template_member_type_pattern', False):
            continue  # [temp.deduct.type]/5: a nested-name-specifier is not deduced.
        named_only |= _named_by_tokens(parameter)
        if _deduces_nothing(parameter):
            continue
        if getattr(argument, 'cpp_braced_list', False):
            from pcc.frontends.cpp.braced_lists import deduction_pairs
            for pattern, element in deduction_pairs(parameter, argument):
                if not _fully_explicit_pattern(pattern, len(explicit)) and not _deduce_type_pattern(pattern, element, bindings, len(explicit)):
                    return None
            unbound_is_nonviable = True  # [temp.deduct.call]/1: another parameter is a non-deduced context.
            continue
        if getattr(argument, 'cpp_overload_set', False):
            from pcc.frontends.cpp.overload_sets import deduce as deduce_overload
            deduce_overload(parameter, argument, bindings, len(explicit), _deduce_type_pattern)
            unbound_is_nonviable = True  # [temp.deduct.call]/6: it may deduce nothing.
            continue
        array = arrays[position] if position < len(arrays) and isinstance(parameter, ReferenceType) else None
        argument = argument if array is None else array
        # A by-value T discards top-level cv. A T& pattern does not.
        source = argument if isinstance(parameter, ReferenceType) else unqualified(argument)
        lvalue = position < len(lvalues) and lvalues[position]
        if lvalue and _forwarded(parameter, len(explicit)):
            parameter, source = parameter.referent, ReferenceType(source)
        if not deduce_parameter(parameter, source, bindings, len(explicit)):
            return None
    if (result is not None and function.dtype is not None and not _deduces_nothing(function.dtype)
            and not _fully_explicit_pattern(function.dtype, len(explicit))
            and not getattr(_innermost(function.dtype), 'cpp_template_member_type_pattern', False)
            and not deduce_parameter(function.dtype, result, bindings, len(explicit))):
        return None
    if function.retained_body is not None or getattr(function, "bind_default", None) is not None:
        from pcc.frontends.cpp.retained_templates import default_argument
        for parameter in function.template_parameters:
            if bindings[parameter.index] is None:
                bindings[parameter.index] = default_argument(function, parameter, bindings)
    for parameter, binding in zip(function.template_parameters, bindings):
        if binding is None and parameter.index in named_only:
            raise CppDiagnostic("cpp.unsupported.non-type-template-deduction",
                                "deducing a template argument from this parameter type is not implemented",
                                parameter.coord)
        if binding is None and isinstance(parameter, ValueParameter):
            if unbound_is_nonviable or isinstance(parameter.dtype, (PointerType, MemberPointerType)):
                # This parameter has neither a deduced nor explicit argument,
                # and there are no defaults in the admitted template syntax.
                return None
            raise CppDiagnostic("cpp.unsupported.non-type-template-deduction",
                                "non-type template arguments must be provided explicitly", parameter.coord)
    if any(binding is None for binding in bindings):
        return None
    return tuple(bindings)


def mangle_argument(argument, substitutions):
    if isinstance(argument, FunctionArgument):
        if argument.name is None:
            return "L" + _mangle_type(argument.dtype, substitutions) + "0E"
        from pcc.frontends.cpp.template_abi import mangle_function_argument
        return "XadL" + mangle_function_argument(argument.symbol, substitutions) + "EE"
    if isinstance(argument, IntegralArgument):
        value = ("n" + str(-argument.value) if argument.value < 0 else str(argument.value))
        code = (_mangle_type(argument.dtype, substitutions) if is_enum_type(argument.dtype)
                else scalar_mangling_code(argument.dtype))
        return "L" + code + value + "E"
    return scalar_mangling_code(argument)


def mangle_instance(function, arguments, substitutions=None):
    """Namespace-owned function template ABI, sharing all substitution entries."""
    from pcc.frontends.cpp.parameter_packs import encoded
    from pcc.frontends.cpp.template_abi import has_private_name, mangle_function_arguments, mangle_template_type
    private, declared = has_private_name(function, arguments), function.template_parameters
    function, arguments, packs = encoded(function, arguments)
    path = function.owner.namespace_path() if function.owner is not None else ()
    substitutions = [] if substitutions is None else substitutions
    key = ('function-template-prefix', function)
    if key in substitutions:
        template = _substitution(substitutions.index(key))
    else:
        template = encode_namespaces(path, substitutions) + (
            encoded_operator(function.name, len(function.parameters)) or str(len(function.name)) + function.name)
        substitutions.append(key)
    name = (template + 'I'
            + mangle_function_arguments(declared, arguments, substitutions, private, packs) + 'E')
    if path not in ((), ('std',)):
        name = 'N' + name + 'E'
    signature = mangle_template_type(function.dtype, substitutions, private)
    signature += ''.join(mangle_template_type(p, substitutions, private) for p in function.parameters) or 'v'
    return '_Z' + name + signature + ('z' if function.variadic else '')
