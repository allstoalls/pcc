"""Nominal method lookup with ordered static trait candidates.

Impl parameters are matched against an already-known nominal owner. Its type
arguments may remain inference variables only when they cannot affect lookup.
Bodies use the same abstract checker and shared function instance worklist as
free functions. Method parameters are inferred later by the ordinary call
checker; lookup must not prematurely materialize an owner-only instance.
"""
from .generics import PRIMITIVES
from .syntax import Enumeration
from .types import SharedReference, TypeApplication, TypeParameter


class InherentMethods:
    def __init__(self, checker, implementations):
        self.checker = checker
        self.implementations = implementations
        self.standard_implementations = []  # core_library.py's, for Option and Result
        self.declarations = {}
        self.parameters = {}

    def prepare(self):
        from .core_library import standard_methods
        functions, self.standard_implementations = standard_methods(self.checker)
        self.checker.functions.extend(functions)
        for implementation in [*self.implementations, *self.standard_implementations]:
            if implementation.trait is not None:
                continue
            if implementation.module is not None:
                self.checker.current_module = implementation.module
            owner = implementation.owner
            name = owner.name if isinstance(owner, TypeApplication) else owner
            from .standard_enums import STANDARD_ENUM_IDS
            definition = self.checker.generics.definitions.get(name)
            owned = any(implementation is item for item in self.standard_implementations)
            if definition is None or name in STANDARD_ENUM_IDS and not owned:
                raise implementation.token.error('inherent impl requires a local nominal struct or enum')
            names = [p.text for p in implementation.type_parameters]
            if len(names) != len(set(names)):
                raise implementation.token.error('duplicate impl generic parameter')
            if any(name in PRIMITIVES for name in names):
                raise implementation.token.error('impl parameters shadowing primitive names are not implemented')
            if definition.type_parameters:
                if not isinstance(owner, TypeApplication) or len(owner.arguments) != len(definition.type_parameters):
                    raise implementation.token.error('generic impl owner requires complete type arguments')
                # Each parameter is constrained exactly once by this nominal
                # owner. Permutations are legal; specializations/overlap are a
                # separate coherence obligation, not guessed from call sites.
                if (any(not isinstance(arg, str) for arg in owner.arguments)
                        or len(owner.arguments) != len(names)
                        or set(owner.arguments) != set(names)):
                    raise implementation.token.error('specialized, repeated or unconstrained impl parameters require coherence checking, which is not implemented')
            elif isinstance(owner, TypeApplication) and owner.arguments or names:
                raise implementation.token.error('nongeneric impl owner cannot have generic arguments or unconstrained parameters')
            token = implementation.token
            identity = f'inherent impl {token.source_path or "<input>"}:{token.line}:{token.column}'
            scope = {p.text: TypeParameter(identity, i, p.text)
                     for i, p in enumerate(implementation.type_parameters)}
            # Resolve in the impl's lexical scope, before any method suffix
            # can shadow a trait spelling. Even an empty impl must be checked.
            self.checker.traits.prepare_function_bounds(implementation, scope)
            self.parameters[implementation] = tuple(scope.values())
            self.checker.generics.normalize_owner(implementation, token, scope)
        for function in self.checker.functions:
            if function.implementation is None or function.implementation.trait is not None:
                continue
            owner = function.implementation.owner
            name = owner.name if isinstance(owner, TypeApplication) else owner
            key = name, function.token.text
            if key in self.declarations:
                raise function.token.error('duplicate inherent associated function or method')
            definition = self.checker.generics.definitions[name]
            if hasattr(definition, 'variants') and any(t.text == function.token.text for t, _ in definition.variants):
                raise function.token.error('associated names colliding with enum variants are not implemented')
            self.declarations[key] = function

    def owner_arguments(self, implementation, owner):
        if not implementation.type_parameters:
            return ()
        bindings = dict(zip(implementation.owner.arguments, owner.arguments))
        return tuple(bindings[p.text] for p in implementation.type_parameters)

    def applicable(self, function, owner):
        implementation = function.implementation
        arguments = self.owner_arguments(implementation, owner)
        return self.checker.traits.solver.unsatisfied(self.parameters[implementation], arguments) is None

    def check_inferred_receiver(self, owner, name, token):
        """Admit unresolved arguments, never an unresolved nominal identity.

        A bounded or competing trait candidate can change which receiver wins
        after inference. Leave those cases at the existing capability boundary
        rather than guessing from a default integer or retrying a failed call.
        """
        from .standard_markers import SIZED

        local, markers = self.checker.traits, self.checker.standard_markers
        if isinstance(owner, TypeApplication):
            inherent = self.declarations.get((owner.name, name))
            if inherent is not None and inherent.receiver:
                parameters = self.parameters[inherent.implementation]
                unconditional = all(not local.parameter_bounds[parameter]
                                    and markers.constraints[parameter] <= {SIZED}
                                    for parameter in parameters)
                competing = any(isinstance(target, TypeApplication)
                                and target.name == owner.name and name in members
                                for (_, target), members in local.impls.items())
                if unconditional and not competing and not local.solver.possible(owner, name):
                    return
            if inherent is None and local.solver.sole_general_template(owner, name):
                return  # Whatever the arguments become, only it can apply.
        raise token.error('method selection on an unresolved inferred receiver requires later constraint solving, which is not implemented')

    def lookup(self, owner, name, token, *, receiver=False):
        """(function, implementation arguments) for a method or path call, or
        None when a path names no associated function."""
        if receiver:
            return self.probe(owner, name, token)
        # Enum variants own this value-namespace spelling even when their
        # explicit type slots are not solved yet. Constructor checking
        # validates those slots; associated methods retain their gate.
        base = owner.name if isinstance(owner, TypeApplication) else owner
        base = self.checker.type_scope.get(base, base)
        base = base.name if isinstance(base, TypeApplication) else base
        if isinstance(base, str):
            base = self.checker.generics.canonical_name(base, token)
        enum = self.checker.generics.definitions.get(base)
        if isinstance(enum, Enumeration) and name in enum.discriminants:
            return None
        if isinstance(base, str) and base in self.checker.traits.traits and enum is None:
            raise token.error(f"calling `{base}::{name}(..)` needs Self inferred from the arguments, which is not "
                              f"implemented; write `<Type as {base}>::{name}(..)`")
        # Source-qualified owners are lexical; typed receivers are canonical.
        owner = self.checker.generics.normalize(owner, token)
        # Looking up an associated item does not allocate its receiver. An
        # abstract default body may refer to a genuinely unsized trait Self;
        # signature/call checking still owns all by-value storage obligations.
        self.checker.valid_type(owner, token, require_sized=False)
        inherent, unavailable = self.inherent(owner, name)
        bounded, implemented = self.checker.traits.candidates(owner, name)
        implemented, hidden = self.in_scope(implemented)
        found = [inherent] if inherent is not None else bounded or implemented
        if not found:
            self.require_scope(hidden, name, token)
            if unavailable:
                raise token.error('unsatisfied inherent impl bounds (rustc E0599)')
            return None
        self.require_one(found, owner, name, token)
        return self.selected(found[0], owner, token)

    def inherent(self, owner, name):
        """(function, unavailable): the inherent item its impl's bounds admit.
        Method where/suffix predicates remain post-selection checks."""
        base = owner.name if isinstance(owner, TypeApplication) else owner
        function = self.declarations.get((base, name))
        if function is not None and not self.applicable(function, owner):
            return None, True
        return function, False

    def in_scope(self, candidates):
        """Split trait implementations' functions by whether the calling
        module sees the trait. A type parameter's bounds bring theirs."""
        from .trait_solver import trait_name
        resolution = self.checker.module_resolution
        if resolution is None:
            return candidates, []
        visible = [function for function in candidates if resolution.trait_in_scope(
            trait_name(function.implementation.trait), self.checker.current_module)]
        return visible, [function for function in candidates if function not in visible]

    def require_scope(self, hidden, name, token):
        if hidden:
            raise token.error(f"no method named `{name}` in scope: items from traits can only be used if "
                              f"the trait is in scope; import `{hidden[0].implementation.trait}` (rustc E0599)")

    @staticmethod
    def require_one(found, owner, name, token):
        from .trait_solver import trait_name
        if len(found) < 2:
            return
        traits = {trait_name(function.bound_trait[0] if function.bound_trait is not None else function.implementation.trait)
                  for function in found}
        if len(traits) == 1 and None not in traits:
            trait, = traits
            raise token.error(f'several `{trait}<..>` implementations have `{name}`, and choosing one by the call\'s '
                              f'operands is not implemented; write `<{owner} as {trait}<..>>::{name}(..)`')
        raise token.error('ambiguous trait method; use an explicit qualified trait path (rustc E0034)')

    def selected(self, function, owner, token):
        resolution = self.checker.module_resolution
        if (resolution is not None and function.implementation.trait is None
                and function.implementation.module is not None  # None: core's own public methods
                and not resolution.method_visible(function, self.checker.current_module)):
            kind = 'method' if function.receiver else 'associated function'
            raise token.error(f"{kind} `{function.token.text}` is private (rustc E0624)")
        if function.implementation.trait is None:
            return function, self.owner_arguments(function.implementation, owner)
        if function.bound_trait is not None:
            return function, ()
        return function, self.checker.traits.solver.arguments(function.implementation, owner, token)

    def probe(self, receiver, name, token):
        """The method `receiver.name(..)` calls (expressions/method-call-expr.html).

        For each dereference step T of the receiver, methods taking T, &T and
        &mut T are tried in that order. At one step an inherent method, or one
        a type parameter's bound declares, comes before other trait methods.
        """
        from .call_inference import partial, pending_integer
        receiver = partial(receiver)
        base = receiver
        while isinstance(base, SharedReference):
            base = base.referent
        if pending_integer(base):
            self.check_inferred_receiver(base, name, token)
        self.checker.valid_type(base, token, require_sized=False)
        step, hidden, unavailable, associated = receiver, [], False, False
        while True:
            for adjusted in (step, SharedReference(step), SharedReference(step, True)):
                owners = [(adjusted, None)]
                if isinstance(adjusted, SharedReference):
                    owners.append((adjusted.referent, adjusted.mutable))
                first, second = [], []
                for owner, kind in owners:
                    function, blocked = self.inherent(owner, name)
                    unavailable = unavailable or blocked
                    if function is not None and function.receiver and self.receiver_kind(function) is kind:
                        first.append((function, owner))
                    associated = associated or function is not None and not function.receiver
                    if function is None or not function.receiver:
                        bounded, implemented = self.checker.traits.candidates(owner, name, kind)
                        implemented, unseen = self.in_scope(implemented)
                        hidden.extend(unseen)
                        first.extend((item, owner) for item in bounded)
                        second.extend((item, owner) for item in implemented)
                    else:
                        _, implemented = self.checker.traits.candidates(owner, name, kind)
                        implemented, _ = self.in_scope(implemented)
                        second.extend((item, owner) for item in implemented)
                found = first or second
                self.require_one([function for function, _ in found], base, name, token)
                if found:
                    # Selection is complete. Do not retry another candidate
                    # because this receiver fails mutability, move or lifetime
                    # requirements.
                    return self.selected(*found[0], token)
            if not isinstance(step, SharedReference):
                break
            step = step.referent
        self.require_scope(hidden, name, token)
        if associated or self.checker.traits.has_associated(base, name):
            raise token.error('associated function has no self receiver; use its qualified type path')
        if unavailable:
            raise token.error('unsatisfied inherent impl bounds (rustc E0599)')
        self.checker.traits.require_standard_item(base, name, token)
        raise token.error('unknown inherent or concrete trait method (rustc E0599)')

    @staticmethod
    def receiver_kind(function):
        """None for `self`, else whether `&self` is `&mut self`."""
        ty = function.params[0][1]
        return ty.mutable if isinstance(ty, SharedReference) else None
