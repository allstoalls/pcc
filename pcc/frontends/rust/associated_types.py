"""Declaration-owned associated types of trait implementations.

Each required type has its own abstract identity. An implementation's aliases
are checked before method signatures, then substituted through the existing
signature and body pipeline (trait_solver.py projects them). There is no new
layout, runtime or instantiation owner. Alias-to-alias projections and concrete
DSTs remain gaps.
"""
from dataclasses import replace

from .generics import bounded_type, children
from .types import TypeApplication, TypeParameter


class AssociatedTypes:
    def __init__(self, traits):
        self.traits = traits
        self.declarations = {}
        self.parameters = {}

    def declare(self):
        for trait in self.traits.declarations:
            name = trait.token.text
            items = {}
            for index, item in enumerate(trait.associated_types):
                if index >= 128:
                    raise item.token.error('associated type count exceeds implementation limit (128)')
                member = item.token.text
                if member in items:
                    raise item.token.error('duplicate trait associated type')
                items[member] = item
                self.parameters[name, member] = TypeParameter('associated type ' + name, index, 'Self::' + member)
            self.declarations[name] = items

    def prepare_bounds(self, trait):
        """Every trait is declared by now: a bound may name any of them."""
        name = trait.token.text
        for member, item in self.declarations[name].items():
            parameter = self.parameters[name, member]
            # Associated types are not unqualified lexical type variables.
            # In `type Copy: Copy`, the bound must still resolve the standard
            # trait, rather than mistaking the item name for a shadowing T.
            item = replace(item, token=replace(item.token, text=parameter.name))
            self.traits.prepare_function_bounds(item, {parameter.name: parameter}, self.traits.trait_scope(name))

    def owners(self, trait):
        return (trait, *sorted(self.traits.hierarchy.ancestors[trait]))

    def has_types(self, trait):
        return any(self.declarations[owner] for owner in self.owners(trait))

    def scope(self, trait, owner=None):
        """Resolve only unambiguous Self::X in the trait's declared hierarchy."""
        from .trait_solver import trait_name
        name = trait_name(trait)
        candidates = {}
        for declared in self.owners(name):
            for member in self.declarations[declared]:
                candidates.setdefault(member, []).append(declared)
        result = {}
        for member, declarations in candidates.items():
            if len(declarations) != 1:
                # A declaration may inherit ambiguous names without using them.
                # Leave an actual use at the explicit projection capability gate.
                continue
            declared = declarations[0]
            parameter = self.parameters[declared, member]
            result['Self::' + member] = (parameter if owner is None else
                                          self.traits.solver.project(owner, trait if declared == name else declared, member))
        return result

    def register(self, implementation, template):
        """The implementation's aliases, by the trait's abstract identity."""
        from .trait_solver import trait_name
        checker = self.traits.checker
        trait, owner = trait_name(implementation.trait), implementation.owner
        scope = {parameter.name: parameter for parameter in template.parameters}
        scope['Self'] = owner
        required = self.declarations[trait]
        aliases = {}
        for item in implementation.associated_types:
            name = item.token.text
            if name in aliases:
                raise item.token.error('duplicate trait implementation associated type')
            if name not in required:
                raise item.token.error('associated type is not a member of the implemented trait (rustc E0437)')
            aliases[name] = item
        missing = required.keys() - aliases.keys()
        if missing:
            raise implementation.token.error('missing required trait associated types: ' + ', '.join(sorted(missing)) + ' (rustc E0046)')
        values = {}
        for name, item in aliases.items():
            bounded_type(item.value, item.token)
            pending = [item.value]
            while pending:
                raw = pending.pop()
                path = raw.name if isinstance(raw, TypeApplication) else raw
                if isinstance(path, str) and path.startswith('Self::'):
                    raise item.token.error('associated alias-to-alias projections and cycles are not implemented')
                pending.extend(children(raw))
            value = checker.generics.normalize(item.value, item.token, scope)
            previous = checker.type_scope, checker.abstract_function
            checker.type_scope, checker.abstract_function = scope, bool(template.parameters)
            try:
                checker.valid_type(value, item.token, allow_reference=checker.externally_checked, require_sized=False)
            finally:
                checker.type_scope, checker.abstract_function = previous
            parameter = self.parameters[trait, name]
            obligations = checker.standard_markers.constraints[parameter]
            if not checker.standard_markers.satisfies(obligations, value):
                raise item.token.error('associated type does not satisfy its canonical marker bounds')
            values[parameter] = value
        return values

    def require_bounds(self, template):
        """The trait's bounds on each associated type, once every
        implementation is declared."""
        traits = self.traits
        from .trait_solver import trait_name
        for item in template.implementation.associated_types:
            parameter = self.parameters[trait_name(template.trait), item.token.text]
            bindings = traits.trait_bindings(template.trait, template.owner)
            unmet = traits.solver.unsatisfied((parameter,), (template.values[parameter],), bindings)
            if unmet is not None:
                raise item.token.error(f'associated type does not satisfy its bounds: {unmet} (rustc E0277/E0271)')

    def bindings(self, trait, owner):
        """Every associated type `owner: trait` has, supertraits included."""
        from .trait_solver import trait_name
        name = trait_name(trait)
        return {self.parameters[declared, member]:
                self.traits.solver.project(owner, trait if declared == name else declared, member)
                for declared in self.owners(name) for member in self.declarations[declared]}
