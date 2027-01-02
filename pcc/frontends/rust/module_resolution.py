"""Per-module Rust namespaces feeding the existing owned semantic checker.

Canonical declaration keys identify storage only after scoped lookup and privacy
checks. They are never searched as a flattened source namespace. Private and
`pub use` (re-export) imports resolve within the supplied module closure.
Explicit closed source dependencies may supply scoped modules and compiled
public scalar functions.
No import synthesizes source. Finite owned core capability contracts are resolved
separately from unavailable standard-library source dependencies.
"""
from dataclasses import replace
from hashlib import sha256
from pathlib import PurePosixPath
from types import MappingProxyType

from .crate_context import (
    CrateId, CrateSyntax, ItemDeclaration, ItemId, ModuleId, SourceFile, _Loader,
)
from .generics import PRIMITIVES
from .source_dependencies import CompiledSourceLibrary
from .syntax import (
    ConstItem, CrateSelfAlias, Enumeration, ExternalCrateAlias,
    Function, Module, ModuleBody, Record, StaticItem, Trait,
)
from .types import CORE_PHANTOM_DATA, TypeApplication
from .standard_enums import (STANDARD_ENUM_MODULES, STANDARD_ENUM_TYPES, STANDARD_ENUM_VARIANTS,
                             StandardEnumContract, StandardEnumVariant)
from .visibility import scope_components, within


# A bare use target can resolve in the language prelude even when this frontend
# cannot lower that primitive. Do not drop its type namespace while importing
# a same-spelled ordinary function from the value namespace.
_LANGUAGE_PRIMITIVE_USE_TARGETS = PRIMITIVES | {
    'char', 'str', 'i8', 'i16', 'i128', 'u8', 'u16', 'u128',
    'f16', 'f32', 'f64', 'f128',
}


_NOT_REEXPORTED = object()

# The identity belongs to PCC's bounded semantic contract, not a compiled
# source library (and never a fabricated Rust source module).
CORE_CMP_CONTRACT = 'pcc.core-cmp.primitive-min.v1'
_CORE_CMP_CRATE = CrateId('core', CORE_CMP_CONTRACT, 2021, CORE_CMP_CONTRACT)


class OwnedCoreCmpModule:
    pass


class OwnedCorePrimitiveMin:
    pass


class OwnedCoreMarkerModule:
    pass


class OwnedCorePhantomData:
    pass


class OwnedCoreEnumModule:
    def __init__(self, contract):
        self.contract = contract


def _enum_item(contract, components, namespace, name, syntax):
    defining_crate = CrateId('core', contract.identity, 2021, contract.identity)
    return ItemDeclaration(ItemId(ModuleId(defining_crate, components), namespace, name),
                           True, syntax)


_CORE_ENUM_MODULES = {
    module: _enum_item(contract, (), 'type', module, OwnedCoreEnumModule(contract))
    for module, contract in STANDARD_ENUM_MODULES.items()
}
_CORE_ENUM_TYPES = {
    contract.name: _enum_item(contract, (module,), 'type', contract.name, contract)
    for module, contract in STANDARD_ENUM_MODULES.items()
}
_CORE_ENUM_VARIANTS = {
    name: _enum_item(variant.owner, (variant.owner.name.lower(),variant.owner.name),
                     'value', name, variant)
    for name, variant in STANDARD_ENUM_VARIANTS.items()
}


def _core_enum_variant(contract, parts, namespace, token, optional):
    if len(parts) == 1:
        variant = _CORE_ENUM_VARIANTS.get(parts[0])
        if variant is not None and variant.syntax.owner == contract:
            if namespace == 'value':
                return variant
            if optional:
                return None
    raise token.error('unknown member of owned core ' + contract.name + ' enum contract')


def _core_enum_member(contract, parts, namespace, token, optional):
    if parts == [contract.name]:
        if namespace == 'type':
            return _CORE_ENUM_TYPES[contract.name]
        if optional:
            return None
    if len(parts) > 1 and parts[0] == contract.name:
        return _core_enum_variant(contract, parts[1:], namespace, token, optional)
    raise token.error('implicit library/prelude source dependency is unavailable; unsupported owned core enum module member')


_CORE_CMP = ItemDeclaration(ItemId(ModuleId(_CORE_CMP_CRATE, ()), 'type', 'cmp'),
                            True, OwnedCoreCmpModule())
_CORE_MIN = ItemDeclaration(ItemId(ModuleId(_CORE_CMP_CRATE, ('cmp',)), 'value', 'min'),
                            True, OwnedCorePrimitiveMin())


_CORE_MARKER_CRATE = CrateId('core', CORE_PHANTOM_DATA, 2021, CORE_PHANTOM_DATA)
_CORE_MARKER = ItemDeclaration(ItemId(ModuleId(_CORE_MARKER_CRATE, ()), 'type', 'marker'),
                               True, OwnedCoreMarkerModule())
_PHANTOM = OwnedCorePhantomData()
_CORE_PHANTOM = {
    space: ItemDeclaration(ItemId(ModuleId(_CORE_MARKER_CRATE, ('marker',)), space, 'PhantomData'),
                           True, _PHANTOM)
    for space in ('type', 'value')
}


def _core_marker_member(parts, namespace, token, optional):
    if parts == ['PhantomData']:
        return _CORE_PHANTOM[namespace]
    raise token.error('implicit library/prelude source dependency is unavailable; owned core::marker supports only finite PhantomData')


def _core_cmp_member(parts, namespace, token, optional):
    if parts == ['min']:
        if namespace == 'value':
            return _CORE_MIN
        if optional:
            return None
    raise token.error('owned core::cmp supports only the primitive min callable; other core definitions are unavailable')


class ModuleNamespaces:
    """Name/privacy lookup only; never builds Checker inputs or grants admission."""
    def __init__(self, crate, *, source_libraries=None):
        self.crate = crate
        self.policy = crate.policy
        self.source_calls = {}
        self._source_libraries = dict(source_libraries or {})
        self._source_libraries_by_crate = {
            library.resolution.root.crate: library for library in self._source_libraries.values()
        }
        self.extern_prelude = ({alias: library.root_declaration()
                                for alias, library in self._source_libraries.items()}
                               if self.policy.edition >= 2018 else {})
        for alias in crate.root.body.crate_aliases:
            declaration = crate.root.items['type', alias.token.text]
            self.extern_prelude[alias.token.text] = self._alias_target(declaration)
        self.modules = {}
        self.by_key = {}
        pending = [crate.root]
        while pending:
            module = pending.pop()
            self.modules[module.identity] = module
            pending.extend(reversed(module.children))
            for declaration in module.items.values():
                self.by_key[declaration.identity.binding_key] = declaration
        from .glob_imports import ModuleGlobImports
        self.globs = ModuleGlobImports(self)
        self._uses = {}
        self._resolved_uses = {}
        self._resolving_uses = set()
        # Every restricted visibility names an ancestor of its owner, checked
        # eagerly for items, fields and uses, whether or not they are used.
        for module in self.modules.values():
            owner = module.identity
            for declaration in module.items.values():
                self._scope(declaration.public, owner)
                if isinstance(declaration.syntax, ExternalCrateAlias):
                    self._alias_target(declaration)
            for record in module.body.records:
                for visibility in record.field_public:
                    self._scope(visibility, owner)
            for item in module.body.uses:
                self._scope(item.public, owner)
        for module in self.modules.values():
            imports = self._uses[module.identity] = {}
            for item in module.body.uses:
                if item.glob is not None:
                    self.globs.add(module.identity, item)
                    continue
                name = item.binding.text
                if name in imports:
                    raise item.token.error('multiple use bindings sharing a spelling require namespace-merge resolution, which is not implemented')
                imports[name] = item
        self.globs.bind_targets()
        # Resolve even unused imports. A later call is never permission to
        # skip unavailable dependencies, privacy, conflicts or import cycles.
        for module, imports in self._uses.items():
            for name in imports:
                self._bind_use(module, name)
        # Avoid reinterpreting a glob-imported nominal type as a language
        # primitive in earlier checker paths which still pick primitives first.
        for module, items in self.globs.entries.items():
            for name in sorted(PRIMITIVES):
                if self._strong_binding(module, 'type', name) is not None:
                    continue
                if any(not isinstance(decl.syntax, (Module, CrateSelfAlias))
                       for decl, _ in self.globs.weak(module, 'type', name).values()):
                    raise items[0].glob.error('primitive-shadowing type glob bindings require scoped primitive lookup')

    @property
    def root(self):
        return self.crate.root.identity

    def _scope(self, visibility, owner):
        """None for unrestricted `pub`, else the module whose subtree sees it."""
        components = scope_components(visibility, owner.components, self.policy.edition)
        return None if components is None else ModuleId(owner.crate, components)

    @staticmethod
    def _within(requester, scope):
        return scope is None or (requester.crate == scope.crate and
                                 within(requester.components, scope.components))

    @classmethod
    def _inside(cls, inner, outer):
        """Whether every module seeing scope `inner` also sees scope `outer`."""
        if outer is None:
            return True
        return inner is not None and cls._within(inner, outer)

    def visible(self, declaration, requester):
        return self._within(requester, self._scope(declaration.public, declaration.identity.module))

    def has_local_type_binding(self, name, module):
        """Lexical items/imports only, excluding every implicit prelude."""
        return (('type', name) in self.modules[module].items or
                'type' in self._resolved_uses.get((module, name), {}) or
                bool(self.globs.weak(module, 'type', name)))

    def _bind_use(self, module, name):
        key = (module, name)
        if key in self._resolved_uses:
            return self._resolved_uses[key]
        item = self._uses[module][name]
        if key in self._resolving_uses:
            raise item.token.error('cyclic use bindings require fixed-point import resolution, which is not implemented')
        if len(self._resolving_uses) >= 128:
            raise item.token.error('use binding dependency chain exceeds implementation limit (128)')
        if len(item.path) == 1 and item.path[0].text in _LANGUAGE_PRIMITIVE_USE_TARGETS:
            raise item.token.error('unqualified primitive use targets require language-prelude resolution, which is not implemented')
        self._resolving_uses.add(key)
        try:
            path = '::'.join(token.text for token in item.path)
            bindings = {}
            # A simple use imports every modeled namespace, not whichever one
            # the first consumer happens to request. Canonical declaration
            # identity stays at the target, separately from alias visibility.
            reexport = self._scope(item.public, module)
            namespaces = ('type',) if item.group_self is not None else ('type', 'value')
            for namespace in namespaces:
                declaration = self.resolve(path, namespace, module, item.token,
                                           _use_path=True,
                                           _optional_final=True,
                                           _reexport=reexport)
                if declaration is None:
                    continue
                if (item.group_self is not None and
                        not isinstance(declaration.syntax, (Module, CrateSelfAlias, CompiledSourceLibrary, Enumeration, Trait))):
                    raise item.group_self.error('grouped self import of this parent kind is not implemented')
                # Generic normalization and associated-path lookup still
                # recognize these language-prelude names before scoped lookup.
                # Do not admit a nominal type alias that those owners could
                # silently reinterpret as a primitive. Value-only aliases do
                # not shadow the type namespace and retain ordinary lookup.
                # Module aliases retain module lookup in qualified paths, but
                # bare type positions fall back to the language primitive.
                if (namespace == 'type' and name in PRIMITIVES
                        and not isinstance(declaration.syntax, (Module, CrateSelfAlias))):
                    raise item.binding.error('primitive-shadowing type use bindings require scoped primitive lookup, which is not implemented')
                if (namespace, name) in self.modules[module].items:
                    raise item.binding.error(f'duplicate imported {namespace}-namespace item {name!r}')
                bindings[namespace] = declaration
            if not bindings:
                raise item.token.error(f'unknown use target {path!r} in the supplied module closure')
            self._resolved_uses[key] = bindings
            return bindings
        finally:
            self._resolving_uses.remove(key)

    def _alias_target(self, declaration):
        item = declaration.syntax
        if isinstance(item, ExternalCrateAlias):
            if item.token.text in _LANGUAGE_PRIMITIVE_USE_TARGETS:
                raise item.token.error('external aliases shadowing primitive types require additional namespace resolution')
            library = self._source_libraries.get(item.provider_name)
            if library is None:
                raise item.token.error('external crate dependency lacks a compiled owned source')
            return library.root_declaration()
        return declaration

    def _source_member(self, library, parts, namespace, requester, token, *, optional, module=None):
        member = library.member(parts, namespace, requester, token, optional=optional, module=module)
        if member is not None and isinstance(member.syntax, Function):
            fn = member.syntax
            self.source_calls[fn.identity] = (fn, library.compilation.symbols[fn.export_name])
        return member

    def _strong_binding(self, module, namespace, name):
        declaration = self.modules[module].items.get((namespace, name))
        if declaration is not None:
            return self._alias_target(declaration), self._scope(declaration.public, module)
        item = self._uses[module].get(name)
        if item is None or (item.group_self is not None and namespace != 'type'):
            return None
        # In edition 2018+, `use dep;` binds the prelude crate to a local
        # name. While finding this one's target its own new alias is not
        # a source binding. Real local declarations above, glob candidates
        # and visibility still go through ordinary resolution. Never break
        # a different (or qualified) import cycle by guessing an extern.
        if ((module, name) in self._resolving_uses and len(item.path) == 1
                and item.path[0].text == name):
            prelude = self.extern_prelude.get(name)
            if prelude is not None and isinstance(prelude.syntax, CompiledSourceLibrary):
                return None
        declaration = self._bind_use(module, name).get(namespace)
        return (declaration, self._scope(item.public, module)) if declaration is not None else None

    def _binding(self, module, namespace, name, requester, token, *, import_outer=None):
        strong = self._strong_binding(module, namespace, name)
        if strong is not None:
            declaration, scope = strong
            if (not self._within(requester, scope) and
                    (declaration.identity.module != module or (namespace, name) not in self.modules[module].items)):
                raise token.error(f'private use binding {name!r} is inaccessible from this module')
            return declaration, scope
        candidates = self.globs.weak(module, namespace, name)
        if not candidates:
            return None, module
        if len(candidates) != 1:
            raise token.error(f'ambiguous glob import of {namespace}-namespace name {name!r}')
        declaration, scope = next(iter(candidates.values()))
        if not self._within(requester, scope):
            raise token.error(f'private glob binding {name!r} is inaccessible from this module')
        # During import resolution, a unique glob candidate can still be
        # ambiguous against a real outer extern-prelude crate (GlobVsOuter).
        # Re-exporting that very same crate does not create a new definition.
        if (import_outer is not None and isinstance(import_outer.syntax, CompiledSourceLibrary)
                and declaration.identity != import_outer.identity):
            raise token.error(f'{name!r} is ambiguous between a glob import and an extern-prelude crate (rustc E0659)')
        return declaration, scope

    def _start(self, path, requester, token):
        parts = path.split('::')
        current = requester
        if parts[0] == 'crate':
            current = self.root
            parts.pop(0)
        elif parts[0] == 'self':
            parts.pop(0)
        else:
            while parts and parts[0] == 'super':
                if not current.components:
                    raise token.error('too many leading super path segments')
                current = ModuleId(current.crate, current.components[:-1])
                parts.pop(0)
        if not parts or any(not p for p in parts):
            raise token.error('item path must name a declaration')
        return current, parts

    def resolve(self, path, namespace, requester, token, *, _use_path=False, _optional_final=False,
                _reexport=_NOT_REEXPORTED, _start_module=None):
        if _start_module is None:
            current, parts = self._start(path, requester, token)
        else:
            current, parts = _start_module, path.split('::')
        unqualified = _start_module is None and path.split('::', 1)[0] not in {'crate', 'self', 'super'}
        if _use_path and self.policy.edition == 2015 and unqualified:
            current = self.root
        for index, name in enumerate(parts):
            space = namespace if index == len(parts) - 1 else 'type'
            implicit = index == 0 and space == 'type' and unqualified
            outer = self.extern_prelude.get(name) if implicit else None
            core_module = parts[index + 1] if index + 1 < len(parts) else None
            owned_core_path = (implicit and name in {'core', 'std'}
                               and name in self.policy.implicit_extern_prelude
                               and (self.policy.edition >= 2018 or
                                    self.policy.implicit_library_import == name and current == self.root)
                               and (core_module in STANDARD_ENUM_MODULES or
                                    name == 'core' and core_module in {'cmp', 'marker'}))
            if (owned_core_path and _use_path and outer is None
                    and self._strong_binding(current, space, name) is None
                    and self.globs.weak(current, space, name)):
                raise token.error(f"{name!r} is ambiguous between a glob import and an extern-prelude crate (rustc E0659)")
            if owned_core_path and self.globs.binding_targets and self.globs.entries.get(current):
                # The builtin is not a complete extern crate. A provisional
                # glob closure cannot establish absence of a local shadow.
                if self._strong_binding(current, space, name) is None:
                    raise token.error("a glob target using a possibly shadowed core path is not implemented")
            declaration, scope = self._binding(current, space, name, requester, token,
                                               import_outer=outer if _use_path else None)
            if (declaration is None and implicit and self.globs.binding_targets
                    and self.globs.entries.get(current) and name in self.extern_prelude):
                raise token.error('a glob target using a possibly shadowed extern prelude alias is not implemented')
            if declaration is None and implicit:
                declaration = outer
                if declaration is not None:
                    scope = self._scope(declaration.public, declaration.identity.module)
            if declaration is None:
                if implicit and self.policy.edition == 2015 and name in self._source_libraries:
                    raise token.error('a supplied Rust 2015 extern crate requires an explicit declaration in scope')
                if owned_core_path:
                    module_item = (_CORE_CMP if core_module == 'cmp' else
                                   _CORE_MARKER if core_module == 'marker' else
                                   _CORE_ENUM_MODULES[core_module])
                    if index + 2 == len(parts):
                        if namespace == 'type':
                            return module_item
                        if _optional_final:
                            return None
                        raise token.error('owned core module is not a value')
                    members = parts[index + 2:]
                    if core_module in STANDARD_ENUM_MODULES:
                        return _core_enum_member(STANDARD_ENUM_MODULES[core_module], members, namespace, token, _optional_final)
                    member = _core_cmp_member if core_module == 'cmp' else _core_marker_member
                    return member(members, namespace, token, _optional_final)
                if implicit and name in self.policy.implicit_extern_prelude:
                    raise token.error('implicit library/prelude source dependency is unavailable; external crate loading is not implemented')
                if _optional_final and index == len(parts) - 1:
                    return None
                raise token.error(f'unknown {space}-namespace item {name!r} in module path {path!r}')
            if not self.visible(declaration, requester):
                raise token.error(f'private item {name!r} is inaccessible from this module')
            if index == len(parts) - 1:
                # A use cannot widen visibility (rustc E0364/E0365): its own
                # scope must lie inside the re-exported binding's scope.
                if _reexport is not _NOT_REEXPORTED and not self._inside(_reexport, scope):
                    if scope == ModuleId(scope.crate, ()):
                        raise token.error(f'{name!r} is only public within the crate, and cannot be re-exported outside')
                    raise token.error(f'{name!r} is private, and cannot be re-exported')
                return declaration
            if isinstance(declaration.syntax, CrateSelfAlias):
                current = self.root
            elif isinstance(declaration.syntax, OwnedCoreCmpModule):
                return _core_cmp_member(parts[index + 1:], namespace, token, _optional_final)
            elif isinstance(declaration.syntax, OwnedCoreMarkerModule):
                return _core_marker_member(parts[index + 1:], namespace, token, _optional_final)
            elif isinstance(declaration.syntax, OwnedCoreEnumModule):
                return _core_enum_member(declaration.syntax.contract, parts[index + 1:], namespace, token, _optional_final)
            elif isinstance(declaration.syntax, StandardEnumContract):
                return _core_enum_variant(declaration.syntax, parts[index + 1:], namespace, token, _optional_final)
            elif isinstance(declaration.syntax, CompiledSourceLibrary):
                return self._source_member(declaration.syntax, parts[index + 1:], namespace,
                                           requester, token, optional=_optional_final)
            elif isinstance(declaration.syntax, Module):
                # Imported modules retain their target owner/name. The alias
                # spelling must not invent a child under the importing scope.
                current = declaration.identity.module.child(declaration.identity.name)
                if current.crate != self.root.crate:
                    library = self._source_libraries_by_crate.get(current.crate)
                    if library is None:
                        raise token.error('foreign module has no defining source-library owner')
                    return self._source_member(library, parts[index + 1:], namespace, requester,
                                               token, optional=_optional_final, module=current)
            else:
                raise token.error('intermediate module path component is not a module')
        raise AssertionError('empty path escaped validation')


class ModuleResolution(ModuleNamespaces):
    def __init__(self, crate, *, source_libraries=None):
        crate.policy.require_owned_lang_item_context()
        if crate.compiler_context_obligations:
            obligation = crate.compiler_context_obligations[0]
            raise obligation.token.error("unresolved owned compiler context: " + obligation.description)
        super().__init__(crate, source_libraries=source_libraries)
        self.functions, self.records, self.enums, self.consts, self.statics = [], [], [], [], []
        # Every module's impls and traits (each resolved in its own module).
        # A trait keeps its written name as its identity, so trait names must
        # be unique in the crate; every trait reference is resolved where it
        # is written and rewritten to that name.
        self.implementations, self.traits = [], []
        self.trait_declarations = {}
        for module in self.modules.values():
            for trait in module.body.traits:
                if trait.token.text in self.trait_declarations:
                    raise trait.token.error(f"several traits named `{trait.token.text}` in one crate require "
                                            "path-qualified trait identities, which are not implemented")
                self.trait_declarations[trait.token.text] = module.items['type', trait.token.text]
                self.traits.append(trait)
        for module in self.modules.values():
            resolved = {id(implementation): self.impl(implementation, module.identity)
                        for implementation in module.body.implementations}
            for function in module.body.functions:
                if function.implementation is not None:
                    function.implementation = resolved[id(function.implementation)]
                    self.functions.append(function)
                self.function_bounds(function, module.identity)
            for trait in module.body.traits:
                trait.supertraits = tuple((token, self.trait_name(path, module.identity, token))
                                          for token, path in trait.supertraits)
                trait.module = module.identity
                trait.parameter_bounds = tuple((token, self.bounds(bounds, module.identity))
                                               for token, bounds in trait.parameter_bounds)
                trait.where_predicates = tuple(replace(predicate, bounds=self.bounds(predicate.bounds, module.identity))
                                               for predicate in trait.where_predicates)
                trait.associated_types = [replace(associated, bounds=self.bounds(associated.bounds, module.identity))
                                          for associated in trait.associated_types]
                for function in trait.methods:
                    function.scope_module = module.identity
                    self.function_bounds(function, module.identity)
            for declaration in module.items.values():
                item = declaration.syntax
                if isinstance(item, (Module, CrateSelfAlias, ExternalCrateAlias, Trait)):
                    continue  # traits are collected with their module above
                if isinstance(item, Record) and declaration.identity.namespace == 'value':
                    continue  # a tuple struct's constructor; the type entry owns its identity
                item.item_identity = declaration.identity
                if isinstance(item, Record):
                    self.records.append(item)
                elif isinstance(item, Enumeration):
                    self.enums.append(item)
                elif isinstance(item, ConstItem):
                    self.consts.append(item)
                elif isinstance(item, StaticItem):
                    self.statics.append(item)
                else:
                    if item.abi != 'Rust' or item.no_mangle:
                        raise item.token.error('foreign/export ABI in a resolved module crate is not implemented')
                    self.functions.append(item)

    def impl(self, implementation, module):
        """An impl resolved from its module (items/implementations.html): an
        inherent impl's owner names a local struct or enum, whose canonical
        identity keys its methods for every module; a trait impl's trait and
        local owner are resolved the same way (a primitive owner stays)."""
        owner = implementation.owner
        name = owner.name if isinstance(owner, TypeApplication) else owner
        trait = implementation.trait
        if trait is None:
            declaration = self.resolve(name, 'type', module, implementation.token)
            if not isinstance(declaration.syntax, (Record, Enumeration)):
                raise implementation.token.error('inherent impl requires a local nominal struct or enum')
        else:
            trait = self.trait_name(trait, module, implementation.token)
            declaration = (self.resolve(name, 'type', module, implementation.token, _optional_final=True)
                           if isinstance(name, str) and name not in PRIMITIVES else None)
        if declaration is not None and isinstance(declaration.syntax, (Record, Enumeration)):
            canonical = declaration.identity.binding_key
            owner = replace(owner, name=canonical) if isinstance(owner, TypeApplication) else canonical
        implementation = replace(implementation, owner=owner, trait=trait, module=module,
                                 parameter_bounds=tuple((token, self.bounds(bounds, module))
                                                        for token, bounds in implementation.parameter_bounds),
                                 where_predicates=tuple(replace(predicate, bounds=self.bounds(predicate.bounds, module))
                                                        for predicate in implementation.where_predicates))
        self.implementations.append(implementation)
        return implementation

    def trait_name(self, path, module, token):
        """The crate trait a written trait path denotes from `module`, by its
        (crate-unique) name. A path naming no item stays as written: a
        standard trait, or an unknown one the checker rejects."""
        if isinstance(path, TypeApplication):
            return replace(path, name=self.trait_name(path.name, module, token))
        if not isinstance(path, str):
            return path
        if path.lstrip(':').split('::', 1)[0] in {'std', 'core', 'alloc'}:
            return path  # a standard library trait path: the checker's standard markers own it
        declaration = self.resolve(path, 'type', module, token, _optional_final=True)
        if declaration is None:
            if path in self.trait_declarations:
                # Its spelling is this crate's identity for another module's
                # trait, which is not what the path denotes here.
                raise token.error(f"trait `{path}` is not in scope in this module (rustc E0405)")
            return path
        if not isinstance(declaration.syntax, Trait):
            raise token.error(f"expected trait, found `{path}` (rustc E0404)")
        return declaration.syntax.token.text

    def bounds(self, bounds, module):
        return tuple(bound if bound.relaxed or bound.callable is not None
                     else replace(bound, path=self.trait_name(bound.path, module, bound.token))
                     for bound in bounds)

    def function_bounds(self, function, module):
        function.parameter_bounds = tuple((token, self.bounds(bounds, module))
                                          for token, bounds in function.parameter_bounds)
        function.where_predicates = tuple(replace(predicate, bounds=self.bounds(predicate.bounds, module))
                                          for predicate in function.where_predicates)
        function.self_bounds = self.bounds(function.self_bounds, module)

    def trait_in_scope(self, name, module):
        """Whether a crate trait's methods are callable by method syntax in
        `module`: declared there, or imported by a use or glob. Standard
        traits are in the prelude."""
        target = self.trait_declarations.get(name)
        if target is None or target.identity.module == module:
            return True
        for binding in self._uses.get(module, {}):
            if any(declaration.identity == target.identity
                   for declaration in self._bind_use(module, binding).values()):
                return True
        return any(declaration.identity == target.identity
                   for declaration, _ in self.globs.weak(module, 'type', name).values())

    def method_visible(self, function, requester):
        """An impl item's visibility is scoped from the impl's module."""
        scope = self._scope(function.public, function.implementation.module)
        return self._within(requester, scope)

    def type_name(self, path, requester, token):
        if path in self.by_key:
            return path  # Already-resolved nominal type, not a lexical spelling.
        prelude = STANDARD_ENUM_TYPES.get(path) if self.policy.standard_prelude_path is not None else None
        declaration = self.resolve(path, 'type', requester, token, _optional_final=prelude is not None)
        if declaration is None and prelude is not None:
            return prelude.identity
        if isinstance(declaration.syntax, StandardEnumContract):
            return declaration.syntax.identity
        if isinstance(declaration.syntax, OwnedCorePhantomData):
            return CORE_PHANTOM_DATA
        if not isinstance(declaration.syntax, (Record, Enumeration)):
            raise token.error('type path does not name a record or enum')
        return declaration.identity.binding_key

    def function(self, path, requester, token):
        declaration = self.resolve(path, 'value', requester, token)
        if isinstance(declaration.syntax, (ConstItem, StaticItem)):
            raise token.error(f'expected function, found {"static" if isinstance(declaration.syntax, StaticItem) else "constant"} {path!r} (rustc E0618)')
        return declaration.syntax

    def standard_variant(self, name, requester, token):
        # This prelude is a fallback for value lookup, never for use targets.
        # Explicit source declarations win in their own namespace.
        declaration = self.resolve(name, 'value', requester, token, _optional_final=True)
        if declaration is not None:
            return declaration.syntax if isinstance(declaration.syntax, StandardEnumVariant) else None
        return STANDARD_ENUM_VARIANTS.get(name) if self.policy.standard_prelude_path is not None else None

    def unit_struct_value(self, path, requester, token):
        declaration = self.resolve(path, 'value', requester, token, _optional_final=True)
        if declaration is not None and isinstance(declaration.syntax, Record) and declaration.syntax.unit_struct:
            return declaration.syntax
        return None

    def phantom_value(self, path, requester, token):
        declaration = self.resolve(path, 'value', requester, token, _optional_final=True)
        return declaration is not None and isinstance(declaration.syntax, OwnedCorePhantomData)

    def constant(self, path, requester, token):
        """The const item a value path names, or None for any other value."""
        declaration = self.resolve(path, 'value', requester, token, _optional_final=True)
        if declaration is not None and isinstance(declaration.syntax, (ConstItem, StaticItem)):
            return declaration.syntax
        return None

    def module_path(self, path, requester, token):
        """Whether a path prefix names a module (or the crate) for value lookup."""
        if path in {'crate', 'self'} or all(part == 'super' for part in path.split('::')):
            return True
        declaration = self.resolve(path, 'type', requester, token, _optional_final=True)
        return declaration is not None and isinstance(declaration.syntax, (Module, CrateSelfAlias, CompiledSourceLibrary, OwnedCoreCmpModule, OwnedCoreMarkerModule, OwnedCoreEnumModule))

    def associated_function(self, owner, name, requester, token):
        if isinstance(owner, TypeApplication):
            return None
        if owner in PRIMITIVES or owner == "u8":
            # Rust resolves a real module member before primitive associated
            # items, but an absent member can fall back to the primitive. Keep
            # privacy errors and nominal type shadowing out of that fallback.
            declaration = self.resolve(owner, 'type', requester, token, _optional_final=True)
            if declaration is not None and isinstance(declaration.syntax, (Module, CrateSelfAlias)):
                member = self.resolve(owner + '::' + name, 'value', requester, token,
                                      _optional_final=True)
                if member is not None:
                    return member.syntax
            return None
        if owner == 'Self' or owner in self.by_key:
            return None
        if owner in {'crate', 'self'} or all(p == 'super' for p in owner.split('::')):
            return self.function(owner + '::' + name, requester, token)
        prelude = STANDARD_ENUM_TYPES.get(owner) if self.policy.standard_prelude_path is not None else None
        declaration = self.resolve(owner, 'type', requester, token, _optional_final=prelude is not None)
        if declaration is None:
            return None
        if not isinstance(declaration.syntax, (Module, CrateSelfAlias, CompiledSourceLibrary, OwnedCoreCmpModule, OwnedCoreMarkerModule, OwnedCoreEnumModule)):
            return None
        return self.function(owner + '::' + name, requester, token)

    def type_access(self, ty, requester, token):
        from .generics import children
        pending = [ty]
        while pending:
            item = pending.pop()
            name = item.name if isinstance(item, TypeApplication) else item
            if isinstance(name, str) and name in self.by_key:
                declaration = self.by_key[name]
                if not self.visible(declaration, requester):
                    raise token.error(f'private type {declaration.identity.name!r} is inaccessible from this module')
            pending.extend(children(item))

    def field_access(self, record, index, requester, token):
        if record.item_identity is not None:
            self.type_access(record.item_identity.binding_key, requester, token)
        if record.item_identity is None:
            return
        if not self._within(requester, self._scope(record.field_public[index], record.item_identity.module)):
            raise token.error(f'private field {record.fields[index][0].text!r} is inaccessible from this module')


def inline_crate(parser, functions):
    """Reuse already-parsed exact source; outlined files cannot be invented."""
    path, source = 'lib.rs', parser.source
    raw_hash = sha256(source.encode('utf-8')).hexdigest()
    file = SourceFile(path, source, raw_hash)
    files = MappingProxyType({path: file})
    encoded = path.encode('utf-8')
    closure = sha256(len(encoded).to_bytes(8, 'big') + encoded + bytes.fromhex(raw_hash)).hexdigest()
    edition = parser.crate_policy.edition
    identity = CrateId('rust', path, edition, closure)
    body = ModuleBody(functions, parser.records, parser.enums, parser.implementations,
                      parser.traits, parser.modules, parser.crate_documentation,
                      parser.crate_aliases, parser.crate_policy, parser.conditional_items,
                      uses=parser.uses, consts=parser.consts, statics=parser.statics, inner_lints=parser.crate_lint_attributes)
    graph = _Loader(files).load_body(file, body, ModuleId(identity, ()), PurePosixPath('.'), None, inline=False)
    return CrateSyntax(graph, edition, files)


def analyze_crate_syntax(crate, *, pointer_bits=64):
    """Owned Sema for supplied modules; no IR or reference-certification claim.

    Outlined reference-bearing crates require a future actual same-closure
    external checker. A root-only token cannot authorize unseen module bytes.
    """
    from .reference_admission import reject_uncertified_references
    from .semantics import Checker
    resolution = ModuleResolution(crate)
    reject_uncertified_references(resolution.functions, resolution.records, resolution.enums)
    checker = Checker(resolution.functions, resolution.records, resolution.enums,
                      consts=resolution.consts + resolution.statics,
                      pointer_bits=pointer_bits, module_resolution=resolution)
    checker.check()
    from .moves import MoveChecker
    MoveChecker(checker).check()
    return checker
