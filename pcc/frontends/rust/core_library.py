"""Finite owned core items written in Rust (not loaded core source).

https://doc.rust-lang.org/core/iter/trait.Iterator.html
https://doc.rust-lang.org/core/iter/trait.DoubleEndedIterator.html
https://doc.rust-lang.org/core/option/enum.Option.html#method.map
https://doc.rust-lang.org/core/result/enum.Result.html#method.map

The traits enter the same model as the crate's own traits: implementations,
bounds, projections and the default body are checked by the ordinary rules.
The Option and Result methods are ordinary generic inherent functions. Only
the listed items exist, and a crate that names none of them gets none.
"""
from dataclasses import replace

from .generics import children
from .standard_enums import OPTION, STANDARD_ENUM_TYPES, STANDARD_ENUM_VARIANTS
from .syntax import Expr, Parser
from .types import SharedReference, TupleType, TypeApplication

_SOURCE = """
pub trait Iterator {
    type Item;
    fn next(&mut self) -> Option<Self::Item>;
    fn size_hint(&self) -> (usize, Option<usize>) { (0, None) }
}
pub trait DoubleEndedIterator: Iterator {
    fn next_back(&mut self) -> Option<Self::Item>;
}
"""

_METHODS_SOURCE = """
impl<T> Option<T> {
    fn map<U, F>(self, f: F) -> Option<U> where F: FnOnce(T) -> U {
        match self { Some(value) => Some(f(value)), None => None }
    }
}
impl<T, E> Result<T, E> {
    fn map<U, F>(self, op: F) -> Result<U, E> where F: FnOnce(T) -> U {
        match self { Ok(value) => Ok(op(value)), Err(error) => Err(error) }
    }
    fn map_err<U, F>(self, op: F) -> Result<T, U> where F: FnOnce(E) -> U {
        match self { Ok(value) => Ok(value), Err(error) => Err(op(error)) }
    }
}
"""
CLOSURE_METHODS = frozenset({'map', 'map_err'})

STANDARD_TRAITS = ('Iterator', 'DoubleEndedIterator')
STANDARD_TRAIT_PATHS = {prefix + name: name for name in STANDARD_TRAITS
                        for prefix in ('', 'core::iter::', 'std::iter::')}


def standard_items(name):
    """The items of a standard trait this contract declares, for diagnostics."""
    return ', '.join({'Iterator': ('Item', 'next', 'size_hint'),
                      'DoubleEndedIterator': ('next_back',)}[name])


def _written_paths(traits):
    """Every trait path a bound, supertrait or implementation header writes."""
    def bounds(owner):
        for _, items in owner.effective_parameter_bounds:
            yield from ((bound.token, bound.path) for bound in items)

    checker = traits.checker
    for trait in traits.declarations:
        yield from ((token, path) for token, path in trait.supertraits)
        yield from bounds(trait)
        for item in trait.associated_types:
            yield from bounds(item)
        for function in trait.methods:
            yield from bounds(function)
            yield from ((bound.token, bound.path) for bound in function.self_bounds)
    for implementation in traits.implementations:
        if implementation.trait is not None:
            trait = implementation.trait
            yield implementation.token, trait.name if isinstance(trait, TypeApplication) else trait
        yield from bounds(implementation)
    for function in checker.functions:
        yield from bounds(function)


def standard_trait_declarations(traits):
    """The standard traits the crate names, by identity."""
    policy = traits.checker.standard_markers.policy
    local = {trait.token.text for trait in traits.declarations}
    used = False
    for token, path in _written_paths(traits):
        name = STANDARD_TRAIT_PATHS.get(path)
        if name is None:
            continue
        if path == name:
            # A bare name is the crate's own trait, else the prelude's.
            if name in local or policy.standard_prelude_path is None:
                continue
        elif path.split('::', 1)[0] not in policy.implicit_extern_prelude:
            continue
        if local & set(STANDARD_TRAITS):
            raise token.error(f'a crate that declares its own `{sorted(local & set(STANDARD_TRAITS))[0]}` cannot also '
                              f'use the standard trait `{path}`; path-qualified trait identities are not implemented')
        used = True
    if not used:
        return {}
    parser = Parser(_SOURCE)
    parser.parse()
    for trait in parser.traits:
        for function in trait.methods:
            function.result = _owned_type(function.result)
            if function.body is not None:
                _own_values(function.body)
    return {trait.token.text: trait for trait in parser.traits}


def standard_methods(checker):
    """(functions, implementations) of Option's and Result's owned methods, if
    a body calls one by name. They take closures, so they share the closure
    model's external-check requirement."""
    if not checker.externally_checked:
        return [], []
    bodies = [function.body for function in checker.functions]
    bodies += [function.body for trait in checker.traits.declarations for function in trait.methods]
    if not any(body is not None and _calls_method(body, CLOSURE_METHODS) for body in bodies):
        return [], []
    parser = Parser(_METHODS_SOURCE)
    functions = parser.parse()
    owned = {id(item): replace(item, owner=_owned_type(item.owner)) for item in parser.implementations}
    for function in functions:
        function.implementation = owned[id(function.implementation)]
        function.params = [(token, _owned_type(ty), mutable) for token, ty, mutable in function.params]
        function.result = _owned_type(function.result)
        _own_values(function.body)
    for name in ('Option', 'Result'):
        checker.generics.ensure_standard_enum(STANDARD_ENUM_TYPES[name].identity)
    return functions, list(owned.values())


def _calls_method(expression, names):
    pending = [expression]
    while pending:
        item = pending.pop()
        if item.kind == 'call' and item.children[0].kind == 'field' and item.children[0].value in names:
            return True
        pending.extend(item.children)
    return False


def _owned_type(ty):
    """Name core's enums by identity: the crate may declare other ones."""
    if isinstance(ty, TypeApplication):
        contract = STANDARD_ENUM_TYPES.get(ty.name)
        return TypeApplication(ty.name if contract is None else contract.identity,
                               tuple(_owned_type(item) for item in children(ty)))
    if isinstance(ty, TupleType):
        return TupleType(tuple(_owned_type(item) for item in children(ty)))
    if isinstance(ty, SharedReference):
        return SharedReference(_owned_type(ty.referent), ty.mutable, ty.lifetime)
    return ty


def _own_values(expression):
    variant = STANDARD_ENUM_VARIANTS.get(expression.value) if expression.kind == 'name' else None
    if variant is not None:
        expression.kind = 'variant'
        expression.value = (TypeApplication(variant.owner.identity, ('_',) * len(variant.owner.parameters)),
                            variant.name)
    if expression.kind == 'match':
        for pattern in expression.value:
            variant = STANDARD_ENUM_VARIANTS.get(pattern.token.text)
            if variant is not None:
                pattern.kind = 'variant' if variant.payload is None else 'payload'
                pattern.value = variant.owner.identity, variant.name
    for child in expression.children:
        if isinstance(child, Expr):
            _own_values(child)
