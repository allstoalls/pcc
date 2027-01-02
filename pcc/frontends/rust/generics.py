"""Declaration-checked generic data, not deferred generic function bodies.

Every declaration is checked symbolically, even if never instantiated. Concrete
instances keep nominal identity and reuse ordinary fields, moves, patterns and
target IR layout. Instance caches belong to one Checker, never a global runtime
or a cross-target cache. Trait obligations, lifetimes and Drop remain gates.
"""
from dataclasses import replace

from pcc.support.instantiation import InstanceRegistry

from .syntax import CrateSelfAlias, Enumeration, Module
from .types import (
    CORE_PHANTOM_DATA, INTEGER_TYPES, RUST_CHAR, RUST_U8, SLICE_GAP, STATIC_STR, STR_POINTEE, ClosureType, DynTrait, FixedArrayType, ProjectedParameter,
    QualifiedType, SharedReference, SliceType, TupleType, TypeApplication,
    TypeParameter, is_borrowed_str, is_static_str,
)

# Source names that older consumers recognize before lexical lookup. The
# separate unspellable u8 identity must never enter import/generic name checks.
PRIMITIVES = (INTEGER_TYPES - {RUST_U8}) | {"bool", "()", "f64"}
MAX_TYPE_NODES = 128
MAX_LAYOUT_STEPS = 4096
MAX_INSTANCES = 128
# Types over abstract parameters, which checking a generic body may name; they
# have no layout and are never lowered.
MAX_ABSTRACT_INSTANCES = 4096


def children(ty):
    if isinstance(ty, FixedArrayType):
        return (ty.element,)
    if isinstance(ty, TupleType):
        return ty.elements
    if isinstance(ty, TypeApplication):
        return ty.arguments
    if isinstance(ty, SharedReference):
        return (ty.referent,)
    if isinstance(ty, SliceType):
        return (ty.element,)
    if isinstance(ty, ProjectedParameter):
        return (ty.base, ty.trait) if isinstance(ty.trait, TypeApplication) else (ty.base,)
    if isinstance(ty, QualifiedType):
        return (ty.owner, ty.trait) if isinstance(ty.trait, TypeApplication) else (ty.owner,)
    return ()


def bounded_type(ty, token):
    # Bound logical structure before hashing/equality of recursive dataclasses.
    # Shared subtrees still count each occurrence; expanding A<(T,T)> cannot
    # silently create an exponential hash/substitution workload.
    pending, count = [ty], 0
    while pending:
        item = pending.pop()
        count += 1
        if count > MAX_TYPE_NODES:
            raise token.error("generic type structure exceeds implementation limit (128 nodes)")
        pending.extend(children(item))


def abstract_type(ty):
    """Whether a type mentions a type parameter."""
    pending = [ty]
    while pending:
        item = pending.pop()
        if isinstance(item, TypeParameter):
            return True
        pending.extend(children(item))
    return False


def substitute(ty, bindings):
    if isinstance(ty, FixedArrayType):
        return FixedArrayType(substitute(ty.element, bindings), ty.length)
    if isinstance(ty, ProjectedParameter) and ty not in bindings:
        base, trait = substitute(ty.base, bindings), substitute(ty.trait, bindings)
        if base == ty.base and trait == ty.trait:
            return ty
        return ty.solver.project(base, trait, ty.member)
    if isinstance(ty, TypeParameter):
        return bindings.get(ty, ty)
    if isinstance(ty, TupleType):
        return TupleType(tuple(substitute(t, bindings) for t in ty.elements))
    if isinstance(ty, TypeApplication):
        return TypeApplication(ty.name, tuple(substitute(t, bindings) for t in ty.arguments))
    if isinstance(ty, SharedReference):
        return SharedReference(substitute(ty.referent, bindings), ty.mutable, ty.lifetime)
    return ty


def written_lifetimes(types):
    """Lifetimes named in written (unnormalized) types."""
    found, pending = set(), list(types)
    while pending:
        ty = pending.pop()
        if isinstance(ty, SharedReference):
            if ty.lifetime:
                found.add(ty.lifetime)
            pending.append(ty.referent)
        elif isinstance(ty, TypeApplication):
            found.update(ty.lifetimes)
            pending.extend(ty.arguments)
        elif isinstance(ty, TupleType):
            pending.extend(ty.elements)
        elif isinstance(ty, FixedArrayType):
            pending.append(ty.element)
        elif isinstance(ty, QualifiedType):
            pending.extend(children(ty))
    return found


class GenericDeclarations:
    def __init__(self, checker):
        self.checker = checker
        self.definitions = dict(checker.records, **checker.enums)
        self.enum_definitions = tuple(checker.enums.values())
        self.parameters = {}
        self.instances = InstanceRegistry()
        self.abstract_instances = 0

    def ensure_standard_enum(self, name):
        from .standard_enums import STANDARD_ENUM_IDS, enum_declaration
        if name in STANDARD_ENUM_IDS and name not in self.definitions:
            declaration, parameters = enum_declaration(name)
            self.definitions[name] = declaration
            self.parameters[name] = parameters
        return name

    def canonical_name(self, name, token, scope=None):
        scope = self.checker.type_scope if scope is None else scope
        if name in scope or name in PRIMITIVES or name in self.definitions or name == CORE_PHANTOM_DATA:
            return name
        from .standard_enums import STANDARD_ENUM_IDS
        if name in STANDARD_ENUM_IDS:
            return self.ensure_standard_enum(name)
        if isinstance(name, str) and '::' in name and name.split('::', 1)[0] in scope:
            raise token.error('associated types on generic parameters are not implemented')
        resolution = self.checker.module_resolution
        if resolution is not None:
            return self.ensure_standard_enum(resolution.type_name(name, self.checker.current_module, token))
        from .standard_enums import STANDARD_ENUM_TYPES
        contract = STANDARD_ENUM_TYPES.get(name)
        if (contract is not None and self.checker.standard_markers.policy.standard_prelude_path is not None
                and not any(trait.token.text == name for trait in self.checker.traits.declarations)):
            return self.ensure_standard_enum(contract.identity)
        return name

    def unshadowed_primitive(self, spelling, token, scope=None, *, allow_module=False):
        """Ask the scoped namespace before choosing a built-in type."""
        scope = self.checker.type_scope if scope is None else scope
        if spelling in scope:
            return False
        resolution = self.checker.module_resolution
        if resolution is None:
            return (spelling not in self.definitions
                    and not any(trait.token.text == spelling for trait in self.checker.traits.declarations))
        binding = resolution.resolve(spelling, "type", self.checker.current_module, token,
                                     _optional_final=True)
        # A module can be a qualified path prefix, but cannot itself be the
        # bare type of a value. This fallback never resolves a qualified path
        # and never overrides a nominal, trait, or generic parameter.
        return binding is None or (allow_module and isinstance(binding.syntax, (Module, CrateSelfAlias)))

    def primitive_str(self, token, scope=None):
        return self.unshadowed_primitive("str", token, scope)

    def normalize(self, ty, token, scope=None, *, placeholder_context=None):
        scope = self.checker.type_scope if scope is None else scope
        bounded_type(ty, token)
        if ty == "_":
            if placeholder_context is None:
                raise token.error("unsupported Rust type '_': inferred type placeholders are implemented only in function/method call type arguments, local annotations, struct/enum constructors and ordinary enum patterns")
            from .semantics import InferredType
            return InferredType(token, description=placeholder_context + " type placeholder")
        if isinstance(ty, FixedArrayType):
            from .arrays import length_value
            return FixedArrayType(self.normalize(ty.element, token, scope, placeholder_context=placeholder_context),
                                  length_value(self.checker, ty.length, token))
        if isinstance(ty, TupleType):
            return TupleType(tuple(self.normalize(t, token, scope, placeholder_context=placeholder_context)
                                   for t in ty.elements))
        if ty == STATIC_STR or is_borrowed_str(ty):
            return ty  # concrete generic replay: already in the internal pointee namespace
        if (isinstance(ty, SharedReference) and ty.referent == "str"
                and self.primitive_str(token, scope)):
            if ty.mutable:
                raise token.error("mutable str references and writable UTF-8 views are not implemented")
            if is_static_str(ty):
                return STATIC_STR
            return SharedReference(STR_POINTEE, False, ty.lifetime)
        if isinstance(ty, DynTrait):
            if ty.resolved:
                return ty
            if ty.trait.split("::", 1)[0] in scope:
                raise token.error("generic parameters cannot name a trait object principal")
            resolution = self.checker.module_resolution
            trait = (resolution.trait_name(ty.trait, self.checker.current_module, token)
                     if resolution is not None else ty.trait)
            if not any(item.token.text == trait for item in self.checker.traits.declarations):
                raise token.error("trait objects require a declared local principal trait")
            return DynTrait(trait, True)
        if isinstance(ty, SliceType):
            raise (ty.token or token).error(SLICE_GAP)
        if isinstance(ty, QualifiedType):
            owner = self.normalize(ty.owner, token, scope, placeholder_context=placeholder_context)
            return self.checker.traits.qualified_type(owner, ty.trait, ty.member, token, scope)
        if isinstance(ty, SharedReference):
            return SharedReference(self.normalize(ty.referent, token, scope, placeholder_context=placeholder_context),
                                   ty.mutable, ty.lifetime)
        if isinstance(ty, TypeApplication):
            lifetimes = ty.lifetimes
            ty = TypeApplication(self.canonical_name(ty.name, token, scope), ty.arguments)
            if ty.name == CORE_PHANTOM_DATA:
                if len(ty.arguments) != 1 or lifetimes:
                    raise token.error("PhantomData expects exactly one type argument and no lifetime arguments")
                argument = self.normalize(ty.arguments[0], token, scope,
                                          placeholder_context=placeholder_context)
                self.check_phantom_argument(argument, token)
                return TypeApplication(CORE_PHANTOM_DATA, (argument,))
            if ty.name in scope or ty.name in PRIMITIVES:
                raise token.error("generic arguments require a named generic data declaration")
            declaration = self.definitions.get(ty.name)
            if declaration is None:
                raise token.error(f"unsupported Rust type {ty.name!r}")
            if len(lifetimes) > len(declaration.lifetime_parameters):
                raise token.error(f"{ty.name} takes {len(declaration.lifetime_parameters)} lifetime arguments "
                                  f"but {len(lifetimes)} were supplied (rustc E0107)")
            if lifetimes and not self.checker.externally_checked:
                # Owned regions (stage 6): one lifetime on a data type without
                # type parameters; a value of it has one region slot.
                if len(declaration.lifetime_parameters) != 1 or declaration.type_parameters:
                    raise token.error("lifetime arguments of data types with several lifetimes or with type "
                                      "parameters need region inference, which is not implemented")
                for lifetime in lifetimes:
                    self.checker.require_lifetime(lifetime, token)
            if len(lifetimes) > len(declaration.lifetime_parameters):
                raise token.error(f"{ty.name} takes {len(declaration.lifetime_parameters)} lifetime arguments "
                                  f"but {len(lifetimes)} were supplied (rustc E0107)")
            if not ty.arguments and not declaration.type_parameters:
                # Only lifetimes were written: after the actual check they are
                # erased, leaving the plain nominal type.
                return ty.name
            if len(ty.arguments) != len(declaration.type_parameters):
                raise token.error(f"generic argument count mismatch for {ty.name}")
            arguments = tuple(self.normalize(t, token, scope, placeholder_context=placeholder_context)
                              for t in ty.arguments)
            for argument in arguments:
                self.checker.standard_markers.require_sized(argument, token)
            return TypeApplication(ty.name, arguments)
        if isinstance(ty, TypeParameter):
            return ty
        if ty in scope:
            return scope[ty]
        if isinstance(ty, ClosureType):
            return ty
        if isinstance(ty, str) and ty.count('::') == 1:
            base, member = ty.split('::')
            if isinstance(scope.get(base), TypeParameter):
                return self.checker.traits.solver.path(scope[base], member, token)
        if ty in PRIMITIVES or ty in (RUST_CHAR, RUST_U8):
            return ty
        if ty == 'u8' and self.unshadowed_primitive('u8', token, scope, allow_module=True):
            return RUST_U8
        if ty == 'char' and ty not in self.definitions:
            resolution = self.checker.module_resolution
            if resolution is None or resolution.resolve('char', 'type', self.checker.current_module,
                                                        token, _optional_final=True) is None:
                return RUST_CHAR
        ty = self.canonical_name(ty, token, scope)
        if ty == CORE_PHANTOM_DATA:
            raise token.error("PhantomData requires one type argument")
        declaration = self.definitions.get(ty)
        if declaration is None:
            raise token.error(f"unsupported Rust type {ty!r}")
        if declaration.type_parameters:
            raise token.error(f"generic type {ty} requires explicit type arguments; constructor inference is not implemented")
        return ty

    def check_phantom_argument(self, argument, token):
        # PhantomData is a lifetime/ownership marker in Rust, not merely an
        # unused field. Until dropck/variance/auto-trait rules are owned, the
        # admitted payloads must be region-free. Type parameters are checked
        # again at concrete substitution, not assumed to be Copy.
        from .call_inference import partial
        pending = [argument]
        while pending:
            item = partial(pending.pop())
            if isinstance(item, SharedReference) or item == STATIC_STR:
                raise token.error("PhantomData reference/lifetime payloads require owned drop-check and variance analysis")
            name = item.name if isinstance(item, TypeApplication) else item
            declared = self.definitions.get(name)
            if declared is not None and declared.lifetime_parameters:
                raise token.error("PhantomData reference/lifetime payloads require owned drop-check and variance analysis")
            pending.extend(children(item))

    def elided_field_lifetimes(self, declaration, raw):
        """A data type's lifetime cannot be elided in a field (rustc E0106)."""
        declared = {item.text for item in declaration.lifetime_parameters} | {"'static"}
        pending = list(raw)
        while pending:
            ty = pending.pop()
            if isinstance(ty, SharedReference):
                if ty.lifetime == "'_":
                    raise declaration.token.error("`'_` cannot be used in a field type (rustc E0637)")
                if ty.lifetime is not None and ty.lifetime not in declared:
                    raise declaration.token.error(f"use of undeclared lifetime name `{ty.lifetime}` (rustc E0261)")
                pending.append(ty.referent)
            elif isinstance(ty, (TupleType, FixedArrayType)):
                pending.extend(ty.elements if isinstance(ty, TupleType) else (ty.element,))
            elif isinstance(ty, (str, TypeApplication)):
                name = ty.name if isinstance(ty, TypeApplication) else ty
                nested = self.definitions.get(name)
                written = ty.lifetimes if isinstance(ty, TypeApplication) else ()
                if nested is not None and nested.lifetime_parameters and len(written) < len(nested.lifetime_parameters):
                    raise declaration.token.error(f"missing lifetime specifier: field type {name} needs its "
                                                  "lifetime written (E0106)")
                if "'_" in written:
                    raise declaration.token.error("`'_` cannot be used in a field type (rustc E0637)")
                if isinstance(ty, TypeApplication):
                    pending.extend(ty.arguments)

    def normalize_owner(self, implementation, token, scope):
        """An impl's self type, in the impl's own lifetime scope."""
        checker = self.checker
        previous = checker.signature_lifetimes
        checker.signature_lifetimes = {item.text for item in implementation.lifetime_parameters}
        try:
            return self.normalize(implementation.owner, token, scope)
        finally:
            checker.signature_lifetimes = previous

    def enum_constructor_type(self, owner, token):
        """Fresh holes belong to a constructor use, never a bare type name."""
        if isinstance(owner, str):
            owner = self.canonical_name(owner, token)
            declaration = self.definitions.get(owner)
            if (owner not in self.checker.type_scope
                    and isinstance(declaration, Enumeration) and declaration.type_parameters):
                owner = TypeApplication(owner, ("_",) * len(declaration.type_parameters))
        return self.normalize(owner, token, placeholder_context="enum constructor")

    def prepare(self):
        # Standard enum declarations may be materialized when a source type
        # first mentions them. Their canonical symbolic payloads are already checked.
        for name, declaration in tuple(self.definitions.items()):
            if (declaration.lifetime_parameters and not self.checker.externally_checked
                    and (len(declaration.lifetime_parameters) != 1 or declaration.type_parameters)):
                # One lifetime parameter is owned (stage 6, a value has one
                # region slot); several, or lifetimes beside type parameters,
                # need region inference across type arguments.
                raise declaration.lifetime_parameters[0].error(
                    "several lifetime parameters, or lifetimes beside type parameters, on data declarations "
                    "need region inference, which is not implemented")
            if declaration.outlives_bounds and not self.checker.externally_checked:
                # Region constraints only: proven by the actual check, then erased.
                raise declaration.outlives_bounds[0][1][0].error(
                    "outlives bounds on data declarations require a matching external rustc check record")
            if declaration.item_identity is not None:
                self.checker.current_module = declaration.item_identity.module
            scope = {}
            for index, parameter in enumerate(declaration.type_parameters):
                if parameter.text in scope:
                    raise parameter.error("duplicate generic parameter")
                if parameter.text in PRIMITIVES:
                    raise parameter.error("generic parameters shadowing primitive names are not implemented")
                scope[parameter.text] = TypeParameter(name, index, parameter.text)
            self.parameters[name] = tuple(scope.values())
            raw = ([t for fields in declaration.payloads.values() for t in fields]
                   if isinstance(declaration, Enumeration) else [t for _, t in declaration.fields])
            if not self.checker.externally_checked:
                self.elided_field_lifetimes(declaration, raw)
            if declaration.lifetime_parameters and not self.checker.externally_checked:
                parameter = declaration.lifetime_parameters[0]
                if parameter.text not in written_lifetimes(raw):
                    raise parameter.error(f"lifetime parameter `{parameter.text}` is never used (rustc E0392)")
            previous = self.checker.signature_lifetimes
            self.checker.signature_lifetimes = {token.text for token in declaration.lifetime_parameters}
            try:
                if isinstance(declaration, Enumeration):
                    declaration.payloads = {
                        variant: tuple(self.normalize(t, declaration.token, scope) for t in fields)
                        for variant, fields in declaration.payloads.items()
                    }
                else:
                    declaration.fields = [(field, self.normalize(t, field, scope))
                                          for field, t in declaration.fields]
            finally:
                self.checker.signature_lifetimes = previous
            if isinstance(declaration, Enumeration):
                fields = [t for types in declaration.payloads.values() for t in types]
            else:
                names = [field.text for field, _ in declaration.fields]
                if len(set(names)) != len(names):
                    raise declaration.token.error("duplicate struct field")
                if not names and not declaration.unit_struct:
                    raise declaration.token.error("zero-field structs are not implemented")
                fields = [t for _, t in declaration.fields]
            pending, used = list(fields), set()
            while pending:
                ty = pending.pop()
                if isinstance(ty, TypeParameter):
                    used.add(ty)
                pending.extend(children(ty))
            for parameter in scope.values():
                if parameter not in used:
                    raise declaration.token.error(f"unused generic parameter {parameter.name!r}")
        # Keep templates out of the concrete storage tables. They are checked
        # below even when no function or constructor ever requests an instance.
        self.checker.records = {n: d for n, d in self.checker.records.items() if not d.type_parameters}
        self.checker.enums = {n: d for n, d in self.checker.enums.items() if not d.type_parameters}

    def specialized_fields(self, ty):
        name = ty.name if isinstance(ty, TypeApplication) else ty
        declaration = self.definitions[name]
        bindings = dict(zip(self.parameters[name], ty.arguments)) if isinstance(ty, TypeApplication) else {}
        raw = ([t for fields in declaration.payloads.values() for t in fields]
               if isinstance(declaration, Enumeration) else [t for _, t in declaration.fields])
        return tuple(substitute(t, bindings) for t in raw)

    def specialized_payload(self, ty, variant):
        name = ty.name if isinstance(ty, TypeApplication) else ty
        fields = self.definitions[name].payloads.get(variant)
        if fields is None:
            return None
        bindings = dict(zip(self.parameters[name], ty.arguments)) if isinstance(ty, TypeApplication) else {}
        return tuple(substitute(field, bindings) for field in fields)

    def check_layouts(self):
        for name, declaration in self.definitions.items():
            start = TypeApplication(name, self.parameters[name]) if self.parameters[name] else name
            budget = MAX_LAYOUT_STEPS

            def visit(ty, stack=(), aggregate=False):
                nonlocal budget
                budget -= 1
                if budget < 0 or len(stack) > 32:
                    raise declaration.token.error("recursive/growing generic layout exceeds implementation limit")
                bounded_type(ty, declaration.token)
                if isinstance(ty, TypeParameter) or ty in PRIMITIVES or ty in (STATIC_STR, RUST_CHAR, RUST_U8):
                    return  # A `&'static str` field stores literal data only.
                if isinstance(ty, SharedReference):
                    if len(stack) == 1:  # a direct field; nested declarations check their own
                        self.checker.reference_field(declaration, ty, aggregate)
                    return
                if isinstance(ty, FixedArrayType):
                    visit(ty.element, stack, True)
                    return
                if isinstance(ty, TupleType):
                    for element in ty.elements:
                        visit(element, stack, True)
                    return
                if isinstance(ty, TypeApplication) and ty.name == CORE_PHANTOM_DATA:
                    # Check the logical argument for well-formedness including
                    # recursion/variance boundaries, never as physical fields.
                    self.check_phantom_argument(ty.arguments[0], declaration.token)
                    visit(ty.arguments[0], stack, True)
                    return
                if ty in stack:
                    raise declaration.token.error("recursive aggregate has infinite size")
                nested = self.definitions.get(ty.name if isinstance(ty, TypeApplication) else ty)
                if len(stack) == 1 and nested is not None and nested.lifetime_parameters:
                    self.checker.region_field(declaration, nested, aggregate)
                for field in self.specialized_fields(ty):
                    visit(field, stack + (ty,))

            visit(start)

    def instantiate(self, ty, token):
        if not isinstance(ty, TypeApplication):
            return ty
        bounded_type(ty, token)
        if ty.name == CORE_PHANTOM_DATA:
            return ty
        declaration = self.definitions[ty.name]
        # Declaration identity, not equal physical layout, owns each instance.
        key = (id(declaration), ty.arguments)
        entry = self.instances.get(key)
        if entry is None:
            if abstract_type(ty):
                self.abstract_instances += 1
                if self.abstract_instances > MAX_ABSTRACT_INSTANCES:
                    raise token.error("generic data types over type parameters exceed implementation limit (4096)")
            elif len(self.instances) - self.abstract_instances >= MAX_INSTANCES:
                raise token.error("generic data instances exceed implementation limit (128)")
            entry = self.instances.request(key, ty, token)
        # Data declarations are needed immediately for field/move checking.
        # The same session-owned scheduler serves C++'s deferred function work;
        # finite Rust storage was checked separately, not inferred from states.
        self.instances.drain(self._materialize)
        return entry.value

    def _materialize(self, entry):
        ty = entry.value
        declaration = self.definitions[ty.name]
        bindings = dict(zip(self.parameters[ty.name], ty.arguments))
        if isinstance(declaration, Enumeration):
            instance = replace(declaration, type_parameters=(),
                               discriminants=dict(declaration.discriminants),
                               payloads={v: tuple(substitute(t, bindings) for t in fields)
                                         for v, fields in declaration.payloads.items()})
            self.checker.enums[ty] = instance
        else:
            instance = replace(declaration, type_parameters=(),
                               fields=[(f, substitute(t, bindings)) for f, t in declaration.fields])
            self.checker.records[ty] = instance
        return instance

    def path_type(self, path, token, expected=None, *, allow_inferred=False):
        if allow_inferred and isinstance(path, TypeApplication):
            # Explicit pattern holes contribute constraints just like payload
            # patterns. Their slots must unify with the scrutinee before any
            # concrete nominal instance is registered by whole-body checking.
            return self.normalize(path, token, placeholder_context="enum pattern")
        if isinstance(path, str):
            path = self.canonical_name(path, token)
        # A pattern inherits the scrutinee's known nominal owner and shares
        # its unresolved slots. Payload/arm constraints can still solve them;
        # do not normalize fresh holes or register an unfinished instance.
        if (isinstance(expected, TypeApplication) and path == expected.name
                and path in self.definitions and self.definitions[path].type_parameters):
            if allow_inferred and path not in self.checker.type_scope:
                self.checker.valid_type(expected, token, semantic_regions=True)
                return expected
            if not allow_inferred:
                from .call_inference import pending_integer
                if pending_integer(expected):
                    raise token.error("matching an unresolved inferred generic type requires later pattern constraints, which is not implemented")
            path = expected
        return self.instantiate(self.normalize(path, token), token)
