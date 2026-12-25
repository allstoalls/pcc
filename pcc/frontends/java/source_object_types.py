"""Types and the closed class hierarchy of the native object lane.

JLS 4.5 (parameterized types), 4.10 (subtyping), 5.1.7/5.1.8 (boxing),
5.1.10 (capture), 8.4.2/8.4.8 (signatures, overriding) and 15.12.2 (overload
selection). Every class is supplied source or one of the owned java.*
definitions, so subtyping and virtual dispatch are closed.

Raw types and unchecked casts stay explicit gaps in user source. Heap
pollution is therefore impossible, and a value of a type variable needs no
hidden cast at its use.
"""
from dataclasses import dataclass, field
from itertools import count

from .source_types import (
    ArrayType, ClassType, DECLARED, GenericClassType, ObjectArrayType, TypeVariable, erasure, widening,
)


OBJECT = ClassType("java/lang/Object")
STRING = ClassType("java/lang/String")
THROWABLE = "java/lang/Throwable"
BOX_NAMES = {
    "boolean": "java/lang/Boolean", "byte": "java/lang/Byte", "short": "java/lang/Short",
    "char": "java/lang/Character", "int": "java/lang/Integer", "long": "java/lang/Long",
    "float": "java/lang/Float", "double": "java/lang/Double",
}
BOXES = {primitive: ClassType(name) for primitive, name in BOX_NAMES.items()}
UNBOXED = {boxed: primitive for primitive, boxed in BOXES.items()}
_capture_numbers = count(1)


@dataclass(frozen=True)
class WildcardType:
    """A resolved wildcard type argument (JLS 4.5.1)."""
    kind: str | None = None
    bound: object = None

    def __str__(self):
        return "?" if self.kind is None else "? " + self.kind + " " + str(self.bound)


@dataclass(frozen=True)
class CapturedType:
    """A fresh type variable of JLS 5.1.10 capture conversion."""
    upper: object
    lower: object
    number: int

    def __str__(self):
        return "capture of ?" + (" super " + str(self.lower) if self.lower is not None else
                                 " extends " + str(self.upper) if self.upper != OBJECT else "")


class PendingType:
    """A poly expression waiting for its target type."""

    def __init__(self, kind, node):
        self.kind = kind
        self.node = node

    def __str__(self):
        return "lambda expression" if self.kind == "lambda" else str(self.node.value)


@dataclass
class Invocation:
    """One selected member of JLS 15.12.2, with its owner's type arguments applied."""
    method: object
    parameters: tuple
    result: object
    variable_arity: bool = False
    mode: str = "static"  # static, special (exact) or virtual
    explicit_types: tuple = ()
    method_substitution: tuple = ()


@dataclass(frozen=True)
class ImplicitMethod:
    """One unbounded static method, with one contextual nominal variable.

    All argument expressions have already been typed once. These proper
    types are immutable constraints, not a speculative rewrite of an AST.
    No generic overload, wildcard, capture, bound intersection or LUB is
    represented by this deliberately small domain.
    """
    method: object
    owner: object
    variable: TypeVariable
    lower: object
    argument_types: tuple
    result: object
    poly: bool
    variable_arity: bool = False


@dataclass
class MemberTable:
    fields: dict = field(default_factory=dict)
    methods: dict = field(default_factory=dict)  # name -> list of SourceMethod
    constructors: list = field(default_factory=list)


def is_array(dtype):
    return isinstance(dtype, (ArrayType, ObjectArrayType))


def is_reference(dtype):
    return dtype == "null" or not isinstance(dtype, (str, PendingType))


def is_class(dtype):
    return isinstance(dtype, ClassType)


def array_of(component):
    return ArrayType(component) if isinstance(component, str) else ObjectArrayType(component)


def substitute(dtype, mapping):
    if not mapping:
        return dtype
    if isinstance(dtype, TypeVariable):
        return mapping.get(dtype, dtype)
    if isinstance(dtype, GenericClassType):
        return GenericClassType(dtype.class_name, tuple(substitute(item, mapping) for item in dtype.arguments))
    if isinstance(dtype, WildcardType) and dtype.bound is not None:
        return WildcardType(dtype.kind, substitute(dtype.bound, mapping))
    if isinstance(dtype, ObjectArrayType):
        return array_of(substitute(dtype.component, mapping))
    return dtype


def erased(dtype):
    """Erasure including captured variables; wildcards never reach this point."""
    if isinstance(dtype, CapturedType):
        return erased(dtype.upper)
    if isinstance(dtype, ObjectArrayType):
        return ObjectArrayType(erased(dtype.component))
    return erasure(dtype)


def capture(dtype):
    if isinstance(dtype, GenericClassType) and any(isinstance(item, WildcardType) for item in dtype.arguments):
        return GenericClassType(dtype.class_name, tuple(
            CapturedType(item.bound if item.kind == "extends" else OBJECT,
                         item.bound if item.kind == "super" else None, next(_capture_numbers))
            if isinstance(item, WildcardType) else item for item in dtype.arguments))
    return dtype


class ObjectHierarchy:
    """Subtyping, membership, overriding and overload selection over `program_of`."""

    def variables(self, program):
        return tuple(TypeVariable(token.text, program.name) for token in program.type_parameters)

    def own_type(self, program):
        variables = self.variables(program)
        return GenericClassType(program.name, variables) if variables else ClassType(program.name)

    def arguments_of(self, dtype):
        """The substitution of a class type's parameters by its arguments."""
        if not isinstance(dtype, GenericClassType):
            return {}
        return dict(zip(self.variables(self.program_of(dtype.class_name)), dtype.arguments))

    def direct_supertypes(self, dtype):
        if isinstance(dtype, CapturedType):
            return (dtype.upper,)
        if not is_class(dtype):
            return (OBJECT,)
        if dtype == OBJECT:
            return ()
        program = self.program_of(dtype.class_name)
        self.resolve_header(program)
        supers = (() if program.superclass is None else (program.superclass,)) + tuple(program.interfaces)
        mapping = self.arguments_of(dtype)
        return tuple(substitute(item, mapping) for item in supers) or (OBJECT,)

    def supertypes(self, dtype):
        """The type itself and each supertype once: classes first, then interfaces."""
        result, pending, interfaces = [], [dtype], []
        while pending or interfaces:
            current = pending.pop(0) if pending else interfaces.pop(0)
            if current in result:
                continue
            result.append(current)
            for item in self.direct_supertypes(current):
                if is_class(item) and self.program_of(item.class_name).is_interface:
                    interfaces.append(item)
                else:
                    pending.append(item)
        # An interface has Object's public members, after its own (JLS 9.2).
        if OBJECT in result:
            result.remove(OBJECT)
            result.append(OBJECT)
        return result

    def as_super(self, dtype, name):
        for item in self.supertypes(dtype):
            if is_class(item) and item.class_name == name:
                return item
        return None

    def subtype(self, source, target):
        if source == target:
            return True
        if not is_reference(source) or not is_reference(target) or target == "null":
            return False
        if source == "null" or target == OBJECT:
            return True
        if isinstance(target, CapturedType):
            return target.lower is not None and self.subtype(source, target.lower)
        if isinstance(source, CapturedType):
            return self.subtype(source.upper, target)
        if isinstance(source, (ArrayType, ObjectArrayType)):
            if is_class(target):
                return target.class_name in {"java/lang/Cloneable", "java/io/Serializable"}
            return (isinstance(source, ObjectArrayType) and isinstance(target, ObjectArrayType)
                    and self.subtype(source.component, target.component))
        if not is_class(target) or not is_class(source):
            return False
        parent = self.as_super(source, target.class_name)
        if parent is None:
            return False
        if not isinstance(target, GenericClassType) or parent == target:
            return True
        return (isinstance(parent, GenericClassType)
                and all(self.contains(outer, inner) for outer, inner in zip(target.arguments, parent.arguments)))

    def contains(self, outer, inner):
        """JLS 4.5.1 type argument containment."""
        if outer == inner:
            return True
        if not isinstance(outer, WildcardType):
            return False
        if outer.kind is None:
            return True
        if outer.kind == "extends":
            if isinstance(inner, WildcardType):
                return inner.kind == "extends" and self.subtype(inner.bound, outer.bound) or outer.bound == OBJECT
            return self.subtype(inner, outer.bound)
        if isinstance(inner, WildcardType):
            return inner.kind == "super" and self.subtype(outer.bound, inner.bound)
        return self.subtype(outer.bound, inner)

    def castable(self, source, target):
        """JLS 5.1.6.1: whether a checked narrowing or widening cast can succeed."""
        if self.subtype(source, target) or self.subtype(target, source):
            return True
        source, target = erased(source), erased(target)
        if self.subtype(source, target) or self.subtype(target, source):
            return True
        if isinstance(source, ObjectArrayType) and isinstance(target, ObjectArrayType):
            return self.castable(source.component, target.component)
        if not is_class(source) or not is_class(target):
            return False
        left, right = self.program_of(source.class_name), self.program_of(target.class_name)
        if left.is_interface or right.is_interface:
            return not ("final" in left.modifiers or "final" in right.modifiers)
        return False

    def unchecked(self, source, target):
        """Whether a legal cast could not be checked by the erased run-time type."""
        if self.subtype(source, target):
            return False
        if isinstance(target, (TypeVariable, CapturedType)):
            return True
        if isinstance(target, ObjectArrayType):
            return (self.unchecked(source.component, target.component) if isinstance(source, ObjectArrayType)
                    else self.unchecked(OBJECT, target.component))
        if isinstance(target, GenericClassType):
            if all(isinstance(item, WildcardType) and item.kind is None for item in target.arguments):
                return False
            # The source type fixes every argument of the narrower class when
            # the class view of the target's own supertype equals the source.
            program = self.program_of(target.class_name)
            view = self.as_super(self.own_type(program), source.class_name) if is_class(source) else None
            if isinstance(view, GenericClassType) and set(view.arguments) >= set(self.variables(program)):
                return self.as_super(target, source.class_name) != source
            return True
        return False

    # Members -------------------------------------------------------------

    def signature(self, method, view):
        """Parameter types of `method` as a member of the class type `view`."""
        owner = self.as_super(view, method.owner)
        mapping = self.arguments_of(owner) if owner is not None else {}
        return tuple(substitute(dtype, mapping) for dtype in method.parameter_types)

    def same_signature(self, method, other, view):
        if len(method.parameter_types) != len(other.parameter_types):
            return False
        left, right = self.signature(method, view), self.signature(other, view)
        return left == right or method.parameter_types == tuple(erased(dtype) for dtype in other.parameter_types)

    def inheritable(self, method, program):
        """JLS 8.4.8/9.4.1: whether a subclass `program` can inherit or override it."""
        if "private" in method.modifiers:
            return False
        if method.modifiers & {"public", "protected"}:
            return True
        return self.program_of(method.owner).package == program.package

    def member_methods(self, dtype, name):
        """(method, owner type) members named `name`, with overridden ones removed."""
        result = []
        own = dtype
        while isinstance(own, CapturedType):
            own = own.upper
        if not is_class(own):
            own = OBJECT
        program = self.program_of(own.class_name)
        for owner in self.supertypes(own):
            declaring = self.program_of(owner.class_name)
            for method in self.members(declaring).methods.get(name, ()):
                if declaring is not program:
                    if not self.inheritable(method, program) or declaring.is_interface and "static" in method.modifiers:
                        continue
                    if program.is_interface and declaring.name == "java/lang/Object" and "public" not in method.modifiers:
                        continue
                if any(self.same_signature(other, method, own) for other, _ in result):
                    continue
                result.append((method, owner))
        return result

    def find_field(self, dtype, name):
        """(field, owner type) of a possibly inherited field, or None (JLS 8.3)."""
        if not is_class(dtype):
            return None
        for owner in self.supertypes(dtype):
            declaring = self.program_of(owner.class_name)
            found = self.members(declaring).fields.get(name)
            if found is not None and (declaring.name == dtype.class_name
                                      or self.inheritable(found, self.program_of(dtype.class_name))):
                return found, owner
        return None

    def implementation(self, program, method):
        """The body that an invocation of `method` runs for an instance of `program`.

        A class declaration wins over every interface default (JLS 9.4.1.3);
        among defaults the most specific interface comes first in `supertypes`.
        """
        view = self.own_type(program)
        default = None
        for owner in self.supertypes(view):
            declaring = self.program_of(owner.class_name)
            for candidate in self.members(declaring).methods.get(method.token.text, ()):
                if candidate.modifiers & {"static"}:
                    continue
                if candidate is not method and not (
                        self.inheritable(method, declaring) and self.same_signature(candidate, method, view)):
                    continue
                if not declaring.is_interface:
                    return candidate
                if "abstract" not in candidate.modifiers and (default is None or self.subtype(
                        owner, ClassType(default.owner))):
                    default = candidate
        return default

    def functional_method(self, dtype):
        """JLS 9.8: the single abstract method of a functional interface type, or None."""
        if not is_class(dtype) or not self.program_of(dtype.class_name).is_interface:
            return None
        found = []
        for owner in self.supertypes(dtype):
            program = self.program_of(owner.class_name)
            if not program.is_interface:
                continue
            for methods in self.members(program).methods.values():
                for method in methods:
                    if "abstract" not in method.modifiers or any(
                            "public" in item.modifiers and self.same_signature(method, item, dtype)
                            for item in self.members(self.program_of("java/lang/Object")).methods.get(
                                method.token.text, ())):
                        continue
                    if not any(self.same_signature(other, method, dtype) for other, _ in found
                               if other.token.text == method.token.text):
                        found.append((method, owner))
        return found[0] if len(found) == 1 else None

    # Conversions and overloads -------------------------------------------

    def box(self, primitive):
        return BOXES[primitive]

    def unboxed(self, dtype):
        while isinstance(dtype, CapturedType):
            dtype = dtype.upper
        return UNBOXED.get(dtype)

    def strict(self, source, target):
        """JLS 5.3 strict invocation: identity, primitive widening or subtyping."""
        if isinstance(source, str) and source in DECLARED:
            return isinstance(target, str) and widening(source, target)
        return is_reference(source) and is_reference(target) and self.subtype(source, target)

    def loose(self, source, target):
        """Loose invocation adds boxing or unboxing, then widening."""
        if self.strict(source, target):
            return True
        if isinstance(source, str) and source in DECLARED:
            return is_reference(target) and self.subtype(self.box(source), target)
        if source != "null" and is_reference(source) and isinstance(target, str):
            primitive = self.unboxed(source)
            return primitive is not None and widening(primitive, target)
        return False

    def accepts(self, node, target, conversion):
        if isinstance(node.dtype, PendingType):
            return self.pending_compatible(node, target)
        return conversion(node.dtype, target)

    def pending_compatible(self, node, target):
        """JLS 15.12.2.1 potential compatibility of a poly argument expression."""
        pending = node.dtype
        if pending.kind == "conditional":
            return all(self.accepts(child, target, self.loose) for child in pending.node.children[1:])
        if pending.kind == "diamond":
            return is_class(target) and self.subtype(ClassType(pending.node.symbol.name), ClassType(target.class_name)) \
                or isinstance(target, (TypeVariable, CapturedType))
        if pending.kind == "generic_call":
            # Applicability can examine several ordinary outer target types.
            # Solve each from the same immutable lower bound, without
            # converting or consuming even one of the actual arguments.
            return self.solve_implicit(pending.node.symbol, target, pending.node.token) is not None
        if isinstance(target, TypeVariable):
            return False
        found = self.functional_method(target)
        if found is None:
            return False
        method, _ = found
        expression = pending.node
        if len(expression.value) != len(method.parameter_types):
            return False
        body = expression.children[0]
        if body.kind != "block":
            statement = body.kind in {"call", "method_call", "super_call", "mutation", "class_new"}
            return statement or method.result != "void"
        return returns_value(body) != (method.result == "void") or not contains_return(body)

    def select(self, candidates, arguments, token, description, *, explicit_types=()):
        """JLS 15.12.2: substitute explicit method variables before applicability."""
        instances = []
        for method, owner in candidates:
            variables = method.type_variables
            if variables and not explicit_types:
                token.error("generic method invocation without explicit type arguments requires method inference",
                            code="java.unsupported.generic-declarations")
            if variables and len(variables) != len(explicit_types):
                continue
            if variables and method.is_varargs:
                if len(candidates) != 1:
                    self.generic_varargs_gap(token, "generic variable-arity overload selection is not admitted")
                if not self.reifiable_scalar(explicit_types[0]):
                    self.generic_varargs_gap(token, "generic variable-arity component must be a proper reifiable class")
            # The admitted method bounds are Object. Explicit type arguments
            # were resolved as reference types before overload selection.
            if variables and not all(self.subtype(actual, OBJECT) for actual in explicit_types):
                continue
            mapping = dict(zip(variables, explicit_types))
            instance = Invocation(method, *self.applied(method, owner, mapping),
                                  explicit_types=explicit_types, method_substitution=tuple(mapping.items()))
            instances.append(instance)
        for conversion, variable in ((self.strict, False), (self.loose, False), (self.loose, True)):
            applicable = []
            for item in instances:
                parameters = item.parameters
                if variable:
                    if not item.method.is_varargs or len(arguments) < len(parameters) - 1:
                        continue
                    fixed = parameters[:-1]
                    rest = len(arguments) - len(fixed)
                    parameters = (*fixed, *([parameters[-1].component] * rest))
                if len(parameters) == len(arguments) and all(
                        self.accepts(node, dtype, conversion) for node, dtype in zip(arguments, parameters)):
                    applicable.append((item, parameters))
            if applicable:
                chosen = self.most_specific(applicable, token, description)
                chosen.variable_arity = variable
                if chosen.method.type_variables and chosen.method.is_varargs:
                    actual = tuple(node.dtype for node in arguments)
                    if variable:
                        self.homogeneous_varargs_lower(actual, token)
                    else:
                        self.fixed_varargs_lower(actual[0], token)
                return chosen
        return None

    def implicit_gap(self, token, detail):
        token.error("generic method invocation without explicit type arguments requires method inference: " + detail,
                    code="java.unsupported.generic-declarations")

    def generic_varargs_gap(self, token, detail):
        token.error("generic variable-arity invocation is outside the bounded source domain: " + detail,
                    code="java.unsupported.generic-declarations")

    def inference_reference(self, dtype):
        """Proper denotable reference types of this inference domain only."""
        if isinstance(dtype, GenericClassType):
            return all(self.inference_reference(item) for item in dtype.arguments)
        if isinstance(dtype, ClassType):
            # A raw parameterized name is not a proper inferred substitution.
            return not self.program_of(dtype.class_name).type_parameters
        if isinstance(dtype, ObjectArrayType):
            return self.inference_reference(dtype.component)
        return isinstance(dtype, ArrayType)

    def reifiable_scalar(self, dtype):
        # Deliberately narrower than all reifiable Java types: nested arrays,
        # wildcard-instantiated classes, raw types and parameterized elements
        # do not enter the bounded synthesized-array domain.
        return (isinstance(dtype, ClassType) and not isinstance(dtype, GenericClassType)
                and self.inference_reference(dtype))

    def check_generic_varargs_declaration(self, method):
        variables = method.type_variables
        result = method.result
        if (len(variables) != 1 or "static" not in method.modifiers or method.is_constructor or
                method.throws or method.parameter_types != (ObjectArrayType(variables[0]),)):
            method.token.error("generic variable-arity methods require one unbounded static T... parameter and no throws clause",
                               code="java.unsupported.generic-declarations")
        variable, = variables
        poly = result == variable or (isinstance(result, GenericClassType) and result.arguments == (variable,))
        if not poly and result not in DECLARED | {"void"} and not self.inference_reference(result):
            method.token.error("generic variable-arity result must be T, one invariant nominal F<T>, or a proper fixed type",
                               code="java.unsupported.generic-declarations")

    def fixed_varargs_lower(self, actual, token):
        # A null literal in the sole array position is a null array, not one
        # synthesized null element. A valid existing array is passed intact.
        if actual == "null":
            return None
        if not isinstance(actual, ObjectArrayType) or not self.reifiable_scalar(actual.component):
            self.generic_varargs_gap(token, "fixed generic variable-arity array requires a proper reifiable class component")
        return actual.component

    def homogeneous_varargs_lower(self, actual, token):
        lower = None
        for dtype in actual:
            if dtype == "null":
                continue
            concrete = self.box(dtype) if dtype in DECLARED else dtype
            if not self.reifiable_scalar(concrete):
                self.generic_varargs_gap(token, "generic variable-arity component must be a proper reifiable class")
            if lower is not None and lower != concrete:
                self.generic_varargs_gap(token, "heterogeneous generic variable-arity arguments require least-upper-bound inference")
            lower = concrete
        return lower

    def implicit_method(self, candidates, arguments, token):
        """JLS 18.5.1, narrow applicability with no competing generic member.

        The ordinary fixed-arity domain has at most one direct lower bound.
        A sole varargs T... additionally admits repeated identical proper
        scalar lowers after boxing, or a fixed existing reified array.
        Null contributes no lower bound. Generic overloads, nested formal
        patterns, heterogeneous lower bounds and checked-throw inference stay
        explicit rather than guessed.
        """
        if len(candidates) != 1:
            self.implicit_gap(token, "one unique static candidate is required")
        method, owner = candidates[0]
        if (len(method.type_variables) != 1 or "static" not in method.modifiers or
                method.is_constructor or method.throws):
            self.implicit_gap(token, "one unbounded static fixed-arity variable and no throws clause")
        variable, = method.type_variables
        parameters, result = method.parameter_types, method.result
        if method.is_varargs:
            self.check_generic_varargs_declaration(method)
            actual = tuple(node.dtype for node in arguments)
            # Applicability determines fixed vs expanded before a return
            # target contributes anything (JLS 15.12.2 and 18.5.1). A valid
            # existing array or null array is not repacked if a subsequent
            # invariant target constraint is incompatible.
            fixed = len(actual) == 1 and (actual[0] == "null" or isinstance(actual[0], ObjectArrayType))
            lower = (self.fixed_varargs_lower(actual[0], token) if fixed else
                     self.homogeneous_varargs_lower(actual, token))
            poly = result == variable or (isinstance(result, GenericClassType) and result.arguments == (variable,))
            plan = ImplicitMethod(method, owner, variable, lower, actual, result, poly, variable_arity=not fixed)
            return plan if self.solve_implicit(plan, None, token) is not None else None
        if parameters.count(variable) > 1:
            self.implicit_gap(token, "multiple lower-bound constraints require least-upper-bound inference")
        for formal in parameters:
            if formal != variable and formal not in DECLARED and not self.inference_reference(formal):
                self.implicit_gap(token, "nested generic formal, wildcard, capture or raw type")
        poly = result == variable or (isinstance(result, GenericClassType) and result.arguments == (variable,))
        if not poly and result not in DECLARED | {"void"} and not self.inference_reference(result):
            self.implicit_gap(token, "result must be T, one invariant nominal F<T>, or a proper fixed type")
        if len(parameters) != len(arguments):
            return None
        bound = None
        actual = tuple(node.dtype for node in arguments)
        for formal, dtype in zip(parameters, actual):
            if dtype != "null" and dtype not in DECLARED and not self.inference_reference(dtype):
                self.implicit_gap(token, "poly argument, type variable, wildcard or capture")
            if formal == variable:
                bound = None if dtype == "null" else self.box(dtype) if dtype in DECLARED else dtype
            elif not self.loose(dtype, formal):
                return None
        plan = ImplicitMethod(method, owner, variable, bound, actual, result, poly)
        # With one lower bound and Object as the only upper bound, its most
        # specific proper lower (or Object if unconstrained) witnesses basic
        # applicability. The target may subsequently constrain it further.
        return plan if self.solve_implicit(plan, None, token) is not None else None

    def solve_implicit(self, plan, target, token):
        """JLS 18.5.2, one variable, ordinary proper reference targets.

        T returned directly contributes an upper bound. Invariant F<T>
        returned to the same nominal F<U> contributes equality T=U. A
        proper unrelated erased target cannot be made compatible by choosing
        T. Parameterized-supertype/wildcard and primitive-result inference
        are deliberately unadmitted; do not make them look inapplicable
        when they could change the selected outer overload.
        """
        lower = plan.lower
        binding = lower if lower is not None else OBJECT
        if target is not None and plan.poly:
            direct = plan.result == plan.variable
            if isinstance(target, str):
                if not direct or target not in DECLARED:
                    return None
                self.implicit_gap(token, "primitive target of a method variable requires unboxing inference")
            if not self.inference_reference(target):
                # Even a wildcard constraint might make an overload succeed.
                self.implicit_gap(token, "target must be a proper denotable reference type")
            if direct:
                if lower is None:
                    binding = target
                elif not self.subtype(lower, target):
                    return None
            elif isinstance(target, GenericClassType):
                if target.class_name != plan.result.class_name:
                    if self.subtype(erased(plan.result), erased(target)):
                        self.implicit_gap(token, "parameterized supertype target requires generic constraint projection")
                    return None
                binding, = target.arguments
                if lower is not None and not self.subtype(lower, binding):
                    return None
        if not self.inference_reference(binding) or not self.subtype(binding, OBJECT):
            return None
        if plan.method.is_varargs and not self.reifiable_scalar(binding):
            self.generic_varargs_gap(token, "generic variable-arity component must be a proper reifiable class")
        mapping = {plan.variable: binding}
        parameters, result = self.applied(plan.method, plan.owner, mapping)
        # The original declared signature and its substituted array parameter
        # remain on Invocation. Only applicability examines each expanded
        # element; bind_arguments owns the sole synthesized typed array.
        effective = ((parameters[0].component,) * len(plan.argument_types) if plan.variable_arity else parameters)
        if len(effective) != len(plan.argument_types) or not all(
                self.loose(source, formal) for source, formal in zip(plan.argument_types, effective)):
            return None
        if target is not None and not self.subtype(result, target):
            return None
        return Invocation(plan.method, parameters, result, variable_arity=plan.variable_arity,
                          mode="static", method_substitution=tuple(mapping.items()))

    def applied(self, method, owner, method_arguments=None):
        mapping = self.arguments_of(owner)
        if method_arguments:
            mapping.update(method_arguments)
        return (tuple(substitute(dtype, mapping) for dtype in method.parameter_types),
                capture(substitute(method.result, mapping)))

    def most_specific(self, applicable, token, description):
        best = [item for item, parameters in applicable if all(
            len(parameters) != len(others) or all(self.strict(left, right) for left, right in zip(parameters, others))
            for _, others in applicable)]
        if any(item.method.type_variables for item, _ in applicable) and len(best) != 1:
            token.error("generic most-specific tie requires full generic method specificity rules",
                        code="java.unsupported.generic-declarations")
        if len(best) > 1:
            # Override-equivalent members of several supertypes: prefer a body
            # (JLS 15.12.2.5); otherwise any of the abstract declarations.
            concrete = [item for item in best if "abstract" not in item.method.modifiers]
            if len(concrete) <= 1 and len({item.parameters for item in best}) == 1:
                return (concrete or best)[0]
        if len(best) != 1:
            token.error("ambiguous invocation of " + description)
        return best[0]


def contains_return(node):
    return node.kind == "return" or node.kind != "lambda" and any(contains_return(child) for child in node.children)


def returns_value(node):
    """Whether a lambda block returns values (JLS 15.27.2 value-compatible)."""
    if node.kind == "return":
        return bool(node.children)
    return node.kind != "lambda" and any(returns_value(child) for child in node.children)
