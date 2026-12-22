"""Implementation selection, associated type projection and coherence.

https://doc.rust-lang.org/reference/items/implementations.html
https://doc.rust-lang.org/reference/items/implementations.html#trait-implementation-coherence
https://doc.rust-lang.org/reference/paths.html#qualified-paths

A trait reference is the trait's name, or a TypeApplication of that name to
its type arguments. Obligations come from two places only: the declared bounds
of a type parameter (the environment) and the implementations of the crate.
An implementation is matched against a type by substitution, never by its
spelling. Overlapping implementations are rejected when they are declared, so
at most one can apply; an owner that is still being inferred selects nothing.
"""
from dataclasses import dataclass

from .call_inference import partial, pending_integer
from .generics import children, substitute
from .syntax import RustError
from .types import (
    ClosureType, FixedArrayType, ProjectedParameter, SharedReference, TupleType, TypeApplication,
    TypeParameter,
)

MAX_SELECTION_DEPTH = 64
# What each closure trait implies, strongest first (core::ops::function).
CALLABLE_IMPLIES = {'Fn': ('Fn', 'FnMut', 'FnOnce'), 'FnMut': ('FnMut', 'FnOnce'), 'FnOnce': ('FnOnce',)}


def trait_name(trait):
    return trait.name if isinstance(trait, TypeApplication) else trait


def trait_arguments(trait):
    return trait.arguments if isinstance(trait, TypeApplication) else ()


@dataclass(frozen=True)
class ItemFact:
    """`P: Trait<Member = ty>`; `trait` is the trait that declares Member."""
    trait: object
    member: str
    ty: object


@dataclass(frozen=True)
class CallableFact:
    """`Fn(inputs) -> output` of one kind, from a bound or a closure."""
    kind: str
    inputs: tuple
    output: object

    def __str__(self):
        return self.kind + "(" + ", ".join(map(str, self.inputs)) + ") -> " + str(self.output)


@dataclass(eq=False)
class ImplTemplate:
    """One trait implementation, with its own type parameters (maybe none)."""
    implementation: object
    parameters: tuple
    trait: object
    owner: object
    members: dict
    values: dict

    def bindings(self, arguments):
        return dict(zip(self.parameters, arguments))


class TraitSolver:
    def __init__(self, traits):
        self.traits = traits
        self.checker = traits.checker
        self.items = {}       # parameter -> ItemFacts of its declared bounds
        self.callables = {}   # parameter -> CallableFact of its Fn-family bound
        self.call_facts = {}  # impl method parameter -> its trait's facts
        self.templates = {}   # trait name -> generic ImplTemplates
        self.by_implementation = {}
        self.projections = {}
        self.depth = 0

    # Associated types.

    def project(self, owner, trait, member):
        """`<owner as trait>::member`, reduced as far as the environment and
        the implementations allow."""
        owner = partial(owner)
        name = trait_name(trait)
        associated = self.traits.associated
        if isinstance(owner, TypeParameter):
            for fact in self.items.get(owner, ()):
                if fact.trait == trait and fact.member == member:
                    return fact.ty
            if self.traits.trait_self(owner, name):
                return associated.parameters[name, member]
            if trait in self.traits.parameter_bounds.get(owner, ()):
                return self.opaque(owner, trait, member)
        elif pending_integer(owner):
            return self.opaque(owner, trait, member)
        selected = self.select(owner, trait)
        if selected is not None:
            template, arguments = selected
            value = template.values.get(associated.parameters.get((name, member)))
            if value is not None:
                return substitute(value, template.bindings(arguments))
        return self.opaque(owner, trait, member)

    def opaque(self, owner, trait, member):
        key = owner, trait, member
        known = self.projections.get(key)
        if known is not None:
            return known
        projection = ProjectedParameter('associated type of ' + str(trait), 0, str(owner) + '::' + member,
                                        owner, trait, member, self)
        self.projections[key] = projection
        declared = self.traits.associated.parameters.get((trait_name(trait), member))
        if declared is not None:
            # The trait's own bounds on the associated type hold for it.
            markers = self.checker.standard_markers.constraints
            markers[projection] = markers.get(declared, frozenset())
            self.traits.parameter_bounds[projection] = self.traits.parameter_bounds.get(declared, frozenset())
            bindings = self.traits.trait_bindings(trait, owner)
            self.items[projection] = tuple(self.substitute_item(fact, bindings) for fact in self.items.get(declared, ()))
        return projection

    @staticmethod
    def substitute_item(fact, bindings):
        return ItemFact(substitute(fact.trait, bindings), fact.member, substitute(fact.ty, bindings))

    @staticmethod
    def substitute_callable(fact, bindings):
        return CallableFact(fact.kind, tuple(substitute(ty, bindings) for ty in fact.inputs),
                            substitute(fact.output, bindings))

    def path(self, base, member, token):
        """`T::Member`: the one bound of T whose trait declares Member."""
        associated = self.traits.associated
        found = [trait for trait in sorted(self.traits.parameter_bounds.get(base, ()), key=str)
                 if member in associated.declarations.get(trait_name(trait), ())]
        if not found:
            raise token.error(f'associated types on generic parameters need a bound that declares them: '
                              f'{base}::{member} (rustc E0220)')
        if len(found) > 1:
            raise token.error(f'ambiguous associated types on generic parameters: {base}::{member} is declared '
                              'by several bounds (rustc E0221)')
        return self.project(base, found[0], member)

    # Callable types.

    def callable_of(self, ty):
        """The strongest Fn-family signature a type implements, or None."""
        ty = partial(ty)
        if isinstance(ty, TypeParameter):
            return self.callables.get(ty)
        if isinstance(ty, ClosureType):
            # The external check proved every kind the closure is used as.
            closure = self.checker.closures[ty.identity]
            return CallableFact('Fn', tuple(map(partial, closure.inputs)), partial(closure.output))
        if isinstance(ty, SharedReference):
            # impl FnMut for &mut F where F: FnMut, and impl Fn for &F where F: Fn.
            inner = self.callable_of(ty.referent)
            wanted = 'FnMut' if ty.mutable else 'Fn'
            if inner is not None and wanted in CALLABLE_IMPLIES[inner.kind]:
                return CallableFact(wanted, inner.inputs, inner.output)
        return None

    # Selection.

    def select(self, owner, trait):
        """(template, arguments) of the implementation that applies, or None."""
        owner, trait = partial(owner), partial(trait)
        concrete = self.traits.impls.get((trait, owner))
        if concrete is not None:
            return self.traits.concrete_templates[trait, owner], ()
        candidates = self.templates.get(trait_name(trait), ())
        if not candidates or pending_integer(owner):
            return None
        self.depth += 1
        try:
            if self.depth > MAX_SELECTION_DEPTH:
                requirement = f'{owner}: {trait}'
                if len(requirement) > 60:
                    requirement = requirement[:57] + '...'
                message = f'overflow evaluating the requirement `{requirement}` (rustc E0275)'
                function = self.checker.current_function
                raise function.token.error(message) if function is not None else RustError(message)
            for template in candidates:
                arguments = self.match_template(template, owner, trait)
                if arguments is not None:
                    return template, arguments
        finally:
            self.depth -= 1
        return None

    def match_template(self, template, owner, trait, token=None):
        """The implementation's type arguments for `owner: trait`, or None.
        Without a trait reference only the self type is matched, and a trait
        argument it leaves open is an unknown of the method call."""
        bindings = {}
        if not ((trait is None or self.match(template.trait, trait, template, bindings))
                and self.match(template.owner, owner, template, bindings)):
            return None
        # A parameter outside the header is determined by a projection or a
        # callable output (E0207 rejects any other); each round fixes at
        # least one more parameter or stops.
        remaining = len(template.parameters) + 1
        while len(bindings) < len(template.parameters) and remaining:
            remaining -= 1
            for parameter in template.parameters:
                if parameter not in bindings:
                    continue
                owner_argument = bindings[parameter]
                for fact in self.items.get(parameter, ()):
                    actual = self.project(owner_argument, substitute(fact.trait, bindings), fact.member)
                    self.match(fact.ty, actual, template, bindings)
                fact = self.callables.get(parameter)
                actual = self.callable_of(owner_argument) if fact is not None else None
                if actual is not None and len(actual.inputs) == len(fact.inputs):
                    for pattern, ty in zip(fact.inputs + (fact.output,), actual.inputs + (actual.output,)):
                        self.match(pattern, ty, template, bindings)
        if len(bindings) < len(template.parameters):
            if trait is not None:
                return None
            from .semantics import InferredType
            for parameter in template.parameters:
                bindings.setdefault(parameter, InferredType(
                    token or template.implementation.token, description=f'trait argument {parameter} (method call inference)'))
        arguments = tuple(bindings[parameter] for parameter in template.parameters)
        # What is unknown now is checked once the call has resolved it.
        known = [parameter for parameter in template.parameters if not pending_integer(bindings[parameter])]
        met = self.unsatisfied(known, [bindings[parameter] for parameter in known], bindings) is None
        return arguments if met else None

    def possible(self, owner, name):
        """Generic implementations with a method `name` that a nominal owner
        with unresolved type arguments might still select."""
        return [template for templates in self.templates.values() for template in templates
                if name in template.members and (
                    isinstance(template.owner, TypeParameter)
                    or isinstance(template.owner, TypeApplication) and template.owner.name == owner.name)]

    def sole_general_template(self, owner, name):
        """Whether exactly one implementation offers `name` for the nominal
        owner and takes any type arguments: later inference cannot change the
        selection, and its bounds are checked once the arguments are known."""
        templates = self.possible(owner, name)
        concrete = any(isinstance(target, TypeApplication) and target.name == owner.name and name in members
                       for (_, target), members in self.traits.impls.items())
        if len(templates) != 1 or concrete or isinstance(templates[0].owner, TypeParameter):
            return False
        arguments = templates[0].owner.arguments
        return (all(argument in templates[0].parameters for argument in arguments)
                and len(set(arguments)) == len(arguments) == len(templates[0].parameters))

    def match(self, pattern, actual, template, bindings):
        actual = partial(actual)
        if isinstance(pattern, ProjectedParameter):
            # Not injective: it constrains nothing until its base is known.
            substituted = substitute(pattern, bindings)
            return substituted == pattern or partial(substituted) == actual
        if isinstance(pattern, TypeParameter) and pattern in template.parameters:
            if pattern in bindings:
                return partial(bindings[pattern]) == actual
            bindings[pattern] = actual
            return True
        if isinstance(pattern, SharedReference):
            return (isinstance(actual, SharedReference) and pattern.mutable == actual.mutable
                    and self.match(pattern.referent, actual.referent, template, bindings))
        if isinstance(pattern, TypeApplication):
            return (isinstance(actual, TypeApplication) and pattern.name == actual.name
                    and len(pattern.arguments) == len(actual.arguments)
                    and all(self.match(a, b, template, bindings)
                            for a, b in zip(pattern.arguments, actual.arguments)))
        if isinstance(pattern, TupleType):
            return (isinstance(actual, TupleType) and len(pattern.elements) == len(actual.elements)
                    and all(self.match(a, b, template, bindings)
                            for a, b in zip(pattern.elements, actual.elements)))
        if isinstance(pattern, FixedArrayType):
            return (isinstance(actual, FixedArrayType) and pattern.length == actual.length
                    and self.match(pattern.element, actual.element, template, bindings))
        return pattern == actual

    # Obligations.

    def unsatisfied(self, parameters, arguments, extra=None):
        """The first declared obligation the arguments do not meet, or None."""
        markers = self.checker.standard_markers
        for parameter, argument in zip(parameters, arguments):
            if not markers.satisfies(markers.constraints.get(parameter, frozenset()), argument):
                return f'{argument}: standard marker bounds of {parameter}'
        bindings = dict(extra or {})
        bindings.update(zip(parameters, arguments))
        for parameter, argument in zip(parameters, arguments):
            for trait in sorted(self.traits.parameter_bounds.get(parameter, ()), key=str):
                required = substitute(trait, bindings)
                if not pending_integer(required) and not self.traits.proves(argument, required):
                    return f'{argument}: {required}'
        return self.unsatisfied_facts(parameters, arguments, bindings)

    def unsatisfied_facts(self, parameters, arguments, bindings):
        for parameter, argument in zip(parameters, arguments):
            items, fact_callable = self.facts(parameter)
            for fact in items:
                fact = self.substitute_item(fact, bindings)
                actual = partial(self.project(argument, fact.trait, fact.member))
                if actual != partial(fact.ty) and not pending_integer(fact.ty) and not pending_integer(fact.trait):
                    return f'<{argument} as {fact.trait}>::{fact.member} == {fact.ty}, found {actual}'
            if fact_callable is None:
                continue
            fact = self.substitute_callable(fact_callable, bindings)
            actual = self.callable_of(argument)
            if actual is not None and any(map(pending_integer, (*fact.inputs, fact.output))):
                continue
            if (actual is None or fact.kind not in CALLABLE_IMPLIES[actual.kind]
                    or tuple(map(partial, actual.inputs)) != tuple(map(partial, fact.inputs))
                    or partial(actual.output) != partial(fact.output)):
                return f'{argument}: {fact}'
        return None

    def propagate(self, parameters, bindings, token, declared):
        """Constrain a call's unknown arguments with its declared equalities:
        `I: Iterator<Item = T>` and `F: FnMut(A) -> B` determine T and B.
        `declared` maps a trait signature's own parameters for this owner."""
        from .semantics import unify
        known = dict(declared)
        known.update(bindings)
        for parameter in parameters:
            for trait in self.traits.call_bounds.get(parameter, self.traits.parameter_bounds.get(parameter, ())):
                self.determine(bindings[parameter], substitute(trait, known), token)
            argument = partial(bindings[parameter])
            if pending_integer(argument):
                continue
            items, fact = self.facts(parameter)
            for item in items:
                item = self.substitute_item(item, known)
                found = self.project(argument, item.trait, item.member)
                try:
                    unify(item.ty, found, token)
                except RustError:
                    raise token.error(f'`{argument}: {trait_name(item.trait)}<{item.member} = {partial(item.ty)}>` is not '
                                      f'satisfied: `{item.member}` is `{partial(found)}` (rustc E0271)') from None
            actual = self.callable_of(argument) if fact is not None else None
            if actual is not None and len(actual.inputs) == len(fact.inputs):
                fact = self.substitute_callable(fact, known)
                for expected, found in zip(fact.inputs + (fact.output,), actual.inputs + (actual.output,)):
                    unify(expected, found, token)

    def determine(self, owner, trait, token):
        """Take the unknowns of `owner: trait` from the only declared bound or
        implementation that can meet it, if there is exactly one."""
        from .semantics import InferredType, unify
        owner, trait = partial(owner), partial(trait)
        if isinstance(owner, InferredType) or not pending_integer(owner) and not pending_integer(trait):
            return
        wanted = TupleType((owner, *trait_arguments(trait)))
        found = []
        if isinstance(owner, TypeParameter):
            found = [TupleType((owner, *trait_arguments(bound)))
                     for bound in self.traits.parameter_bounds.get(owner, ()) if trait_name(bound) == trait_name(trait)]
        for template in self.by_implementation.values() if not found else ():
            if self.possible_header(template, wanted, trait, token):
                found.append(self.header(template, {parameter: InferredType(token) for parameter in template.parameters}))
        if len(found) == 1:
            unify(found[0], wanted, token)

    def possible_header(self, template, wanted, trait, token):
        """Whether an implementation's header fits a partly known obligation."""
        from .semantics import InferredType, unify
        if trait_name(template.trait) != trait_name(trait):
            return False
        environment = {parameter: InferredType(token) for parameter in template.parameters}
        try:
            unify(self.header(template, environment), self.renew(wanted, lambda: InferredType(token)), token)
        except RustError:
            return False
        return True

    # Declarations.

    def register(self, template):
        self.by_implementation[id(template.implementation)] = template
        if template.parameters:
            self.templates.setdefault(trait_name(template.trait), []).append(template)

    def arguments(self, implementation, owner, token):
        """Type arguments with which a selected implementation applies."""
        template = self.by_implementation[id(implementation)]
        return self.match_template(template, partial(owner), None, token) if template.parameters else ()

    def forget(self, parameter):
        """Start a parameter's declaration with no bound at all."""
        self.traits.parameter_bounds[parameter] = frozenset()
        self.checker.standard_markers.constraints[parameter] = frozenset()
        self.items[parameter] = ()
        self.callables.pop(parameter, None)

    def inherit(self, sources, parameters):
        """Give a method's copies of its impl's parameters the impl's bounds."""
        bindings = dict(zip(sources, parameters))
        bounds, markers = self.traits.parameter_bounds, self.checker.standard_markers.constraints
        # Trait names first: a trait argument may project through any of them.
        for source, parameter in bindings.items():
            markers[parameter] = markers[source]
            bounds[parameter] = frozenset(trait for trait in bounds[source] if not isinstance(trait, TypeApplication))
        for source, parameter in bindings.items():
            bounds[parameter] = frozenset(substitute(trait, bindings) for trait in bounds[source])
        for source, parameter in bindings.items():
            self.items[parameter] = tuple(self.substitute_item(fact, bindings) for fact in self.items.get(source, ()))
            fact = self.callables.get(source)
            if fact is not None:
                self.callables[parameter] = self.substitute_callable(fact, bindings)

    def require_weaker_facts(self, required_parameters, parameters, bindings, token):
        """An implementation method may assume no equality or call signature
        its trait does not declare (rustc E0276); calls keep the trait's."""
        for required, parameter in zip(required_parameters, parameters):
            items = tuple(self.substitute_item(fact, bindings) for fact in self.items.get(required, ()))
            callable_fact = self.callables.get(required)
            if callable_fact is not None:
                callable_fact = self.substitute_callable(callable_fact, bindings)
            own = self.callables.get(parameter)
            if not set(self.items.get(parameter, ())) <= set(items) or own is not None and own != callable_fact:
                raise token.error('trait implementation method bounds are stricter than the trait contract (rustc E0276)')
            self.call_facts[parameter] = items, callable_fact

    def facts(self, parameter):
        """The equalities and call signature a call must establish."""
        if parameter in self.call_facts:
            return self.call_facts[parameter]
        return self.items.get(parameter, ()), self.callables.get(parameter)

    def require_constrained(self, template, token):
        """rustc E0207: every implementation parameter must be determined by
        the trait reference, the self type, or an associated type of them."""
        known = set()

        def add(ty):
            pending = [ty]
            while pending:
                item = pending.pop()
                if isinstance(item, ProjectedParameter):
                    continue  # a projection does not determine its base
                if isinstance(item, TypeParameter):
                    known.add(item)
                pending.extend(children(item))

        def determined(ty):
            pending = [ty]
            while pending:
                item = pending.pop()
                if isinstance(item, TypeParameter) and not isinstance(item, ProjectedParameter) and item not in known:
                    return False
                pending.extend(children(item))
            return True

        add(template.owner)
        add(template.trait)
        count = -1
        while count != len(known):
            count = len(known)
            for parameter in template.parameters:
                if parameter not in known:
                    continue
                for fact in self.items.get(parameter, ()):
                    if determined(fact.trait):
                        add(fact.ty)
                fact = self.callables.get(parameter)
                if fact is not None and all(determined(ty) for ty in fact.inputs):
                    add(fact.output)
        for parameter in template.parameters:
            if parameter not in known:
                raise token.error(f'the type parameter `{parameter}` is not constrained by the impl trait, self '
                                  'type, or predicates (rustc E0207)')

    def require_orphan_rule(self, template, token):
        """rustc E0117/E0210: a trait of another crate needs a local type,
        which no uncovered type parameter may precede."""
        if self.traits.local_trait(template.trait):
            return
        for ty in (template.owner, *trait_arguments(template.trait)):
            if self.local_type(ty):
                return
            while isinstance(ty, SharedReference):
                ty = ty.referent  # references are fundamental
            if isinstance(ty, TypeParameter):
                raise token.error(f'type parameter `{ty}` must be used as an argument to some local type to '
                                  'implement a trait of another crate (rustc E0210)')
        raise token.error('only traits defined in the current crate can be implemented for types defined '
                          'outside of the crate (rustc E0117)')

    def check_overlap(self, templates):
        """rustc E0119, over every pair of implementations of one trait."""
        groups = {}
        for template in templates:
            group = groups.setdefault(trait_name(template.trait), [])
            for earlier in group:
                if (template.parameters or earlier.parameters) and self.overlap(earlier, template):
                    raise template.implementation.token.error(
                        f'conflicting implementations of trait `{template.trait}` for type `{template.owner}` '
                        '(rustc E0119)')
            group.append(template)

    def header(self, template, environment):
        """The self type and trait arguments, with unknowns for parameters.
        A projection may reduce to any type, so it is an unknown too."""
        from .semantics import InferredType

        def freshen(ty):
            if isinstance(ty, ProjectedParameter):
                return InferredType(template.implementation.token)
            if isinstance(ty, TypeParameter):
                return environment.get(ty, ty)
            if isinstance(ty, SharedReference):
                return SharedReference(freshen(ty.referent), ty.mutable)
            if isinstance(ty, TypeApplication):
                return TypeApplication(ty.name, tuple(map(freshen, ty.arguments)))
            if isinstance(ty, TupleType):
                return TupleType(tuple(map(freshen, ty.elements)))
            if isinstance(ty, FixedArrayType):
                return FixedArrayType(freshen(ty.element), ty.length)
            return ty

        return TupleType((freshen(template.owner), *map(freshen, trait_arguments(template.trait))))

    def overlap(self, left, right):
        from .semantics import InferredType, unify
        token = right.implementation.token
        environments = [{parameter: InferredType(token) for parameter in template.parameters}
                        for template in (left, right)]

        try:
            unify(self.header(left, environments[0]), self.header(right, environments[1]), token)
        except RustError:
            return False
        # A shared instance must also meet both sets of bounds. An unmet bound
        # separates the implementations only where no other crate may add the
        # missing one: the trait or the type must belong to this crate.
        markers = self.checker.standard_markers
        for environment in environments:
            for parameter, unknown in environment.items():
                ty = partial(unknown)
                if isinstance(ty, InferredType):
                    continue  # Any type at all.
                local = self.local_type(ty)
                if local and (not markers.satisfies(markers.constraints[parameter], self.permissive(ty))
                              or parameter in self.callables):
                    return False
                for trait in self.traits.parameter_bounds.get(parameter, ()):
                    required = partial(substitute(trait, environment))
                    if (local or self.traits.local_trait(required)) and not self.may_implement(ty, required, token):
                        return False
        return True

    def permissive(self, ty):
        """A partly known type with its unknown parts as Copy as can be."""
        return ty if not pending_integer(ty) else self.renew(ty, lambda: 'u64')

    def renew(self, ty, fresh):
        """A copy of a type with each of its unknown parts replaced."""
        ty = partial(ty)
        if isinstance(ty, SharedReference):
            return SharedReference(self.renew(ty.referent, fresh), ty.mutable)
        if isinstance(ty, TypeApplication):
            return TypeApplication(ty.name, tuple(self.renew(item, fresh) for item in ty.arguments))
        if isinstance(ty, TupleType):
            return TupleType(tuple(self.renew(item, fresh) for item in ty.elements))
        if isinstance(ty, FixedArrayType):
            return FixedArrayType(self.renew(ty.element, fresh), ty.length)
        return fresh() if pending_integer(ty) else ty

    def may_implement(self, ty, trait, token):
        """Whether some type of this partly known shape implements a trait.
        Only the shapes of the implementations decide it: nested obligations
        of an unknown part count as possible."""
        if not pending_integer(ty) and not pending_integer(trait):
            return self.traits.proves(ty, trait)
        wanted = TupleType((ty, *trait_arguments(trait)))
        return any(self.possible_header(template, wanted, trait, token) for template in self.by_implementation.values())

    def local_type(self, ty):
        """Whether the orphan rule lets this crate implement any trait for ty."""
        from .standard_enums import STANDARD_ENUM_IDS
        while isinstance(ty, SharedReference):
            ty = ty.referent  # references are fundamental
        name = ty.name if isinstance(ty, TypeApplication) else ty
        return (isinstance(name, str) and name in self.checker.generics.definitions
                and name not in STANDARD_ENUM_IDS)
