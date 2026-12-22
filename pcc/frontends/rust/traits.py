"""Static trait identities, implementations and their declared obligations.

Implementation selection, projection and coherence live in trait_solver.py.
There is no dynamic dispatch, lang items or second body checker here. Selected
implementation functions enter the ordinary method inference and shared
function-instantiation worklist.
"""
from dataclasses import replace

from .generics import PRIMITIVES, children, substitute
from .standard_markers import SIZED
from .trait_solver import CallableFact, ImplTemplate, ItemFact, TraitSolver, trait_arguments, trait_name
from .types import DynTrait, SharedReference, TypeApplication, TypeParameter, is_static_str


# What a lookup asks of a trait method's receiver, besides None (`self`),
# False (`&self`) and True (`&mut self`).
ANY_RECEIVER = 'any'
NO_RECEIVER = 'associated function'


class StaticTraits:
    def __init__(self, checker, declarations, implementations):
        self.checker = checker
        self.declarations = declarations
        self.implementations = implementations
        self.traits = {}
        self.impls = {}
        self.method_parameters = {}
        self.signatures = {}
        self.parameter_bounds = {}
        # An implementation may declare fewer obligations than its trait.
        # Calls must retain the required contract without granting those
        # extra assumptions to the implementation's abstract body.
        self.call_bounds = {}
        # Trait methods declared with `where Self: Sized`, by (trait, name).
        self.sized_self_methods = set()
        self.const_declarations = {}
        self.const_values = {}
        # Trait name -> its type parameters; trait Self -> trait name.
        self.trait_parameters = {}
        self.self_parameters = {}
        self.concrete_templates = {}
        self.standard_traits = {}
        # (subject, trait reference, token) of each bound written with trait
        # arguments, and whether every implementation is registered.
        self.written_references = []
        self.prepared = False
        self.solver = TraitSolver(self)
        from .associated_types import AssociatedTypes
        self.associated = AssociatedTypes(self)
        from .default_methods import DefaultMethods
        self.defaults = DefaultMethods(self)

    def literal_static_str(self, function, ty):
        if not is_static_str(ty) or any(item.text == 'str' for item in function.type_parameters):
            return False
        checker = self.checker
        previous = checker.current_module
        # The finite static-str exception must be primitive both in the
        # written method scope and the signature normalization scope. Never
        # widen the old lifetime gate for a user-defined type named str.
        if not checker.generics.primitive_str(function.token, {}):
            return False
        try:
            module = checker.function_module(function)
            if module is not None:
                checker.current_module = module
            return checker.generics.primitive_str(function.token, {})
        finally:
            checker.current_module = previous

    def restricted_signature(self, function):
        if function.lifetime_parameters:
            raise function.token.error('trait method lifetime parameters are not implemented')
        pending = [function.result] + [ty for _, ty, _ in function.params]
        while pending:
            ty = pending.pop()
            if isinstance(ty, DynTrait):
                raise function.token.error('trait objects in trait method signatures are not implemented')
            if isinstance(ty, SharedReference) and ty.lifetime and not self.literal_static_str(function, ty):
                raise function.token.error('explicit trait method reference lifetimes are not implemented')
            pending.extend(children(ty))

    def prepare(self):
        checker = self.checker
        from .core_library import standard_trait_declarations
        self.standard_traits = standard_trait_declarations(self)
        self.declarations = [*self.declarations, *self.standard_traits.values()]
        declarations = {}
        for trait in self.declarations:
            if trait.token.text in declarations:
                raise trait.token.error('duplicate or reserved trait type name')
            declarations[trait.token.text] = trait
        from .trait_hierarchy import TraitHierarchy
        def parent(identity, path, token):
            path = self.trait_path(path)
            if path not in declarations:
                raise token.error('supertraits require declared local traits; external/builtin trait loading is not implemented')
            if declarations[path].type_parameters:
                raise token.error(f'missing generics for trait `{path}` (rustc E0107)')
            return path
        self.hierarchy = TraitHierarchy(declarations, parent)
        # All trait names/members are identities before any signature bounds
        # are resolved: a method may mention its own or a later local trait.
        for trait in self.declarations:
            name = trait.token.text
            if name in self.traits or name in checker.generics.definitions or name in PRIMITIVES or name == 'Self':
                raise trait.token.error('duplicate or reserved trait type name')
            methods = {}
            for function in trait.methods:
                if function.token.text in methods:
                    raise function.token.error('duplicate trait associated item (rustc E0428)')
                methods[function.token.text] = function
            self.traits[name] = methods
            owner = 'trait ' + name
            own = {}
            for index, parameter in enumerate(trait.type_parameters, 1):
                if parameter.text in own or parameter.text in PRIMITIVES or parameter.text == 'Self':
                    raise parameter.error('duplicate or reserved trait type parameter (rustc E0403)')
                own[parameter.text] = TypeParameter(owner, index, parameter.text)
                checker.standard_markers.constraints[own[parameter.text]] = frozenset({SIZED})
                self.parameter_bounds[own[parameter.text]] = frozenset()
            self.trait_parameters[name] = tuple(own.values())
            self.self_parameters[TypeParameter(owner, 0, 'Self')] = name
        for parameter, name in self.self_parameters.items():
            self.parameter_bounds[parameter] = frozenset({self.identity_reference(name),
                                                          *self.hierarchy.ancestors[name]})
            checker.standard_markers.constraints[parameter] = frozenset()
        self.associated.declare()
        for trait in self.declarations:
            if trait.module is not None:
                checker.current_module = trait.module
            name = trait.token.text
            self.prepare_function_bounds(trait, {parameter.name: parameter for parameter in self.trait_parameters[name]},
                                         self.trait_scope(name))
            self.associated.prepare_bounds(trait)
        self.prepare_consts()
        for trait in self.declarations:
            name = trait.token.text
            for function in trait.methods:
                self.restricted_signature(function)
                if function.scope_module is not None:
                    checker.current_module = function.scope_module
                scope = self.trait_scope(name)
                for index, parameter in enumerate(function.type_parameters, 1):
                    if parameter.text in scope or parameter.text in PRIMITIVES:
                        raise parameter.error('duplicate or reserved trait method type parameter')
                    scope[parameter.text] = TypeParameter('trait ' + name + '::' + function.token.text, index, parameter.text)
                # Method parameters share the ordinary marker model. Trait
                # Self is intentionally NOT a method type parameter and must
                # not acquire the implicit Sized default from prepare().
                method_scope = {p.text: scope[p.text] for p in function.type_parameters}
                self.prepare_function_bounds(function, method_scope, scope)
                sized_self = self.self_sized(function, method_scope)
                if sized_self:
                    self.sized_self_methods.add((name, function.token.text))
                # Self has a layout here only if the method requires one; the
                # nested-type check below reports any other use of it.
                if sized_self:
                    checker.standard_markers.constraints[scope['Self']] = frozenset({SIZED})
                else:
                    checker.standard_markers.constraints.pop(scope['Self'], None)
                self.method_parameters[name, function.token.text] = tuple(method_scope.values())
                checker.type_scope, checker.abstract_function = scope, True
                # Unlike ordinary type parameters, trait Self is not implicitly
                # Sized. Direct Self / &Self signatures are admitted, but a
                # nested aggregate/application needs the Sized obligation that
                # only a `where Self: Sized` method declares.
                for raw in [function.result] + [ty for _, ty, _ in function.params]:
                    normalized = checker.generics.normalize(raw, function.token)
                    if normalized == scope['Self'] or (isinstance(normalized, SharedReference)
                                                        and normalized.referent == scope['Self']):
                        continue
                    pending = [normalized]
                    while pending:
                        item = pending.pop()
                        if item == scope['Self'] and not sized_self:
                            raise function.token.error('nested trait Self types require Sized/bound checking, which is not implemented')
                        pending.extend(children(item))
                parameter_names = set()
                for token, ty, mutable in function.params:
                    if token.text in parameter_names:
                        raise token.error('duplicate trait method parameter')
                    parameter_names.add(token.text)
                    if mutable and function.body is None:
                        raise token.error('patterns in required trait method declarations are not supported')
                    # Required methods have no body or by-value storage yet.
                    # A direct ?Sized projection/parameter is legal here; its
                    # concrete impl still passes ordinary Sized validation.
                    # Nested aggregate/application members keep their own
                    # Sized well-formedness checks in valid_type/normalize.
                    checker.valid_type(checker.generics.normalize(ty, token), token, require_sized=False)
                from .regions import supported_borrowed_sum, signature_regions
                result = checker.generics.normalize(function.result, function.token)
                borrowed_sum = supported_borrowed_sum(result, checker)
                checker.valid_type(result, function.token, require_sized=False,
                                   allow_reference=borrowed_sum or checker.externally_checked)
                signature = replace(function,
                    params=[(t, checker.generics.normalize(ty, t), mutable)
                            for t, ty, mutable in function.params],
                    result=result)
                if borrowed_sum:
                    signature_regions(signature, checker)
                self.signatures[name, function.token.text] = scope['Self'], signature
                checker.function_generics.parameters[signature.declaration_name] = tuple(method_scope.values())
                self.defaults.remember(name, function, scope, signature)
        for parameter in self.self_parameters:
            checker.standard_markers.constraints.pop(parameter, None)
        checker.type_scope, checker.abstract_function = {}, False
        templates = []
        for index, implementation in enumerate(self.implementations):
            if implementation.trait is None:
                continue
            if implementation.module is not None:
                checker.current_module = implementation.module
            template = self.implementation_header(implementation)
            methods = self.traits[trait_name(template.trait)]
            # Canonical owner arguments (including evaluated array lengths)
            # belong to declaration identity, not source pretty-print spelling.
            original = implementation
            implementation = replace(original, owner=template.owner, trait=template.trait)
            template.implementation = self.implementations[index] = implementation
            for function in checker.functions:
                if function.implementation is original:
                    function.implementation = implementation
            key = implementation.trait, implementation.owner
            if not template.parameters and key in self.impls:
                raise implementation.token.error('conflicting concrete trait implementations (rustc E0119)')
            self.solver.register(template)
            template.values.update(self.associated.register(implementation, template))
            self.register_consts(implementation)
            members = {}
            for function in checker.functions:
                if function.implementation is not implementation:
                    continue
                self.restricted_signature(function)
                if any(p.text == 'Self' for p in function.type_parameters):
                    raise function.token.error('Self is reserved in trait method parameters')
                if function.token.text in members:
                    raise function.token.error('duplicate trait implementation method (rustc E0201)')
                if function.token.text not in methods:
                    raise function.token.error('method is not a member of the implemented trait (rustc E0407)')
                if function.type_parameters[:len(template.parameters)] != implementation.type_parameters:
                    raise function.token.error('trait implementation method lost its impl parameters')
                members[function.token.text] = function
            missing = {name for name in methods.keys() - members.keys()
                       if methods[name].body is None}
            if missing:
                raise implementation.token.error('missing required trait methods: ' + ', '.join(sorted(missing)) + ' (rustc E0046)')
            self.defaults.inherit(implementation, members)
            template.members.update(members)
            templates.append(template)
            if not template.parameters:
                self.impls[key] = members
                self.concrete_templates[key] = template
        self.prepared = True
        self.solver.check_overlap(templates)
        for template in templates:
            self.require_arguments(template.owner, template.trait, template.implementation.token)
            self.require_supertraits(template)
            self.associated.require_bounds(template)

    def identity_reference(self, name):
        """The trait applied to its own parameters: what its Self implements."""
        parameters = self.trait_parameters[name]
        return TypeApplication(name, parameters) if parameters else name

    def trait_scope(self, name):
        """Type names a trait's items see: Self, Self::Item, its parameters."""
        scope = {'Self': TypeParameter('trait ' + name, 0, 'Self')}
        scope.update((parameter.name, parameter) for parameter in self.trait_parameters[name])
        scope.update(self.associated.scope(name))
        return scope

    def trait_self(self, owner, name):
        """Whether owner is the abstract Self of a trait that has `name`."""
        declared = self.self_parameters.get(owner)
        return declared is not None and (declared == name or name in self.hierarchy.ancestors[declared])

    def local_trait(self, trait):
        return trait_name(trait) not in self.standard_traits

    def trait_path(self, path):
        """The declared name a written trait path denotes, if any."""
        from .core_library import STANDARD_TRAIT_PATHS
        name = STANDARD_TRAIT_PATHS.get(path)
        return name if name is not None and name in self.standard_traits else path

    def trait_reference(self, path, arguments, token, scope):
        """A declared trait applied to exactly its own type arguments."""
        name = self.trait_path(path)
        expected = self.trait_parameters.get(name)
        if expected is None:
            raise token.error('trait impls require a declared local trait; external traits/lang items are not implemented')
        if len(arguments) != len(expected):
            raise token.error(f'trait `{name}` takes {len(expected)} type arguments but {len(arguments)} were '
                              'supplied (rustc E0107)')
        if not expected:
            return name
        return TypeApplication(name, tuple(self.checker.generics.normalize(ty, token, scope) for ty in arguments))

    def require_arguments(self, owner, trait, token):
        """`owner: Trait<A>` means something only if A meets Trait's bounds."""
        name = trait_name(trait)
        if self.trait_parameters[name]:
            unmet = self.solver.unsatisfied(self.trait_parameters[name], trait_arguments(trait),
                                            self.trait_bindings(trait, owner))
            if unmet is not None:
                raise token.error(f'the arguments of `{trait}` do not satisfy its bounds: {unmet} (rustc E0277)')

    def trait_bindings(self, trait, owner):
        """Everything a trait's signatures abstract over, for `owner: trait`."""
        name = trait_name(trait)
        bindings = dict(zip(self.trait_parameters[name], trait_arguments(trait)))
        for declared in self.associated.owners(name):
            bindings[TypeParameter('trait ' + declared, 0, 'Self')] = owner
            reference = trait if declared == name else declared
            for member in self.associated.declarations[declared]:
                bindings[self.associated.parameters[declared, member]] = self.solver.project(owner, reference, member)
        return bindings

    def implementation_header(self, implementation):
        """`impl<T, ..> Trait<..> for Owner where ..`, checked on its own."""
        checker = self.checker
        token = implementation.token
        scope = {}
        identity = f'trait impl {token.source_path or "<input>"}:{token.line}:{token.column}'
        for index, parameter in enumerate(implementation.type_parameters):
            if parameter.text in scope:
                raise parameter.error('duplicate impl generic parameter')
            if parameter.text in PRIMITIVES:
                raise parameter.error('impl parameters shadowing primitive names are not implemented')
            scope[parameter.text] = TypeParameter(identity, index, parameter.text)
        previous = checker.type_scope, checker.abstract_function, checker.signature_lifetimes
        checker.type_scope, checker.abstract_function = scope, bool(scope)
        checker.signature_lifetimes = {item.text for item in implementation.lifetime_parameters}
        try:
            self.prepare_function_bounds(implementation, scope)
            written = implementation.trait
            trait = self.trait_reference(trait_name(written), trait_arguments(written), token, scope)
            owner = checker.generics.normalize(implementation.owner, token, scope)
            if isinstance(owner, DynTrait):
                raise token.error('trait impls for trait objects are not implemented')
            if isinstance(owner, SharedReference) and not checker.externally_checked:
                raise token.error('trait impls for reference types require a matching external rustc check record')
            checker.valid_type(owner, token, require_sized=False)
            for argument in trait_arguments(trait):
                checker.valid_type(argument, token)
        finally:
            checker.type_scope, checker.abstract_function, checker.signature_lifetimes = previous
        template = ImplTemplate(implementation, tuple(scope.values()), trait, owner, {}, {})
        self.solver.require_constrained(template, token)
        self.solver.require_orphan_rule(template, token)
        return template

    def require_supertraits(self, template):
        for parent in sorted(self.hierarchy.ancestors[trait_name(template.trait)]):
            if not self.proves(template.owner, parent):
                raise template.implementation.token.error('missing required supertrait implementation (rustc E0277)')

    def prepare_consts(self):
        for trait in self.declarations:
            name = trait.token.text
            items = {}
            for item in trait.associated_consts:
                if self.checker.module_resolution is not None:
                    raise item.token.error("module-scoped associated constants are not implemented")
                if (trait.supertraits or any(name in parents for parents in self.hierarchy.ancestors.values())
                        or trait.type_parameters or trait.language_item is not None):
                    raise item.token.error("supertrait or generic associated constants are not implemented")
                if len(items) >= 128:
                    raise item.token.error("associated constant count exceeds implementation limit (128)")
                member = item.token.text
                if (member in items or member in self.traits[name]
                        or member in self.associated.declarations[name]):
                    raise item.token.error("duplicate trait associated item")
                if item.ty != "usize" or item.literal is not None:
                    raise item.token.error("required usize associated constant expected")
                items[member] = item
            self.const_declarations[name] = items

    def register_consts(self, implementation):
        from .semantics import InferredInteger, bounds, integer_literal
        from .syntax import ConstItem, integer_expression

        trait, owner = implementation.trait, implementation.owner
        required = self.const_declarations[trait_name(trait)]
        if implementation.associated_consts or required:
            if (not isinstance(owner, str) or implementation.lifetime_parameters
                    or implementation.type_parameters or implementation.where_predicates
                    or self.checker.module_resolution is not None):
                raise implementation.token.error("associated constants require a concrete local non-generic owner")
        values = {}
        for item in implementation.associated_consts:
            key = item.token.text
            if key in values:
                raise item.token.error("duplicate trait implementation associated constant")
            if key not in required:
                raise item.token.error("associated constant is not a member of the implemented trait")
            if item.ty != required[key].ty or item.ty != "usize" or item.literal is None:
                raise item.token.error("associated constant requires matching usize literal")
            expression = integer_expression(item.literal)
            value, ty = integer_literal(expression)
            if not (ty == "usize" or isinstance(ty, InferredInteger)):
                raise item.token.error("associated constant requires a usize literal")
            low, high = bounds("usize", self.checker.pointer_bits)
            if not low <= value <= high:
                raise item.token.error("associated constant literal out of range for usize")
            expression.value, expression.ty = value, "usize"
            values[key] = ConstItem(item.token, "usize", expression, documentation=item.documentation,
                                    value=value, evaluated=True)
        missing = required.keys() - values.keys()
        if missing:
            raise implementation.token.error("missing required trait associated constants: " + ", ".join(sorted(missing)))
        if values:
            self.const_values[trait, owner] = values

    def qualified_const(self, owner, trait, member, token):
        # No implicit method-to-value conversion, generic or inherited lookup.
        trait = trait_name(trait)
        if trait in self.checker.type_scope or trait not in self.const_declarations:
            raise token.error("qualified path requires a declared local trait")
        if member not in self.const_declarations[trait]:
            raise token.error("qualified trait items require a direct call; stored function values are not implemented")
        owner = self.checker.generics.normalize(owner, token)
        if not isinstance(owner, str) or self.checker.module_resolution is not None:
            raise token.error("associated constants require a concrete local non-generic owner")
        self.checker.valid_type(owner, token, require_sized=False)
        values = self.const_values.get((trait, owner))
        if values is None or member not in values:
            raise token.error("no concrete implementation for qualified trait path (rustc E0277)")
        return values[member]

    def validate_signatures(self):
        checker = self.checker
        for subject, reference, token in self.written_references:
            self.require_arguments(subject, reference, token)
        for template in self.solver.by_implementation.values():
            trait, count = template.trait, len(template.parameters)
            for name, function in template.members.items():
                required = self.traits[trait_name(trait)][name]
                if function.receiver != required.receiver or len(function.type_parameters) != count + len(required.type_parameters):
                    raise function.token.error('trait method receiver or generic parameter count mismatch')
                parameters = checker.function_generics.parameters[function.declaration_name]
                # The method sees the impl's parameters as its own prefix. Its
                # where clause may not ask more of them than the impl does.
                owner_bindings = template.bindings(parameters[:count])
                markers = checker.standard_markers.constraints
                if any(markers[own] != markers[declared] or self.parameter_bounds[own] != frozenset(
                        substitute(bound, owner_bindings) for bound in self.parameter_bounds[declared])
                       for declared, own in owner_bindings.items()):
                    raise function.token.error('trait implementation method bounds are stricter than the trait contract (rustc E0276)')
                parameters = parameters[count:]
                required_parameters = self.method_parameters[trait_name(trait), name]
                self_parameter, signature = self.signatures[trait_name(trait), name]
                bindings = dict(zip(required_parameters, parameters))
                bindings.update(self.trait_bindings(substitute(trait, owner_bindings),
                                                    substitute(template.owner, owner_bindings)))
                constraints = checker.standard_markers.constraints
                contracts = [(constraints[required_parameter], constraints[parameter])
                             for required_parameter, parameter in zip(required_parameters, parameters)]
                required_bounds = [frozenset(substitute(bound, bindings) for bound in self.parameter_bounds[item])
                                   for item in required_parameters]
                local_contracts = [(expected, self.parameter_bounds[parameter])
                                   for expected, parameter in zip(required_bounds, parameters)]
                if any(not actual <= expected for expected, actual in contracts + local_contracts):
                    raise function.token.error('trait implementation method bounds are stricter than the trait contract (rustc E0276)')
                self.solver.require_weaker_facts(required_parameters, parameters, bindings, function.token)
                # Selection always produces the implementation function, but
                # a call through dot/type/trait-qualified syntax must retain
                # the trait declaration's obligations. Keep the impl's own
                # declared constraints for its unused abstract body; do not
                # inject stronger trait assumptions into that body.
                checker.standard_markers.call_constraints.update(
                    (parameter, constraints[required_parameter])
                    for required_parameter, parameter in zip(required_parameters, parameters))
                self.call_bounds.update(zip(parameters, required_bounds))
                # Compare declaration-resolved types by alpha substitution.
                # Never resolve raw required paths in the impl environment:
                # its parameter names may shadow nominal/trait declarations.
                expected = tuple(substitute(ty, bindings) for _, ty, _ in signature.params)
                result = substitute(signature.result, bindings)
                if expected != tuple(ty for _, ty, _ in function.params) or result != function.result:
                    raise function.token.error('trait implementation method signature mismatch (rustc E0053)')

    def self_sized(self, function, scope):
        """A trait method's `where Self: Sized` predicate.

        https://doc.rust-lang.org/reference/items/traits.html#dyn-compatibility
        It holds for every implementing type here: implementations are
        concrete local nominal types. Abstract owners are checked at calls.
        """
        markers = self.checker.standard_markers
        sized = False
        for bound in function.self_bounds:
            if bound.relaxed:
                raise bound.token.error('relaxed where Self predicates are not implemented')
            if bound.path in self.traits:
                raise bound.token.error('where Self predicates naming local traits require supertrait obligations, which are not implemented')
            if markers.resolve(bound, scope) != SIZED:
                raise bound.token.error('where Self predicates other than canonical Sized are not implemented')
            if markers.first_explicit_bound is None:
                markers.first_explicit_bound = bound.token
            sized = True
        return sized

    def prepare_function_bounds(self, function, scope, types=None, *, inherited=()):
        """Register the declared bounds of `scope`'s parameters.

        `types` names everything the bounds' own types may mention. Every
        trait and standard marker is registered before any type argument is
        normalized: a bound may project through another parameter's bound.
        `inherited` parameters keep the bounds their implementation declared
        and may gain more.
        """
        types = scope if types is None else types
        marker_bounds, declared, callables = [], [], []
        for parameter in scope.values():
            if parameter not in inherited:
                self.solver.forget(parameter)
        for name, bounds in function.effective_parameter_bounds:
            parameter, markers = scope[name.text], []
            for bound in bounds:
                path = self.trait_path(bound.path)
                if bound.callable is not None and (path not in self.traits or bound.path in scope):
                    callables.append((parameter, bound, self.checker.standard_markers.callable_kind(bound, scope)))
                    continue
                if path not in self.traits or bound.path in scope:
                    markers.append(bound)
                    continue
                if bound.callable is not None:
                    # rustc E0658: parenthesized arguments are Fn-family sugar
                    # only; a local trait named Fn is not a closure trait.
                    raise bound.token.error('parenthesized arguments are only Fn, FnMut and FnOnce trait sugar; a local trait does not accept them')
                if bound.relaxed:
                    raise bound.token.error('local/user trait bounds cannot be relaxed; only canonical ?Sized is supported')
                if bound.lifetimes:
                    raise bound.token.error('lifetime arguments of traits are not implemented')
                # In a module crate, ModuleResolution already resolved the
                # bound where it is written to the crate trait's name.
                declared.append((parameter, path, bound))
                if not self.trait_parameters[path]:
                    self.parameter_bounds[parameter] |= {path}
                self.parameter_bounds[parameter] |= self.hierarchy.ancestors[path]
            if any(item[0] is parameter for item in declared) and any(bound.relaxed for bound in markers):
                self.require_relaxed_layout(name)
            marker_bounds.append((name, tuple(markers)))
        self.checker.standard_markers.prepare(marker_bounds, scope, inherited)
        references = []
        for parameter, path, bound in declared:
            reference = self.trait_reference(path, bound.arguments, bound.token, types)
            self.parameter_bounds[parameter] |= {reference}
            references.append((parameter, reference, bound))
            if bound.arguments:
                self.written_references.append((parameter, reference, bound.token))
        for parameter, reference, bound in references:
            self.solver.items[parameter] += tuple(
                self.item_fact(reference, constraint, types) for constraint in bound.constraints)
        for parameter, bound, kind in callables:
            if parameter in self.solver.callables:
                raise bound.token.error('several Fn-family bounds on one type parameter are not implemented')
            self.solver.callables[parameter] = CallableFact(
                kind, tuple(self.bound_type(ty, bound.token, types) for ty in bound.callable.inputs),
                self.bound_type(bound.callable.output, bound.token, types))

    def require_relaxed_layout(self, name):
        """`T: ?Sized + Trait` needs no layout: T is only used by reference."""
        if not self.checker.externally_checked:
            raise name.error('relaxed local-trait parameter layouts are not implemented')

    def bound_type(self, ty, token, types):
        from .reference_admission import has_regions
        normalized = self.checker.generics.normalize(ty, token, types)
        if not self.checker.externally_checked and has_regions(normalized, self.checker):
            raise token.error('references in trait bound arguments require a matching external rustc check record')
        return normalized

    def item_fact(self, reference, constraint, types):
        """`Name = Type`: Name is declared by the bound trait or a supertrait."""
        name = constraint.name.text
        owners = [declared for declared in self.associated.owners(trait_name(reference))
                  if name in self.associated.declarations[declared]]
        if not owners:
            raise constraint.name.error(f'associated type `{name}` not found for `{reference}` (rustc E0220)')
        if len(owners) > 1:
            raise constraint.name.error(f'ambiguous associated type `{name}` in bounds of `{reference}` (rustc E0221)')
        declared = reference if owners[0] == trait_name(reference) else owners[0]
        return ItemFact(declared, name, self.bound_type(constraint.type, constraint.name, types))

    def require_checked_context(self, checked, source, target, overflow_checks):
        # Without an actual check, local trait bounds and associated types are
        # admitted by this module's owned obligations (stage 7 of README
        # "Replacing the rustc admission gate"). A supplied check must still
        # match the selected edition.
        if checked is None:
            return
        names = {trait.token.text for trait in self.declarations}
        functions = list(self.checker.functions)
        functions.extend(function for trait in self.declarations for function in trait.methods)
        functions.extend(self.implementations)  # Empty impl headers are still declarations.
        first = next((item.token for declaration in self.declarations
                      for item in declaration.associated_types), None)
        if first is None:
            first = next((item.token for implementation in self.implementations
                          for item in implementation.associated_types), None)
        associated = first is not None
        if first is None:
            first = next((bound.token for function in functions
                      for _, bounds in function.effective_parameter_bounds for bound in bounds
                      if bound.path in names and not bound.relaxed
                      and bound.path not in {p.text for p in function.type_parameters}), None)
        if first is None:
            return
        from .external_check import CheckedRustSource
        if type(checked) is not CheckedRustSource:
            subject = 'associated types' if associated else 'local trait bounds'
            raise first.error(subject + ' require an actual source/options-bound CheckedRustSource during this transition')
        checked.validate(source, target_triple=target, overflow_checks=overflow_checks,
                         edition=self.checker.standard_markers.policy.edition)
        if checked.provenance.edition != str(self.checker.standard_markers.policy.edition):
            raise first.error('local trait context and checked edition differ')

    def proves(self, owner, trait):
        if isinstance(owner, TypeParameter) and trait in self.parameter_bounds.get(owner, ()):
            return True
        return self.solver.select(owner, trait) is not None

    def require(self, owner, trait, token):
        if not self.proves(owner, trait):
            raise token.error(f'unsatisfied local trait bound {owner}: {trait} (rustc E0277)')

    def check_function_call(self, parameters, arguments, token, extra=None):
        bindings = dict(extra or {})
        bindings.update(zip(parameters, arguments))
        for parameter, argument in zip(parameters, arguments):
            bounds = self.call_bounds.get(parameter, self.parameter_bounds.get(parameter, ()))
            for trait in sorted(bounds, key=str):
                self.require(argument, substitute(trait, bindings), token)
        unmet = self.solver.unsatisfied_facts(parameters, arguments, bindings)
        if unmet is not None:
            raise token.error(f'the trait bound is not satisfied: {unmet} (rustc E0277/E0271)')

    def signature_bindings(self, function):
        """What an abstract trait signature was substituted with, if it is one."""
        if function.bound_trait is None:
            return {}
        trait, owner = function.bound_trait
        return self.trait_bindings(trait, owner)

    def abstract_method(self, owner, trait, name, token):
        self.require(owner, trait, token)
        entry = self.signatures.get((trait_name(trait), name))
        if entry is None:
            raise token.error('unknown trait associated method')
        _, signature = entry
        if (trait_name(trait), name) in self.sized_self_methods and not self.checker.standard_markers.proves_sized(owner):
            raise token.error(f'trait method {name} requires Self: Sized, which {owner} does not satisfy')
        bindings = self.trait_bindings(trait, owner)
        return replace(signature,
            params=[(t, substitute(ty, bindings), mutable) for t, ty, mutable in signature.params],
            result=substitute(signature.result, bindings), bound_trait=(trait, owner))

    def declared_receiver(self, trait, name):
        """None for a trait's `self` method, else whether it is `&mut self`.
        An associated function without a receiver is no method: NO_RECEIVER."""
        self_parameter, signature = self.signatures[trait, name]
        if not signature.receiver:
            return NO_RECEIVER
        ty = signature.params[0][1]
        return None if ty == self_parameter else ty.mutable

    def candidates(self, owner, name, kind=ANY_RECEIVER):
        """(bounded, implemented): the trait functions called `name` that
        `owner` has through its declared bounds, and through implementations.
        For a method call only the given declared receiver kind counts."""
        def matches(trait):
            return name in self.traits[trait] and (
                kind is ANY_RECEIVER or self.declared_receiver(trait, name) is kind)

        bounded, implemented, seen = [], [], set()
        if isinstance(owner, TypeParameter):
            for trait in sorted(self.parameter_bounds.get(owner, ()), key=str):
                if matches(trait_name(trait)):
                    seen.add(trait_name(trait))
                    bounded.append(self.abstract_method(owner, trait, name, self.traits[trait_name(trait)][name].token))
        else:
            implemented = [members[name] for (trait, target), members in self.impls.items()
                           if target == owner and matches(trait_name(trait))]
        for trait, templates in self.solver.templates.items():
            if trait in seen or not matches(trait):
                continue
            implemented.extend(template.members[name] for template in templates
                               if self.solver.match_template(template, owner, None) is not None)
        return bounded, implemented

    def has_associated(self, owner, name):
        return any(self.candidates(owner, name))

    def require_standard_item(self, owner, name, token):
        """Name the finite contract when core's trait has more than it does."""
        from .core_library import standard_items
        for trait in self.standard_traits:
            if self.proves(owner, trait):
                raise token.error(f'no method `{name}` in the owned `{trait}` contract, which declares only '
                                  f'{standard_items(trait)}')

    def qualified(self, owner, trait, name, token):
        resolution = self.checker.module_resolution
        if resolution is not None:
            trait = resolution.trait_name(trait, self.checker.current_module, token)
        written = trait_name(trait)
        if written in self.checker.type_scope or self.trait_path(written) not in self.traits:
            raise token.error('qualified path requires a declared local trait')
        trait = self.trait_reference(written, trait_arguments(trait), token, self.checker.type_scope)
        owner = self.checker.generics.normalize(owner, token)
        self.require_arguments(owner, trait, token)
        return self.qualified_canonical(owner, trait, name, token)

    def qualified_type(self, owner, trait, member, token, scope):
        """`<owner as trait>::member` as a type (paths.html#qualified-paths)."""
        resolution = self.checker.module_resolution
        if resolution is not None:
            trait = resolution.trait_name(trait, self.checker.current_module, token)
        written = trait_name(trait)
        if written in scope or self.trait_path(written) not in self.traits:
            raise token.error('qualified path requires a declared local trait')
        reference = self.trait_reference(written, trait_arguments(trait), token, scope)
        if member not in self.associated.declarations[trait_name(reference)]:
            raise token.error(f'cannot find associated type `{member}` in trait `{reference}` (rustc E0576)')
        declared = isinstance(owner, TypeParameter) and (self.trait_self(owner, trait_name(reference))
                                                         or reference in self.parameter_bounds.get(owner, ()))
        if not declared and not self.prepared:
            raise token.error('a qualified associated type in a trait or impl declaration needs a declared bound '
                              f'`{owner}: {reference}`; implementations are not selected there')
        if not declared:
            self.require(owner, reference, token)
        return self.solver.project(owner, reference, member)

    def qualified_canonical(self, owner, trait, name, token):
        self.checker.valid_type(owner, token, require_sized=False)
        if isinstance(owner, TypeParameter) and trait in self.parameter_bounds.get(owner, ()):
            return self.abstract_method(owner, trait, name, token), ()
        selected = self.solver.select(owner, trait)
        if selected is None:
            if isinstance(owner, TypeParameter):
                self.require(owner, trait, token)
            raise token.error('no concrete implementation for qualified trait path (rustc E0277)')
        template, arguments = selected
        function = template.members.get(name)
        if function is None:
            raise token.error('unknown trait associated method')
        return function, arguments
