"""Run production runtime function bodies inside host model tests.

One loading discipline for GC model tests, so a production change does not
need a stub copied into every model:

- A model names the production functions it exercises. Their same-module
  helpers come along by call, transitively: a refactor that adds or splits a
  private helper keeps the model running on the real helper. A double the
  model already bound keeps precedence over a pulled-in helper; a function
  the model names is always the production body.
- Cross-object entries a model does not exercise get one documented default
  in ``EXTERN_DEFAULTS`` instead of a stub in each model. A model's own
  double always wins.
- GC state globals start at the values ``freestanding_gc_state.py``
  declares (``gc_state_initial_values``); a model seeds its memory with them
  instead of failing on a global the production code began to read.
- A module's own ``define_*`` declarations run through the model's providers
  (``declare_module_globals``) instead of a copied list of names.
"""
from __future__ import annotations

import ast
import copy
from functools import lru_cache
from pathlib import Path


RUNTIME = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py"
GC_STATE_SOURCE = RUNTIME / "freestanding_gc_state.py"


# Defaults for cross-object entries that model tests do not exercise.
EXTERN_DEFAULTS = {
    # Ordinary host refcount models do not hold the actual collector TLS
    # drop scope. The active transfer is exercised by its own native tests.
    "pcc_gc_defer_last_drop": lambda value: 0,
    "pcc_thread_owns_stopped_world": lambda: 0,
    "pcc_gc_alloc_stage_thread_exit": lambda: None,
    # An exact object-family allocator cell keeps its object node in its
    # slab's record (pcc_allocator_object_node_record_*), indexed by one key
    # word. Model memory has no object slabs: every modeled object lies
    # outside them and keeps a pooled node in the object hash, the protocol
    # these models exercise. test_gc_object_node_records runs the records.
    "pcc_allocator_object_node_record_find": lambda ptr: 0,
    "pcc_allocator_granule_object_slot": lambda ptr: 0,
    "pcc_gc_object_node_is_record": lambda node: 0,
    "pcc_allocator_object_cell_span": lambda ptr: 0,
    "pcc_gc_granule_span": lambda ptr: 0,
    # An object cell's mark is a bit of its slab's GC page
    # (freestanding_gc_page_marks); every other object keeps its colour in
    # its header. Modeled objects are no cells: no page bit (-1), and colour
    # tests read the header.
    "pcc_gc_page_mark_set": lambda obj: -1,
    "pcc_gc_page_mark_test": lambda obj: -1,
    "pcc_gc_object_is_black": lambda obj, flags: 1 if (flags & 32) != 0 else 0,
    # Modeled objects have no logical zpage either.
    "pcc_gc_backend4_zpage_find": lambda obj: 0,
    # Likewise a thread's live-byte change (pcc_gc_live_bytes_note).
    "pcc_gc_live_bytes_flush": lambda: None,
    "pcc_gc_granule_is_object_start": lambda ptr: 0,
    # A modeled process has other threads, so each short way of a process with
    # one thread says no and the ordinary way goes on.
    "pcc_gc_counts_alone": lambda: 0,
    "pcc_publish_counts_alone": lambda: None,
    "pcc_gc_retain_alone": lambda value: 0,
    "pcc_gc_hold_alone": lambda value: 0,
    "pcc_gc_store_alone": lambda slot, value: 0,
    "pcc_class_attr_store_alone": lambda inst, name, value, site: 0,
    "pcc_list_append_alone": lambda lst, item: 0,
    "pcc_list_store_alone": lambda lst, index, item: 0,
    "pcc_class_attr_res_note_missing": lambda inst, name: None,
    "pcc_class_attr_res_note_class_read": lambda cls, name: None,
}
# Those that say no with NULL.
NULL_DEFAULTS = ("pcc_class_attr_load_alone", "pcc_class_attr_load_at", "pcc_list_item_alone", "pcc_list_pop_alone")


@lru_cache(maxsize=None)
def _module_functions(path: str) -> dict[str, ast.FunctionDef]:
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    return {
        node.name: node
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
    }


@lru_cache(maxsize=None)
def _module_constants(path: str) -> dict[str, ast.stmt]:
    """Module-level ``NAME: type = <literal>`` / ``NAME = <literal>``."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    constants = {}
    for node in tree.body:
        if (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            target, value = node.target.id, node.value
        elif (
            isinstance(node, ast.Assign)
            and len(node.targets) == 1
            and isinstance(node.targets[0], ast.Name)
        ):
            target, value = node.targets[0].id, node.value
        else:
            continue
        try:
            ast.literal_eval(value)
        except ValueError:
            continue
        constants[target] = node
    return constants


# What was derived from a module's bodies: key -> (its functions, answer).
_DERIVED = {}


def _derived(path, key, compute):
    """``compute()``, kept while ``path``'s cached functions stay the same.

    Model tests load the same bodies thousands of times. Clearing the
    ``_module_functions`` cache, as a test that rewrites a source does, also
    ends the use of every answer made from the earlier functions.
    """
    functions = _module_functions(str(path))
    kept = _DERIVED.get((str(path), key))
    if kept is None or kept[0] is not functions:
        kept = (functions, compute())
        _DERIVED[(str(path), key)] = kept
    return kept[1]


ABI_CONSTANTS_MODULE = "pcc.runtime.py.py_abi_constants"


@lru_cache(maxsize=None)
def _abi_constant_imports(path: str) -> dict[str, str]:
    """Local name -> generated name of what ``path`` imports from the
    generated object-ABI constants."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    return {
        alias.asname or alias.name: alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom) and node.module == ABI_CONSTANTS_MODULE
        for alias in node.names
    }


def _bind_abi_constants(path, names, namespace) -> None:
    """Bind the generated ABI constants ``names`` that the model left
    unbound: the bodies read the same layout the runtime compiles with."""
    if not names:
        return
    import importlib

    constants = importlib.import_module(ABI_CONSTANTS_MODULE)
    imported = _abi_constant_imports(str(path))
    for name in sorted(names):
        namespace.setdefault(name, getattr(constants, imported[name]))


def with_local_helpers(path, names) -> set[str]:
    """``names`` plus every same-module function they use, transitively:
    called, passed by name (a visitor callback), or named by its exported
    symbol in ``function_addr("...")`` (a callback address)."""
    names = frozenset(names)
    return set(_derived(path, ("helpers", names), lambda: _local_helpers(path, names)))


def _local_helpers(path, names) -> set[str]:
    functions = _module_functions(str(path))
    missing = set(names) - set(functions)
    assert not missing, f"{Path(path).name} defines no {sorted(missing)}"
    by_export = {
        _exported_name(node): name
        for name, node in functions.items()
        if _exported_name(node) is not None
    }
    selected: set[str] = set()
    pending = list(names)
    while pending:
        name = pending.pop()
        if name in selected:
            continue
        selected.add(name)
        for node in ast.walk(functions[name]):
            if (
                isinstance(node, ast.Name)
                and isinstance(node.ctx, ast.Load)
                and node.id in functions
            ):
                pending.append(node.id)
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "function_addr"
                and node.args
                and isinstance(node.args[0], ast.Constant)
                and node.args[0].value in by_export
            ):
                pending.append(by_export[node.args[0].value])
    return selected


def _exported_name(node: ast.FunctionDef):
    for decorator in node.decorator_list:
        if (
            isinstance(decorator, ast.Call)
            and isinstance(decorator.func, ast.Name)
            and decorator.func.id == "c_abi_export"
            and decorator.args
            and isinstance(decorator.args[0], ast.Constant)
        ):
            return decorator.args[0].value
    return None


# Namespace key recording which module bound each loaded constant.
_CONSTANT_OWNERS = "__runtime_body_model_constant_owners__"


class _RenameNames(ast.NodeTransformer):
    def __init__(self, renames):
        self.renames = renames

    def visit_Name(self, node):
        if node.id in self.renames:
            return ast.copy_location(
                ast.Name(id=self.renames[node.id], ctx=node.ctx), node
            )
        return node


def _bind_constants(path, names, namespace) -> dict[str, str]:
    """Bind ``path``'s literal constants ``names``; return body renames.

    Production constants are module-scoped, while a model runs bodies of
    several modules in one namespace. A name no one bound takes this
    module's value. A model's own binding, or this module's earlier one
    (possibly overridden by the model since), stays. When another module
    already bound the name to a different value, this module's bodies read
    their own value under a module-qualified name instead.
    """
    constants = _module_constants(str(path))
    owners = namespace.setdefault(_CONSTANT_OWNERS, {})
    module = str(path)
    renames = {}
    for name in sorted(names):
        value = ast.literal_eval(constants[name].value)
        owner = owners.get(name)
        if name not in namespace:
            namespace[name] = value
            owners[name] = module
        elif owner is not None and owner != module and namespace[name] != value:
            qualified = f"{name}__{Path(path).stem}"
            namespace[qualified] = value
            renames[name] = qualified
    return renames


def _names_read(path, selected) -> frozenset[str]:
    """Every name that the ``selected`` functions mention."""
    functions = _module_functions(str(path))
    return frozenset(
        node.id
        for name in selected
        for node in ast.walk(functions[name])
        if isinstance(node, ast.Name)
    )


def _compiled_bodies(path, names, renames):
    """The code that defines the functions ``names``, in that order."""
    functions = _module_functions(str(path))
    nodes = []
    for name in names:
        # A copy keeps the source line numbers for tracebacks and leaves the
        # cached tree untouched.
        node = copy.deepcopy(functions[name])
        node.decorator_list = []
        if renames:
            node = _RenameNames(renames).visit(node)
        nodes.append(node)
    module = ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[]))
    return compile(module, str(path), "exec")


def load_functions(path, names, namespace, *, local_helpers=True):
    """Execute production bodies from ``path`` into ``namespace``.

    ``names`` None loads every function of the module. The named functions
    always replace any binding. With ``local_helpers`` their same-module
    callees are added unless the model already bound that name. A function
    exported under another symbol is also bound by that symbol, as callers
    in other objects name it. Literal module constants the bodies read are
    bound per ``_bind_constants``; generated ABI constants they import take
    their generated value unless the model bound the name.
    ``EXTERN_DEFAULTS`` fill only names the model left unbound.
    """
    functions = _module_functions(str(path))
    names = set(functions) if names is None else set(names)
    selected = with_local_helpers(path, names) if local_helpers else names
    read = _derived(
        path, ("read", frozenset(selected)), lambda: _names_read(path, selected))
    renames = _bind_constants(
        path, read.intersection(_module_constants(str(path))), namespace)
    _bind_abi_constants(
        path, read.intersection(_abi_constant_imports(str(path))), namespace)
    defined = tuple(
        name for name in sorted(selected) if name in names or name not in namespace)
    # The code is shared; running it makes functions of this namespace alone.
    exec(
        _derived(
            path, ("code", defined, tuple(sorted(renames.items()))),
            lambda: _compiled_bodies(path, defined, renames),
        ),
        namespace,
    )
    for name in sorted(selected):
        exported = _exported_name(functions[name])
        if exported is None or exported == name or name not in namespace:
            continue
        if name in names:
            namespace[exported] = namespace[name]
        else:
            namespace.setdefault(exported, namespace[name])
    install_extern_defaults(namespace)
    return namespace


def atomic_i64_ops(load, store) -> dict:
    """i64 read-modify-write and compare-and-swap over a model's own plain
    ``load(base, offset)`` and ``store(base, offset, value)``: a model runs
    one thread, so each is one indivisible step there."""

    def rmw(operation, base, offset, value, *order):
        old = load(base, offset)
        store(base, offset, {
            "add": old + value, "sub": old - value, "or": old | value,
            "and": old & value, "xchg": value,
        }[operation])
        return old

    def cas(base, offset, expected, desired, *order):
        old = load(base, offset)
        if old == expected:
            store(base, offset, desired)
        return old

    return {"atomic_rmw_i64": rmw, "atomic_cas_i64": cas}


def install_extern_defaults(namespace) -> None:
    for name, value in EXTERN_DEFAULTS.items():
        namespace.setdefault(name, value)
    for name in NULL_DEFAULTS:
        namespace.setdefault(name, lambda *_: namespace["null"]())


@lru_cache(maxsize=None)
def _module_definitions(path: str) -> tuple[tuple[str, tuple], ...]:
    """Module-level ``define_*(<literal>, ...)`` declarations, in order."""
    tree = ast.parse(Path(path).read_text(encoding="utf-8"))
    definitions = []
    for node in tree.body:
        if not (
            isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id.startswith("define_")
        ):
            continue
        call = node.value
        arguments = tuple(ast.literal_eval(argument) for argument in call.args)
        definitions.append((call.func.id, arguments))
    return tuple(definitions)


def declare_module_globals(path, namespace) -> None:
    """Run ``path``'s ``define_*`` declarations through the model's own
    providers (``namespace["define_global_i64"]`` and so on)."""
    for kind, arguments in _module_definitions(str(path)):
        namespace[kind](*arguments)


def gc_state_cells() -> dict[str, tuple[int, int]]:
    """Every scalar GC state global as ``name -> (byte width, initial)``
    (a null pointer is an 8-byte 0)."""
    cells = {}
    for kind, arguments in _module_definitions(str(GC_STATE_SOURCE)):
        if kind == "define_global_i32":
            cells[arguments[0]] = (4, arguments[1])
        elif kind == "define_global_i64":
            cells[arguments[0]] = (8, arguments[1])
        elif kind == "define_global_ptr_null":
            cells[arguments[0]] = (8, 0)
    return cells


def gc_state_initial_values() -> dict[str, int]:
    """Every scalar GC state global with its declared initial value."""
    return {name: value for name, (_, value) in gc_state_cells().items()}
