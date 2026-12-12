"""Nominal method lookup with ordered concrete static trait candidates.

Impl parameters are matched against an already-known nominal owner. Its type
arguments may remain inference variables only when they cannot affect lookup.
Bodies use the same abstract checker and shared function instance worklist as
free functions. Method parameters are inferred later by the ordinary call
checker; lookup must not prematurely materialize an owner-only instance.
"""
from dataclasses import replace

from .generics import PRIMITIVES
from .syntax import Enumeration
from .types import SharedReference, TypeApplication, TypeParameter


class InherentMethods:
    def __init__(self, checker, implementations):
        self.checker = checker
        self.implementations = implementations
        self.declarations = {}
        self.parameters = {}

    def prepare(self):
        for implementation in self.implementations:
            if implementation.trait is not None:
                continue
            if implementation.module is not None:
                self.checker.current_module = implementation.module
            owner = implementation.owner
            name = owner.name if isinstance(owner, TypeApplication) else owner
            from .standard_enums import STANDARD_ENUM_IDS
            definition = self.checker.generics.definitions.get(name)
            if definition is None or name in STANDARD_ENUM_IDS:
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
            local = self.checker.traits
            markers = self.checker.standard_markers
            marker_bounds = local.prepare_function_bounds(implementation, scope)
            markers.prepare(replace(implementation, parameter_bounds=marker_bounds,
                                    where_predicates=()), scope)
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

    def inherit_contract(self, function, scope):
        implementation = function.implementation
        if implementation is None or implementation.trait is not None:
            return
        local = self.checker.traits.parameter_bounds
        markers = self.checker.standard_markers.constraints
        for parameter in self.parameters[implementation]:
            target = scope[parameter.name]
            local[target] = local[target] | local[parameter]
            markers[target] = markers[target] | markers[parameter]

    def owner_arguments(self, implementation, owner):
        if not implementation.type_parameters:
            return ()
        bindings = dict(zip(implementation.owner.arguments, owner.arguments))
        return tuple(bindings[p.text] for p in implementation.type_parameters)

    def applicable(self, function, owner):
        implementation = function.implementation
        local, markers = self.checker.traits, self.checker.standard_markers
        arguments = self.owner_arguments(implementation, owner)
        return all(markers.satisfies(markers.constraints[parameter], argument)
                   and all(local.proves(argument, trait) for trait in local.parameter_bounds[parameter])
                   for parameter, argument in zip(self.parameters[implementation], arguments))

    def check_inferred_receiver(self, owner, name, token):
        """Admit unresolved arguments, never an unresolved nominal identity.

        A bounded or competing trait candidate can change which receiver wins
        after inference. Leave those cases at the existing capability boundary
        rather than guessing from a default integer or retrying a failed call.
        """
        from .standard_markers import SIZED

        if isinstance(owner, TypeApplication):
            inherent = self.declarations.get((owner.name, name))
            local, markers = self.checker.traits, self.checker.standard_markers
            if inherent is not None and inherent.receiver:
                parameters = self.parameters[inherent.implementation]
                unconditional = all(not local.parameter_bounds[parameter]
                                    and markers.constraints[parameter] <= {SIZED}
                                    for parameter in parameters)
                competing = any(isinstance(target, TypeApplication)
                                and target.name == owner.name and name in members
                                for (_, target), members in local.impls.items())
                if unconditional and not competing:
                    return
        raise token.error('method selection on an unresolved inferred receiver requires later constraint solving, which is not implemented')

    def lookup(self, owner, name, token, *, receiver=False):
        through_reference = isinstance(owner, SharedReference)
        reference_mutable = owner.mutable if through_reference else None
        if through_reference:
            owner = owner.referent
        # Typed receivers are canonical, source-qualified owners are lexical.
        if not receiver:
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
            owner = self.checker.generics.normalize(owner, token)
        else:
            from .call_inference import pending_integer
            if pending_integer(owner):
                self.check_inferred_receiver(owner, name, token)
        # Looking up an associated item does not allocate its receiver. An
        # abstract default body may refer to a genuinely unsized trait Self;
        # signature/call checking still owns all by-value storage obligations.
        self.checker.valid_type(owner, token, require_sized=False)
        base = owner.name if isinstance(owner, TypeApplication) else owner
        inherent = self.declarations.get((base, name))
        unavailable = inherent is not None and not self.applicable(inherent, owner)
        if unavailable:
            # Only enclosing impl predicates affect candidate availability.
            # Method where/suffix predicates remain post-selection checks.
            inherent = None
        traits = self.checker.traits.candidates(owner, name)
        resolution = self.checker.module_resolution
        if resolution is not None and not isinstance(owner, TypeParameter):
            # Method syntax sees only traits in scope (a type parameter's
            # bounds bring theirs): rustc E0599 names the missing import.
            def trait_of(candidate):
                if candidate.implementation is not None:
                    return candidate.implementation.trait
                return candidate.bound_trait[0] if candidate.bound_trait else None
            hidden = [f for f in traits if not resolution.trait_in_scope(trait_of(f), self.checker.current_module)]
            traits = [f for f in traits if f not in hidden]
            if hidden and not traits and inherent is None:
                raise token.error(f"no method named `{name}` in scope: items from traits can only be used if "
                                  f"the trait is in scope; import `{trait_of(hidden[0])}` (rustc E0599)")
        function = None
        if receiver:
            # The admitted receiver graph has one nominal value and at most
            # one reference layer. Rust inserts &T/&mut T at EACH deref step;
            # unsupported nested-reference candidates cannot match a signature.
            # Search inherent then visible traits at each candidate, not all
            # inherent receiver kinds before all trait receiver kinds.
            order = ([None, False, True] if not through_reference else
                     [reference_mutable, None, not reference_mutable])
            def receiver_kind(candidate):
                ty = candidate.params[0][1]
                return ty.mutable if isinstance(ty, SharedReference) else None
            for kind in order:
                if inherent is not None and inherent.receiver and receiver_kind(inherent) is kind:
                    function = inherent
                    break
                matches = [f for f in traits if f.receiver and receiver_kind(f) is kind]
                if len(matches) > 1:
                    raise token.error('ambiguous trait method; use an explicit qualified trait path (rustc E0034)')
                if matches:
                    function = matches[0]
                    break
            if function is None:
                if inherent is not None or traits:
                    raise token.error('associated function has no self receiver; use its qualified type path')
                if unavailable:
                    raise token.error('unsatisfied inherent impl bounds (rustc E0599)')
                raise token.error('unknown inherent or concrete trait method (rustc E0599)')
        elif inherent is not None:
            function = inherent
        elif len(traits) > 1:
            raise token.error('ambiguous trait associated method; use an explicit qualified trait path')
        elif traits:
            function = traits[0]
        else:
            if unavailable:
                raise token.error('unsatisfied inherent impl bounds (rustc E0599)')
            return None
        resolution = self.checker.module_resolution
        if (resolution is not None and function.implementation.trait is None
                and not resolution.method_visible(function, self.checker.current_module)):
            kind = 'method' if function.receiver else 'associated function'
            raise token.error(f"{kind} `{function.token.text}` is private (rustc E0624)")
        # Resolution is complete. Do not retry another candidate because this
        # selected receiver fails mutability, move or lifetime requirements.
        if receiver and through_reference and not isinstance(function.params[0][1], SharedReference):
            raise token.error('cannot move a value receiver out of a shared reference; general autoderef is not implemented')
        arguments = self.owner_arguments(function.implementation, owner)
        return function, arguments
