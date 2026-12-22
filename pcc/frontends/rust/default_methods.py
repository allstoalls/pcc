"""Declaration-checked default bodies for trait implementations.

https://doc.rust-lang.org/reference/items/traits.html#associated-item-declarations
Defaults are checked with abstract Self before any concrete body is checked.
Recorded trait calls are rebound by identity, not looked up as inherent methods
on the implementing type. Ordinary function scheduling and lowering own code.
A generic implementation inherits a default as a template: its body was checked
once with abstract Self, and an instance is checked when a call requests it.
This is not trait objects, specialization or borrow checking.
"""
from copy import deepcopy
from dataclasses import replace

from .generics import substitute
from .standard_markers import SIZED


class DefaultMethods:
    def __init__(self, traits):
        self.traits = traits
        self.entries = {}
        self.inherited = []
        self.checked = []  # Each default with its typed abstract body.

    def remember(self, trait, function, scope, signature):
        if function.body is None:
            return
        self.entries[trait, function.token.text] = (
            dict(scope), signature, deepcopy(function.body))
        registry = self.traits.checker.function_generics
        registry.bound_calls[signature.declaration_name] = {}

    def inherit(self, implementation, members):
        from .trait_solver import trait_name
        trait = trait_name(implementation.trait)
        for name, source in self.traits.traits[trait].items():
            if name in members or source.body is None:
                continue
            identity = trait, name
            _, _, body = self.entries[identity]
            function = replace(deepcopy(source), body=deepcopy(body),
                # The body never sees the impl's parameters, whose names may
                # equal the trait's or the method's own.
                type_parameters=tuple(replace(parameter, text='impl ' + parameter.text)
                                      for parameter in implementation.type_parameters) + source.type_parameters,
                implementation=implementation, default_source=identity,
                inline_attributes=source.inline_attributes)
            members[name] = function
            self.traits.checker.functions.append(function)
            self.inherited.append(function)

    def check(self):
        checker = self.traits.checker
        previous_scope, previous_abstract = checker.type_scope, checker.abstract_function
        try:
            for (trait, name), (scope, signature, body) in self.entries.items():
                self_parameter = scope['Self']
                # Unlike a function type parameter, trait Self has no implicit
                # Sized bound unless the method declares `where Self: Sized`.
                # Lookup needs its trait identities, not storage.
                sized_self = (trait, name) in self.traits.sized_self_methods
                checker.standard_markers.constraints[self_parameter] = (
                    frozenset({SIZED}) if sized_self else frozenset())
                checker.type_scope, checker.abstract_function = scope, True
                for token, ty, _ in signature.params:
                    if ty == self_parameter and not sized_self:
                        raise token.error('default trait methods with by-value Self require Sized body obligations, which are not implemented')
                    checker.valid_type(ty, token)
                if signature.result == self_parameter and not sized_self:
                    raise signature.token.error('default trait methods returning Self require Sized body obligations, which are not implemented')
                from .regions import supported_borrowed_sum
                checker.valid_type(signature.result, signature.token,
                                   allow_reference=(checker.externally_checked
                                                    or supported_borrowed_sum(signature.result, checker)))
                checked_body = replace(signature, body=deepcopy(body))
                checker.check_body(checked_body, scope, abstract=True)
                self.checked.append(checked_body)
                if not checker.externally_checked:
                    from .moves import MoveChecker
                    MoveChecker(checker).check_function(checked_body)
        finally:
            checker.type_scope, checker.abstract_function = previous_scope, previous_abstract
        self.pin_calls()

    def pin_calls(self):
        """Remap declaration-bound calls before replaying any inherited body."""
        registry = self.traits.checker.function_generics
        for function in self.inherited:
            trait, name = function.default_source
            _, signature, _ = self.entries[trait, name]
            parameters = registry.parameters[function.declaration_name]
            # The impl's own parameters come first, then the method's.
            template = self.traits.solver.by_implementation[id(function.implementation)]
            count = len(template.parameters)
            owner_bindings = template.bindings(parameters[:count])
            bindings = dict(zip(self.traits.method_parameters[trait, name], parameters[count:]))
            bindings.update(self.traits.trait_bindings(substitute(template.trait, owner_bindings),
                                                       substitute(template.owner, owner_bindings)))
            registry.bound_calls[function.declaration_name] = {
                source_call: (substitute(selected_trait, bindings), substitute(selected_owner, bindings), method)
                for source_call, (selected_trait, selected_owner, method) in
                registry.bound_calls[signature.declaration_name].items()}
