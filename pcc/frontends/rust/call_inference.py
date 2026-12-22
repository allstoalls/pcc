"""Argument/result-constrained generic calls, with fallback deferred per body.

This is language checking, not another instantiation cache: completed argument
constraints are handed to GenericFunctions.select and its shared worklist.
Unbound parameters get declaration-keyed inference variables, not a guessed
concrete type. Unresolved variables fail before any instance is registered.
"""
from dataclasses import replace

from .generics import children, substitute
from .types import (
    STATIC_STR, is_borrowed_str, FixedArrayType, ProjectedParameter, SharedReference, TupleType, TypeApplication,
    TypeParameter,
)


def partial(ty):
    from .semantics import _root
    ty = _root(ty)
    if isinstance(ty, FixedArrayType):
        return FixedArrayType(partial(ty.element), ty.length)
    if isinstance(ty, TupleType):
        return TupleType(tuple(partial(t) for t in ty.elements))
    if isinstance(ty, TypeApplication):
        return TypeApplication(ty.name, tuple(partial(t) for t in ty.arguments))
    if isinstance(ty, SharedReference):
        return SharedReference(partial(ty.referent), ty.mutable, ty.lifetime)
    if isinstance(ty, ProjectedParameter):
        # A projection waits for its base; ask again once that is known.
        base, trait = partial(ty.base), partial(ty.trait)
        if base != ty.base or trait != ty.trait:
            return ty.solver.project(base, trait, ty.member)
    return ty


def pending_integer(ty):
    from .semantics import InferredInteger, InferredType
    todo = [ty]
    while todo:
        item = partial(todo.pop())
        if isinstance(item, (InferredInteger, InferredType)):
            return True
        todo.extend(children(item))
    return False


def infer(checker, function, arguments, token, *, fixed_arguments=(), closures=None):
    """Call signature and type arguments from the operands' types.

    `closures` maps an operand's index to its unchecked closure expression
    (its type is None): the other operands and the parameter's Fn-family
    bound determine the closure's parameter types first.
    """
    from .semantics import InferredType, NEVER, unify
    parameters = checker.function_generics.parameters[function.declaration_name]
    # Keep each call's unknowns shared with its substituted result/parameters.
    # Later annotations, return types and argument contexts constrain these
    # same variables before finish selects the concrete shared-registry entry.
    # Fixed owner slots may themselves be shared inference variables. An
    # explicit method suffix is fixed too, never replaced by fresh unknowns.
    assert len(fixed_arguments) <= len(parameters)
    bindings = {parameter: fixed_arguments[index] if index < len(fixed_arguments) else InferredType(
        token, description=f"generic parameter {parameter.name} (result-context inference)")
        for index, parameter in enumerate(parameters)}

    def constrain(pattern, actual):
        actual = partial(actual)
        if actual == NEVER:
            return  # A diverging operand does not invent a concrete type.
        if isinstance(pattern, TypeParameter) and pattern in parameters:
            bindings[pattern] = unify(bindings[pattern], actual, token)
        elif isinstance(pattern, FixedArrayType) and isinstance(actual, FixedArrayType) and pattern.length == actual.length:
            constrain(pattern.element, actual.element)
        elif isinstance(pattern, TupleType) and isinstance(actual, TupleType) and len(pattern.elements) == len(actual.elements):
            for p, a in zip(pattern.elements, actual.elements):
                constrain(p, a)
        elif is_borrowed_str(pattern) and actual == STATIC_STR:
            return  # A literal-backed 'static slice coerces at the actual call.
        elif isinstance(pattern, SharedReference) and isinstance(actual, SharedReference):
            constrain(pattern.referent, actual.referent)
        elif (isinstance(pattern, TypeApplication) and isinstance(actual, TypeApplication)
              and pattern.name == actual.name and len(pattern.arguments) == len(actual.arguments)):
            for p, a in zip(pattern.arguments, actual.arguments):
                constrain(p, a)
        else:
            # A wholly unknown actual may stand for a composite formal. Bind
            # it to this call's variables, never to the callee's declaration
            # parameters, so enclosing result constraints can still reach it.
            unify(substitute(pattern, bindings), actual, token)

    for (_, pattern, _), actual in zip(function.params, arguments):
        if actual is not None:
            constrain(pattern, actual)
    solver = checker.traits.solver
    declared = checker.traits.signature_bindings(function)
    solver.propagate(parameters, bindings, token, declared)
    for index, expression in (closures or {}).items():
        from .closures import check_closure
        pattern = function.params[index][1]
        _, fact = solver.facts(pattern) if isinstance(pattern, TypeParameter) else ((), None)
        if fact is not None:
            fact = solver.substitute_callable(fact, {**declared, **bindings})
        closure = checker.expression_type(expression, check_closure(checker, expression, fact))
        constrain(pattern, closure)
    if closures:
        solver.propagate(parameters, bindings, token, declared)
    types = tuple(bindings[p] for p in parameters)
    signature = replace(function,
                        params=[(name, substitute(ty, bindings), mutable) for name, ty, mutable in function.params],
                        result=substitute(function.result, bindings), body=None,
                        type_parameters=(), instance_arguments=types)
    return signature, types


def finish(checker, requests):
    from .semantics import resolve
    for expression, declaration, arguments, token in requests:
        concrete = tuple(resolve(argument) for argument in arguments)
        checker.function_generics.remember_implementation(expression, declaration, concrete)
        expression.binding = checker.function_generics.select(declaration, concrete, token, normalized=True)
