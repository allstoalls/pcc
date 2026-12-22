"""Abstractly checked Rust generic functions, with shared instance scheduling.

A body is checked once using declaration-bound type parameters and their finite
standard marker obligations before
any concrete body is materialized. Concrete substitution is not a substitute
for that obligation. Explicit or argument-constrained type arguments feed the
same scheduler; arbitrary trait bounds, lifetimes and
foreign generic ABI remain gates.
"""
from copy import deepcopy
from dataclasses import replace

from pcc.support.instantiation import InstanceRegistry
from .generics import PRIMITIVES, bounded_type, children, substitute
from .moves import MoveChecker
from .trait_solver import trait_arguments, trait_name
from .types import ClosureType, FixedArrayType, SharedReference, TupleType, TypeApplication, TypeParameter

MAX_FUNCTION_INSTANCES = 128


def type_code(ty):
    """Private deterministic identity spelling, never a host object address."""
    if isinstance(ty, FixedArrayType):
        return ['array', ty.length, type_code(ty.element)]
    if isinstance(ty, TupleType):
        return ['tuple', [type_code(item) for item in ty.elements]]
    if isinstance(ty, TypeApplication):
        return ['data', ty.name, [type_code(item) for item in ty.arguments]]
    if isinstance(ty, SharedReference):
        return ['reference', ty.mutable, type_code(ty.referent)]
    if isinstance(ty, ClosureType):
        return ['closure', ty.identity]
    if isinstance(ty, TypeParameter):
        raise AssertionError('non-concrete value type reached function symbol encoding')
    return ['name', ty]


class GenericFunctions:
    def __init__(self, checker):
        self.checker = checker
        self.parameters = {}
        self.raw_bodies = {}
        self.bound_calls = {}
        self.instances = InstanceRegistry()

    def prepare(self, function):
        scope = {}
        for index, parameter in enumerate(function.type_parameters):
            if parameter.text in scope:
                raise parameter.error('duplicate generic parameter')
            if parameter.text in PRIMITIVES:
                raise parameter.error('generic parameters shadowing primitive names are not implemented')
            scope[parameter.text] = TypeParameter('function ' + function.declaration_name,
                                                  index, parameter.text)
        traits, own = self.checker.traits, dict(scope)
        implementation = function.implementation
        # The impl's contract is known before Self and Self::Item are, and
        # those before the function's own bounds, which may mention them.
        inherited = tuple(scope.values())[:function.owner_parameter_count]
        for parameter in scope.values():
            traits.solver.forget(parameter)
        if implementation is not None:
            traits.solver.inherit(self.owner_parameters(implementation), inherited)
            scope.update(self.owner_scope(function, inherited))
        traits.prepare_function_bounds(function, own, scope, inherited=inherited)
        self.bound_calls[function.declaration_name] = {}
        self.parameters[function.declaration_name] = tuple(own.values())
        if function.type_parameters:
            self.raw_bodies[function.declaration_name] = deepcopy(function.body)
        return scope

    def owner_parameters(self, implementation):
        """The parameters an implementation's own bounds were declared on."""
        if implementation.trait is None:
            return self.checker.methods.parameters[implementation]
        return self.checker.traits.solver.by_implementation[id(implementation)].parameters

    def owner_scope(self, function, arguments):
        """Self, and Self::Item in a trait implementation, for the
        implementation's own type arguments (its leading parameters)."""
        implementation = function.implementation
        if implementation is None:
            return {}
        if implementation.trait is None:
            written = {parameter.text: argument for parameter, argument in
                       zip(implementation.type_parameters, arguments)}
            return {'Self': self.checker.generics.normalize_owner(implementation, function.token, written)}
        traits = self.checker.traits
        template = traits.solver.by_implementation[id(implementation)]
        bindings = template.bindings(arguments)
        owner, trait = substitute(template.owner, bindings), substitute(template.trait, bindings)
        # A default body names the parameters of its own trait instead.
        declared = traits.trait_parameters[trait_name(trait)] if function.default_source is not None else ()
        return {**{parameter.name: argument for parameter, argument in zip(declared, trait_arguments(trait))},
                'Self': owner, **traits.associated.scope(trait, owner)}

    def scope(self, function, arguments=None):
        parameters = self.parameters[function.declaration_name]
        arguments = parameters if arguments is None else arguments
        scope = {parameter.name: value for parameter, value in zip(parameters, arguments)}
        scope.update(self.owner_scope(function, arguments))
        return scope

    def select(self, function, arguments, token, *, normalized=False):
        if function.bound_trait is not None and not self.checker.abstract_function:
            raise token.error('abstract trait selection requires its concrete implementation before materialization')
        if arguments is None:
            if function.type_parameters:
                raise token.error('generic function requires explicit type arguments; argument inference is not implemented')
            return function
        if not function.type_parameters:
            raise token.error('type arguments supplied to a nongeneric function')
        if len(arguments) != len(function.type_parameters):
            raise token.error('generic function argument count mismatch')
        # Explicit source paths need lexical resolution; inferred values and
        # fixed impl arguments already carry their type identity. Resolving a
        # nominal name twice could capture a shadowing method type parameter.
        arguments = (tuple(arguments) if normalized else
                     tuple(self.checker.generics.normalize(ty, token) for ty in arguments))
        bounded_type(TupleType(arguments), token)
        for argument in arguments:
            pending = [argument]
            while pending:
                ty = pending.pop()
                if isinstance(ty, SharedReference) and not self.checker.externally_checked:
                    raise token.error('generic function reference arguments require lifetime/escape analysis, which is not implemented')
                pending.extend(children(ty))
            self.checker.valid_type(argument, token, allow_reference=self.checker.externally_checked,
                                    require_sized=False)
        self.checker.standard_markers.check_call(self.parameters[function.declaration_name], arguments, token)
        self.checker.traits.check_function_call(self.parameters[function.declaration_name], arguments, token,
                                                self.checker.traits.signature_bindings(function))
        bindings = dict(zip(self.parameters[function.declaration_name], arguments))
        params = [(name, substitute(ty, bindings), mutable) for name, ty, mutable in function.params]
        result = substitute(function.result, bindings)
        if self.checker.abstract_function:
            # Abstract calls check the substituted signature but do not enqueue
            # code, even when their arguments happen to be fully concrete.
            return replace(function, params=params, result=result, body=None,
                           type_parameters=(), instance_arguments=arguments)
        key = (id(function), arguments)
        entry = self.instances.get(key)
        if entry is not None:
            return entry.value
        if len(self.instances) >= MAX_FUNCTION_INSTANCES:
            raise token.error('generic function instances exceed implementation limit (128)')
        import json
        encoded = json.dumps([function.declaration_name, [type_code(ty) for ty in arguments]],
                             ensure_ascii=True, separators=(',', ':')).encode('ascii').hex()
        instance = replace(function, params=params, result=result,
                           body=deepcopy(self.raw_bodies[function.declaration_name]),
                           type_parameters=(), instance_arguments=arguments,
                           instance_name='__pcc_rust_instance_' + encoded)
        self.checker.valid_type(result, token, allow_reference=False)
        for name, ty, _ in params:
            self.checker.valid_type(ty, name)
        return self.instances.request(key, instance, token).value

    def remember_bound_call(self, expression, function, arguments=()):
        """Pin the trait item an abstract body selected at one source call."""
        current = self.checker.current_function
        if function.bound_trait is None:
            from .call_inference import pending_integer
            if not any(pending_integer(argument) for argument in arguments):
                self.remember_implementation(expression, function, arguments)
            return  # Otherwise remembered when its arguments are inferred.
        if not self.checker.abstract_function or current is None or expression.source_call_id is None:
            raise expression.token.error('abstract trait dispatch has no stable source-call identity')
        trait, owner = function.bound_trait
        self.remember(expression, (trait, owner, function.token.text))

    def remember_implementation(self, expression, function, arguments):
        """An implementation selected for an abstract owner stays selected:
        an instance's concrete owner may have an inherent method, or another
        implementation, that lookup would now prefer."""
        implementation = function.implementation
        if (not self.checker.abstract_function or function.bound_trait is not None or implementation is None
                or implementation.trait is None or self.checker.current_function is None
                or expression.source_call_id is None):
            return
        template = self.checker.traits.solver.by_implementation[id(implementation)]
        bindings = template.bindings(arguments)
        self.remember(expression, (substitute(template.trait, bindings), substitute(template.owner, bindings),
                                   function.token.text))

    def remember(self, expression, selection):
        calls = self.bound_calls[self.checker.current_function.declaration_name]
        previous = calls.setdefault(expression.source_call_id, selection)
        if previous != selection:
            raise expression.token.error('inconsistent abstract trait selection at one source call')

    def replay_bound_call(self, expression, token):
        current = self.checker.current_function
        if current is None or self.checker.abstract_function and current.default_source is None:
            return None
        # Inherited generic defaults were already checked in their declaring
        # trait. Even their concrete-owner abstract replay must retain those
        # selected trait calls, rather than capturing an inherent method.
        selected = self.bound_calls.get(current.declaration_name, {}).get(expression.source_call_id)
        if selected is None:
            return None
        trait, owner, method = selected
        parameters = self.parameters[current.declaration_name]
        bindings = dict(zip(parameters, current.instance_arguments or ()))
        return self.checker.traits.qualified_canonical(substitute(owner, bindings), substitute(trait, bindings),
                                                       method, token)

    def materialize(self):
        def build(entry):
            function = entry.value
            self.checker.check_body(function, self.scope(function, function.instance_arguments))
            from .reference_admission import contains_references
            if not self.checker.externally_checked or not contains_references(function):
                MoveChecker(self.checker).check_function(function)
            return function
        # A body can request itself or another specialization. The shared
        # scheduler returns IN_PROGRESS placeholders, then completes FIFO work.
        self.checker.functions.extend(self.instances.drain(build))
