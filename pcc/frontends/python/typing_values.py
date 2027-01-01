"""The names of ``typing`` that a module uses as values.

An annotation is resolved at compile time, so ``from typing import Optional``
binds nothing. Where a program evaluates the name instead (``Handler =
Callable[[int], str]``, ``get_args(Mode)``, the annotations that a reader of
``__annotations__`` asks for), it needs the object. The owned modules in
VALUE_MODULES define them; the import scan puts those a source can need into
the program (pipeline_import_scan).

``lower_typing_values`` rewrites such a use to a module global of its own and
imports the object into it at the top of the module. The import of ``typing``
stays, so annotations and class bases keep their compile-time meaning. When
the module binds the name a second time (``except ImportError: Literal =
None``) or lists it in ``__all__``, the import itself fetches the object
under its own name. ``from typing import *`` stands for the names that the
module mentions, and ``getattr(typing, "Optional")`` for ``typing.Optional``.

Where a program uses the module ``typing`` itself (``getattr(typing, name)``,
``dir(typing)``, ``typing.__all__``), it reads a module global that holds the
module object of pcc/stdlib/typing.py. The import scan then puts every owned
module into the program.

Generic, Protocol, TypeVar and TYPE_CHECKING have lowerings of their own. The
first three are fetched like the others when the module also defines a class or
a function of the name (``else: class TypeVar: ...``), as typing_extensions
does. A
call ``cast(T, value)`` evaluates both operands and returns the second one,
and ``@final`` puts ``__final__`` into the body of its class.

The lifter drops an ``@overload`` stub that a later def of its block replaces
(method_decorators.drop_superseded_overloads), except in a module that names
get_overloads or clear_overloads (py_parse._Module.keeps_overloads). The
decorator is applied to every stub that is left.
"""

from __future__ import annotations

from pcc.frontends.python.builtin_function_values import module_bound_names
from pcc.frontends.python.class_body_statements import is_run_function
from pcc.frontends.python.codegen.module_block_definitions import map_statement_blocks
from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value, _py_ast_node_replace
from pcc.frontends.python.type_parameter_names import typing_value
from pcc.frontends.python.py_ast import (
    Arg, Assign, Attr, BoolLit, BoolType, Call, ClassDef, ClassType, Delete, DynType, ExceptHandler, For, FuncDef,
    Global, If, Import, ImportFrom, ListExpr, Module, Name, Nonlocal, StrLit, StrType, Subscript, TupleExpr, Type,
)

_DYN = DynType(name="dyn")
FORMS = "_typing_forms"
DICTS = "_typing_dicts"
_TYPE_CHECKING = "TYPE_CHECKING"
# Both provider discovery and class creation need these actual aliases.
# Their __mro_entries__ supplies the ABC and, where required, Generic.
_ABC_ALIASES = (
    "AbstractSet", "AsyncGenerator", "AsyncIterable", "AsyncIterator", "Awaitable", "Callable", "Collection",
    "Container", "Coroutine", "Generator", "Hashable", "ItemsView", "Iterable", "Iterator", "KeysView",
    "Mapping", "MappingView", "MutableMapping", "MutableSequence", "MutableSet", "Reversible", "Sequence",
    "Sized", "ValuesView",
)

_PROTOCOL_MODULE_CLASSES = (
    "BinaryIO", "IO",
    "SupportsAbs", "SupportsBytes", "SupportsComplex", "SupportsFloat", "SupportsIndex", "SupportsInt", "SupportsRound",
    "TextIO",
)

# Class creation must evaluate the subscript before calling __mro_entries__.
# A special form can raise a catchable TypeError there, or supply a real
# base, as Annotated[Owner, ...] does.
_SPECIAL_FORMS = (
    "Annotated", "ClassVar", "Final", "Literal", "LiteralString", "Never", "NoReturn", "NotRequired",
    "Optional", "ReadOnly", "Required", "Self", "TypeAlias", "TypeForm", "TypeGuard", "TypeIs",
)


# The private names that packages read, typing_extensions above all: each
# class can be a base, as in CPython (``class Alias(typing._GenericAlias, _root=True)``).
_PRIVATE_CLASSES = {
    "_typing": ("_BaseGenericAlias", "_Final", "_GenericAlias", "_ProtocolMeta", "_SpecialForm"),
    FORMS: ("_AnnotatedAlias", "_LiteralGenericAlias", "_SpecialGenericAlias"),
    DICTS: ("_TypedDictMeta",),
    "_typing_hints": ("_UnionGenericAlias",),
    "_typing_params": ("_ConcatenateGenericAlias", "_UnpackGenericAlias"),
    "_typing_tuples": ("NamedTupleMeta",),
}
_PRIVATE_VALUES = {
    "_typing": ("EXCLUDED_ATTRIBUTES", "_get_protocol_attrs", "_type_check", "_type_convert", "_type_repr"),
    "_typing_cache": ("_tp_cache",),
    FORMS: ("GenericAlias", "_ASSERT_NEVER_REPR_MAX_LENGTH", "_overload_dummy"),
    "_typing_hints": ("_eval_type",),
}


def _value_modules() -> dict:
    result = {}
    for owner, names in (
        (FORMS, _SPECIAL_FORMS + (
            "Any", "AnyStr", "Dict", "FrozenSet", "List", "NewType", "Set", "Text", "Tuple", "Type", "Union",
            "assert_never", "assert_type", "cast", "clear_overloads", "dataclass_transform", "disjoint_base", "final",
            "get_args", "get_origin", "get_overloads", "no_type_check", "overload", "override", "reveal_type",
        )),
        ("_typing", ("ForwardRef", "NoDefault", "TypeAliasType")),
        ("_typing_aliases", _ABC_ALIASES),
        ("_typing_collections", ("ChainMap", "Counter", "DefaultDict", "Deque", "OrderedDict")),
        ("_typing_contexts", ("AsyncContextManager", "ContextManager")),
        (DICTS, ("NoExtraItems", "TypedDict", "is_typeddict")),
        ("_typing_hints", ("evaluate_forward_ref", "get_type_hints")),
        ("_typing_params", (
            "Concatenate", "ParamSpec", "ParamSpecArgs", "ParamSpecKwargs", "TypeVarTuple", "Unpack",
        )),
        ("_typing_patterns", ("Match", "Pattern")),
        ("_typing_tuples", ("NamedTuple",)),
        ("_typing_protocols", _PROTOCOL_MODULE_CLASSES + (
            "get_protocol_members", "is_protocol", "runtime_checkable",
        )),
    ):
        for name in names:
            result[name] = owner
    return result


def _private_modules() -> dict:
    result = {}
    for table in (_PRIVATE_CLASSES, _PRIVATE_VALUES):
        for owner in table:
            for name in table[owner]:
                result[name] = owner
    return result


_PUBLIC_MODULES = _value_modules()
# typing's name -> the owned module that defines its run-time object.
VALUE_MODULES = _PUBLIC_MODULES | _private_modules()
# Decorators that a program mostly does without: see typing_decorator_modules in pipeline_import_scan.
COMPILE_TIME_DECORATORS = ("final", "overload")
FINAL_MARK = "__final__"
# Resolve aliases through __mro_entries__ and inherit the actual IO and
# protocol classes with their abstract methods. Import discovery uses this too.
RUNTIME_BASES = _ABC_ALIASES + _PROTOCOL_MODULE_CLASSES + _SPECIAL_FORMS + (
    "AsyncContextManager", "ContextManager",
    "ChainMap", "Counter", "DefaultDict", "Deque", "Dict", "FrozenSet", "List", "OrderedDict", "Set", "Tuple", "Type",
) + tuple(name for owner in _PRIVATE_CLASSES for name in _PRIVATE_CLASSES[owner])

_CONTAINER_ALIASES = ("Dict", "FrozenSet", "List", "Set", "Tuple", "Type")


def is_typing_alias(qualified: str) -> bool:
    """Whether ``module.name`` is an alias of typing for a class
    (``typing.Iterable``, CPython's typing._BaseGenericAlias) where a module
    imports it from, which lower_typing_values chose."""
    module, _dot, name = qualified.rpartition(".")
    owner = VALUE_MODULES.get(name, "")
    if module != "typing" and module != owner or not owner:
        return False
    if owner == FORMS:
        return name in _CONTAINER_ALIASES
    return owner in ("_typing_aliases", "_typing_collections", "_typing_contexts", "_typing_patterns")


# A call of one of these passes the name of the calling module along.
_FUNCTIONAL_FORMS = {
    "NamedTuple": "_functional_named_tuple", "NewType": "_new_type", "TypedDict": "_functional_typed_dict",
}
_FUNCTION_MODULES = {
    "_functional_named_tuple": "_typing_tuples", "_functional_typed_dict": DICTS, "_new_type": FORMS,
}
# A call of one of these gets it as the argument ``_module``, for the object's
# ``__module__``.
_MADE_IN_MODULE = ("ParamSpec", "TypeAliasType", "TypeVar", "TypeVarTuple")
# The names with lowerings of their own that are objects, and their module.
_OWN_LOWERINGS = ("Generic", "Protocol", "TypeVar")
_OWN_MODULE = "_typing"
# The global that holds the module itself.
_MODULE = "_pcc_typing_module"
# What ``from typing import *`` binds.
STAR_NAMES = frozenset(_PUBLIC_MODULES) | frozenset(_OWN_LOWERINGS) | {_TYPE_CHECKING}


class _Uses:
    """What a module does with the names of typing."""

    def __init__(self):
        self.names = {}     # local name -> typing's name
        self.modules = set()  # local names of the module itself
        self.bound = set()  # names that something else binds
        self.read = set()   # local names read outside annotations
        self.listed = set()  # the strings of ``__all__``
        self.keeps_final = False  # whether ``@final`` marks a function


def _walk(node, uses, visit) -> None:
    if isinstance(node, (list, tuple)):
        for item in node:
            visit(item, uses)
        return
    if node is None or isinstance(node, (str, int, float, bool, bytes)):
        return
    for field in _py_ast_field_names(node):
        if field != "span" and field != "ty":
            visit(_py_ast_field_value(node, field, None), uses)


def _find_imports(node, uses) -> None:
    if isinstance(node, ImportFrom):
        if node.module == "typing" and not node.level:
            for imported, alias in node.names:
                uses.names[alias or imported] = imported
        return
    if isinstance(node, Import):
        for module, alias in node.names:
            if module == "typing":
                uses.modules.add(alias or module)
        return
    if isinstance(node, (list, tuple)) or not isinstance(node, (Name, Attr, Call, Type)):
        _walk(node, uses, _find_imports)


def _find_definitions(body, defined) -> None:
    """Add the names of the class and def statements of a module."""
    for statement in body:
        if isinstance(statement, (ClassDef, FuncDef)):
            defined.add(statement.name)
        else:
            map_statement_blocks(statement, lambda block: _find_definitions(block, defined) or block)


def _without_typing(body) -> list:
    """The statements of one scope without the imports of typing."""
    result = []
    for statement in body:
        if isinstance(statement, Import):
            names = tuple(binding for binding in statement.names if binding[0] != "typing")
            if names:
                result.append(Import(statement.span, names))
        elif isinstance(statement, (FuncDef, ClassDef)):
            result.append(statement)
        else:
            result.append(map_statement_blocks(statement, _without_typing))
    return result


def _find_shared_modules(body, parameters, found) -> None:
    """Add the names that a scope binds to typing and to something else."""
    imported = set()
    outside = set()  # names that belong to a scope around this one
    inner = []

    def look(node, _uses) -> None:
        if isinstance(node, Import):
            for module, alias in node.names:
                if module == "typing":
                    imported.add(alias or module)
        elif isinstance(node, (Global, Nonlocal)):
            outside.update(node.names)
        elif isinstance(node, (FuncDef, ClassDef)):
            inner.append(node)
        elif isinstance(node, (list, tuple)) or not isinstance(node, (Name, Attr, Call, Type)):
            _walk(node, None, look)

    look(body, None)
    if imported:
        others = module_bound_names(_without_typing(body))
        others.update(parameters, outside)
        found |= imported & others
    for definition in inner:
        names = [arg.name for arg in definition.args] if isinstance(definition, FuncDef) else ()
        _find_shared_modules(definition.body, names, found)


def _bind_target(target, uses) -> None:
    if isinstance(target, Name):
        uses.bound.add(target.ident)
        return
    if isinstance(target, (Attr, Subscript)):
        _find_uses(target, uses)
        return
    _walk(target, uses, _bind_target)


def _typing_name(node, uses) -> str:
    """typing's name that ``node`` names, or ""."""
    if isinstance(node, Name):
        return uses.names.get(node.ident, "")
    if isinstance(node, Attr) and isinstance(node.obj, Name) and node.obj.ident in uses.modules:
        return node.name
    return ""


def _keeps_compile_time_base(base, uses) -> bool:
    name = _typing_name(base.obj if isinstance(base, Subscript) else base, uses)
    return bool(name) and name not in RUNTIME_BASES


def _takes_type_parameters(base, uses) -> bool:
    return isinstance(base, Subscript) and _typing_name(base.obj, uses) in ("Generic", "Protocol")


def cast_has_two_operands(node) -> bool:
    """Only two plain positional arguments can bypass the call binder."""
    if len(node.args) != 2 or node.kwargs:
        return False
    for argument in node.args:
        if (isinstance(argument, Call) and isinstance(argument.func, Name)
                and argument.func.ident in ("*", "**", "__starred__")):
            return False
    return True


def _find_uses(node, uses) -> None:
    if isinstance(node, Name):
        uses.read.add(node.ident)
        return
    if isinstance(node, Type):
        return
    if isinstance(node, Import):
        for module, alias in node.names:
            if module != "typing":
                uses.bound.add(alias or module.split(".")[0])
        return
    if isinstance(node, ImportFrom):
        if node.module != "typing" or node.level:
            for imported, alias in node.names:
                uses.bound.add(alias or imported)
        return
    if isinstance(node, Call) and _typing_name(node.func, uses) == "cast" and cast_has_two_operands(node):
        _find_uses(node.args, uses)
        return
    if isinstance(node, If) and _typing_name(node.cond, uses) == _TYPE_CHECKING:
        _find_uses(node.body, uses)
        _find_uses(node.else_body, uses)
        return
    if isinstance(node, Assign):
        for target in node.targets:
            _bind_target(target, uses)
            if isinstance(target, Name) and target.ident == "__all__" and isinstance(
                    node.value, (ListExpr, TupleExpr)):
                for item in node.value.elems:
                    if isinstance(item, StrLit):
                        uses.listed.add(item.value)
        _find_uses(node.value, uses)
        return
    if isinstance(node, For):
        _bind_target(node.target, uses)
    elif isinstance(node, (FuncDef, ClassDef)):
        uses.bound.add(node.name)
        for decorator in node.decorators:
            if not _is_compile_time_decorator(decorator, uses):
                _find_uses(decorator, uses)
        if isinstance(node, ClassDef):
            for base in node.bases:
                if not _keeps_compile_time_base(base, uses):
                    _find_uses(base, uses)
                elif _takes_type_parameters(base, uses):
                    _find_uses(base.idx, uses)
            for _keyword, value in node.keywords:
                _find_uses(value, uses)
        else:
            _find_uses(node.args, uses)
        _find_uses(node.body, uses)
        return
    elif isinstance(node, (Arg, ExceptHandler)) and node.name:
        uses.bound.add(node.name)
    _walk(node, uses, _find_uses)


class _Scope:
    """What the names of a module or a function mean: ``typing`` has those that only its imports among the
    statements bind, ``other`` those that something else binds."""

    def __init__(self, body, parameters=()):
        self.body, self.parameters = body, parameters
        self.names, self.modules = {}, set()
        self.other = None

    def find(self) -> None:
        found = _Uses()
        others = []
        for statement in self.body:
            if isinstance(statement, ImportFrom) and statement.module == "typing" and not statement.level:
                _find_imports(statement, found)
            elif isinstance(statement, Import) and statement.names[0][0] == "typing" and len(statement.names) == 1:
                _find_imports(statement, found)
            else:
                others.append(statement)
        self.names, self.modules = found.names, found.modules
        self.other = module_bound_names(others)
        self.other.update(self.parameters)
        for statement in others:
            if isinstance(statement, (Global, Nonlocal)):
                self.other.difference_update(statement.names)

    def type_checking(self, node):
        """Whether an expression is typing.TYPE_CHECKING, None if another scope has the name."""
        if self.other is None:
            self.find()
        owner = node.obj if isinstance(node, Attr) else node
        if owner.ident in self.other:
            return False
        if isinstance(node, Attr):
            if owner.ident in self.modules:
                return node.name == _TYPE_CHECKING
            return False if owner.ident in self.names else None
        if owner.ident in self.names:
            return self.names[owner.ident] == _TYPE_CHECKING
        return False if owner.ident in self.modules else None


class _Rewrite:
    def __init__(self, uses, body=()):
        self.uses = uses
        self.scopes = [_Scope(body)]  # The module and the functions around a node.
        self.values = {}  # local name -> the global to read instead
        self.fetched = {}  # local names that their import fetches
        self.imports = {}  # owned module -> its (name, alias) pairs
        self.reads_module = False
        # Names that something else binds in the same scope: at run time they
        # hold what was bound last, so an import of typing has to bind them.
        self.shared_modules = set()
        # The names that the code of a class body binds, while the node is in a class body that runs as a function: a
        # name there can come from the namespace of the class, and the lowerings of typing do not know it.
        self.class_code = None

    def is_type_checking(self, node) -> bool:
        """Whether an expression in the code of a class body is typing.TYPE_CHECKING."""
        if self.class_code is None or not (isinstance(node, Name) or (
                isinstance(node, Attr) and isinstance(node.obj, Name))):
            return False
        if (node.obj if isinstance(node, Attr) else node).ident in self.class_code:
            return False
        for scope in reversed(self.scopes):
            found = scope.type_checking(node)
            if found is not None:
                return found
        return False

    def want(self, name: str, local: str) -> str:
        owner = VALUE_MODULES.get(name) or _FUNCTION_MODULES[name]
        pairs = self.imports.setdefault(owner, [])
        if (name, local) not in pairs:
            pairs.append((name, local))
        return local

    def value(self, name: str, span):
        return Name(span, _DYN, self.want(name, typing_value(name)))

    def nodes(self, items):
        changed = False
        result = []
        for item in items:
            if isinstance(item, (Import, ImportFrom)):
                statements = self.import_from(item) if isinstance(item, ImportFrom) else self.import_modules(item)
                if len(statements) != 1 or statements[0] is not item:
                    changed = True
                result.extend(statements)
                continue
            replacement = self.node(item)
            if replacement is not item:
                changed = True
            result.append(replacement)
        if not changed:
            return items
        return tuple(result)

    def kept(self, nodes, keep):
        """``nodes`` rewritten, except those that ``keep`` leaves to the
        lowerings of their own."""
        changed = False
        result = []
        for node in nodes:
            replacement = node if keep(node, self.uses) else self.node(node)
            if replacement is not node:
                changed = True
            result.append(replacement)
        return tuple(result) if changed else nodes

    def bases(self, bases):
        """The bases of a class rewritten. Class lowering resolves a typing
        class among them; ``__orig_bases__`` holds the type arguments of
        Generic and Protocol, which are values."""
        changed = False
        result = []
        for base in bases:
            replacement = base
            if not _keeps_compile_time_base(base, self.uses):
                replacement = self.node(base)
            elif _takes_type_parameters(base, self.uses):
                index = self.node(base.idx)
                if index is not base.idx:
                    replacement = _py_ast_node_replace(base, {"idx": index})
            if replacement is not base:
                changed = True
            result.append(replacement)
        return tuple(result) if changed else bases

    def node(self, node):
        if isinstance(node, tuple):
            return self.nodes(node)
        if node is None or isinstance(node, (str, int, float, bool, bytes, Type)):
            return node
        if self.is_type_checking(node):
            return BoolLit(node.span, BoolType(name="bool"), False)
        if isinstance(node, Name):
            local = self.values.get(node.ident)
            if local is None:
                if node.ident in self.uses.modules:
                    self.reads_module = True
                    return Name(node.span, _DYN, _MODULE)
                return node
            return self.value(self.uses.names[node.ident], node.span)
        if isinstance(node, Attr):
            name = _typing_name(node, self.uses)
            if name == _TYPE_CHECKING:
                return BoolLit(node.span, BoolType(name="bool"), False)
            if name in VALUE_MODULES:
                return self.value(name, node.span)
            if name in STAR_NAMES:
                return node
        elif isinstance(node, Delete):
            targets = self.kept(node.targets, _is_name)
            return node if targets is node.targets else _py_ast_node_replace(node, {"targets": targets})
        changes = {}
        member = _member_read(node, self.uses)
        if member is not node:
            return self.node(member)
        if isinstance(node, Call):
            name = _typing_name(node.func, self.uses)
            if name == "cast" and cast_has_two_operands(node):
                args = self.nodes(node.args)
                return node if args is node.args else _py_ast_node_replace(node, {"args": args})
            function = _FUNCTIONAL_FORMS.get(name)
            if function is not None:
                function = self.value(function, node.span)
                return _py_ast_node_replace(node, {
                    "func": function,
                    "args": (Name(node.span, _DYN, "__name__"),) + self.nodes(node.args),
                    "kwargs": self.node(node.kwargs), "operand_order": (),
                })
            if name in _MADE_IN_MODULE and not (isinstance(node.func, Name) and node.func.ident in self.uses.bound):
                changes["kwargs"] = self.node(node.kwargs) + (("_module", Name(node.span, _DYN, "__name__")),)
                if node.operand_order:
                    changes["operand_order"] = tuple(node.operand_order) + (("kw", len(node.kwargs)),)
        elif (isinstance(node, If) and self.class_code is None
                and _typing_name(node.cond, self.uses) == _TYPE_CHECKING):
            changes["cond"] = node.cond
        elif isinstance(node, (FuncDef, ClassDef)):
            decorators = node.decorators
            if isinstance(node, ClassDef):
                changes["bases"] = self.bases(node.bases)
                decorators = tuple(item for item in decorators if _typing_name(item, self.uses) != "final")
                if len(decorators) != len(node.decorators):
                    changes["body"] = self.node(node.body) + (_final_mark(node.span),)
                else:
                    decorators = node.decorators
            changes["decorators"] = self.kept(decorators, _is_compile_time_decorator)
            if isinstance(node, FuncDef):
                outside = self.class_code
                self.class_code = None
                if is_run_function(node):
                    inside = _Uses()
                    _find_uses(node.body, inside)
                    self.class_code = inside.bound
                else:
                    self.scopes.append(_Scope(node.body, [arg.name for arg in node.args]))
                changes["body"] = self.node(node.body)
                if self.class_code is None:
                    self.scopes.pop()
                self.class_code = outside
        elif isinstance(node, Assign) and self.is_type_alias(node.annotation):
            changes["annotation"] = None
        changed = "annotation" in changes
        for field in _py_ast_field_names(node):
            if field == "span" or field == "ty":
                continue
            old = _py_ast_field_value(node, field, None)
            if field not in changes:
                changes[field] = self.node(old)
            if changes[field] is not old:
                changed = True
        if not changed:
            return node
        return _py_ast_node_replace(node, changes)

    def is_type_alias(self, annotation) -> bool:
        if not isinstance(annotation, ClassType):
            return False
        owner, dot, name = annotation.name.rpartition(".")
        if dot:
            return name == "TypeAlias" and owner in self.uses.modules
        return self.uses.names.get(name) == "TypeAlias"

    def import_modules(self, node) -> list:
        """The statements that ``import typing`` under a shared name becomes.

        The import itself stays: it tells the compiler what the name can mean."""
        result = []
        for binding in node.names:
            result.append(Import(node.span, (binding,)))
            local = binding[1] or binding[0]
            if binding[0] == "typing" and local in self.shared_modules:
                result.append(_bind_module(local, node.span))
        return result if len(result) > len(node.names) else [node]

    def import_from(self, node) -> list:
        """The statements that ``node`` becomes: what stays with typing, and
        an import from each owned module that has a fetched name."""
        if node.module != "typing" or node.level:
            return [node]
        kept = []
        fetched: dict = {}
        for imported, alias in node.names:
            if (alias or imported) in self.fetched:
                fetched.setdefault(VALUE_MODULES.get(imported, _OWN_MODULE), []).append((imported, alias))
            else:
                kept.append((imported, alias))
        if not fetched:
            return [node]
        result = []
        if kept:
            result.append(_py_ast_node_replace(node, {"names": tuple(kept)}))
        for owner in sorted(fetched):
            result.append(ImportFrom(node.span, owner, tuple(fetched[owner])))
        return result


def _bind_module(local: str, span):
    """``local`` bound to the module typing, which its import leaves to the compiler."""
    return Assign(span, (Name(span, _DYN, local),), Call(
        span, _DYN, Name(span, _DYN, "__import__"), (StrLit(span, StrType(name="str"), "typing"),), ()))


def _is_name(node, _uses) -> bool:
    return isinstance(node, Name)


def _is_compile_time_decorator(decorator, uses) -> bool:
    return _typing_name(decorator, uses) == "final" and not uses.keeps_final


def _final_mark(span):
    """What ``@final`` leaves on a class, in its body."""
    return Assign(span, (Name(span, _DYN, FINAL_MARK),), BoolLit(span, BoolType(name="bool"), True))


def _find_final_readers(node, uses) -> None:
    """Whether the module reads what ``@final`` records."""
    if isinstance(node, Attr) and node.name == FINAL_MARK or isinstance(node, StrLit) and node.value == FINAL_MARK:
        uses.keeps_final = True
    _walk(node, uses, _find_final_readers)


def _member_read(node, uses):
    """The Attr that ``getattr(typing, "Optional")`` stands for, or ``node``."""
    if (isinstance(node, Call) and isinstance(node.func, Name) and node.func.ident == "getattr"
            and "getattr" not in uses.bound and len(node.args) == 2 and not node.kwargs
            and isinstance(node.args[0], Name) and node.args[0].ident in uses.modules
            and isinstance(node.args[1], StrLit)):
        return Attr(node.span, node.ty, node.args[0], node.args[1].value)
    return node


def _imports_all(statement) -> bool:
    return (isinstance(statement, ImportFrom) and statement.module == "typing" and not statement.level
            and statement.names[0][0] == "*")


def _expand_star_imports(module: Module) -> Module:
    """``module`` with ``from typing import *`` naming what the module reads."""
    if not any(_imports_all(statement) for statement in module.body):
        return module
    uses = _Uses()
    _find_uses(module.body, uses)
    names = []
    for name in sorted(uses.read):
        if name in STAR_NAMES:
            names.append((name, None))
    body = []
    for statement in module.body:
        if not _imports_all(statement):
            body.append(statement)
        elif names:
            body.append(_py_ast_node_replace(statement, {"names": tuple(names)}))
    return _py_ast_node_replace(module, {"body": tuple(body)})


def lower_typing_values(module: Module) -> Module:
    """``module`` with its value uses of typing's names bound at run time."""
    module = _expand_star_imports(module)
    uses = _Uses()
    _find_imports(module.body, uses)
    if not uses.names and not uses.modules:
        return module
    from pcc.frontends.python.builtin_function_values import declares_raw_module

    if declares_raw_module(module):
        return module
    if "final" in uses.names.values() or uses.modules:
        _find_final_readers(module.body, uses)
    _find_uses(module.body, uses)
    rewrite = _Rewrite(uses, module.body)
    defined = set()
    if any(name in _OWN_LOWERINGS and local in uses.bound for local, name in uses.names.items()):
        _find_definitions(module.body, defined)
    for local, name in tuple(uses.names.items()):
        if name not in VALUE_MODULES:
            if name in _OWN_LOWERINGS and local in defined:
                rewrite.fetched[local] = True
                del uses.names[local]
            continue
        if local in uses.listed or local in uses.bound and local in uses.read:
            rewrite.fetched[local] = True
        elif local in uses.read:
            rewrite.values[local] = typing_value(name)
    shared = uses.modules & uses.bound
    if shared:
        _find_shared_modules(module.body, (), rewrite.shared_modules)
        uses.modules -= shared
    body = rewrite.nodes(module.body)
    if body is module.body:
        return module
    if not rewrite.imports and not rewrite.reads_module:
        return _py_ast_node_replace(module, {"body": body})
    imports = []
    span = module.body[0].span
    if rewrite.reads_module:
        imports.append(_bind_module(_MODULE, span))
    for owner in sorted(rewrite.imports):
        pairs = []
        for name, local in rewrite.imports[owner]:
            pairs.append((name, None if local == name else local))
        imports.append(ImportFrom(span, owner, tuple(pairs)))
    at = 0
    while at < len(body) and isinstance(body[at], ImportFrom) and body[at].module == "__future__":
        at += 1
    return _py_ast_node_replace(module, {"body": tuple(body[:at]) + tuple(imports) + tuple(body[at:])})
