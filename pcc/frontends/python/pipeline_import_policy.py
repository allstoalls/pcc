"""Closed-world import ownership policy for the Python frontend.

Keep the classification tables in one module so dependency discovery and
import analysis cannot silently drift apart.
"""

from __future__ import annotations

from pcc.frontends.python import source_question as _source_question


_STRING_CONSTANTS = frozenset({
    "ascii_lowercase", "ascii_uppercase", "ascii_letters", "digits", "hexdigits",
    "octdigits", "punctuation", "whitespace", "printable",
})

COMPILE_TIME_ONLY_IMPORT_FROMS = {
    "abc": frozenset({"ABC", "abstractmethod"}),
    "dataclasses": frozenset({"dataclass", "field", "replace"}),
    "string": _STRING_CONSTANTS,
}


def compile_time_export(info):
    """These exports have no runtime binding to stage or publish."""
    return info.get("kind") in ("extern", "extern_marker")


def dataclasses_field_binding_names(module):
    from pcc.frontends.python.py_ast import Import, ImportFrom
    bindings = []
    for statement in module.body:
        if isinstance(statement, ImportFrom) and statement.module == "dataclasses":
            for imported, alias in statement.names:
                if imported == "field" or imported == "*":
                    bindings.append(alias or "field")
        if isinstance(statement, Import):
            for imported, alias in statement.names:
                if imported == "dataclasses":
                    bindings.append((alias or imported) + ".field")
    return tuple(bindings)


def _dataclass_binding_names(module):
    """The names that ``from dataclasses import`` gives ``dataclass`` and
    ``replace``."""
    from pcc.frontends.python.py_ast import ImportFrom
    bindings = {}
    for statement in module.body:
        if isinstance(statement, ImportFrom) and statement.module == "dataclasses":
            for imported, alias in statement.names:
                if imported in ("dataclass", "replace"):
                    bindings[alias or imported] = imported
    return bindings


def dataclasses_field_runtime_names(module):
    """The names imported from dataclasses that the module needs as values.

    A field Call consumed by class expansion needs no runtime provider. A
    function default, alias or ordinary value read needs the owned field().
    ``dataclass`` needs none as a decorator, and ``replace`` none when called.
    """
    from pcc.frontends.python.py_ast import Assign, Call, ClassDef, Import, ImportFrom, Name, Type
    from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value
    from pcc.frontends.python.pipeline_exports import _class_is_dataclass

    fields = dataclasses_field_binding_names(module)
    others = _dataclass_binding_names(module)
    bindings = fields + tuple(others)
    if not bindings:
        return ()
    consumed = []
    pending = list(_py_ast_field_value(module, "body", ()))
    while pending:
        node = pending.pop()
        if isinstance(node, (tuple, list)):
            pending.extend(node)
            continue
        if isinstance(node, (str, int, float, bool, Type)) or node is None:
            continue
        if isinstance(node, Call) and isinstance(node.func, Name) and others.get(node.func.ident) == "replace":
            consumed.append(node.func)
        if isinstance(node, ClassDef) and "dataclass" in others.values():
            for decorator in node.decorators:
                consumed.append(decorator.func if isinstance(decorator, Call) else decorator)
        if isinstance(node, ClassDef) and _class_is_dataclass(node):
            for statement in node.body:
                if not isinstance(statement, Assign) or statement.annotation is None:
                    continue
                value = statement.value
                if isinstance(value, Call) and isinstance(value.func, Name) and value.func.ident in fields:
                    consumed.append(value.func)
        if isinstance(node, (Import, ImportFrom)):
            continue
        for field_name in _py_ast_field_names(node):
            if field_name not in ("annotation", "return_ty", "ty", "span"):
                pending.append(_py_ast_field_value(node, field_name, None))
    runtime = []
    pending = list(_py_ast_field_value(module, "body", ()))
    while pending:
        node = pending.pop()
        if isinstance(node, (tuple, list)):
            pending.extend(node)
            continue
        if isinstance(node, (str, int, float, bool, Type)) or node is None:
            continue
        if isinstance(node, Name) and node.ident in bindings:
            macro_only = False
            for macro in consumed:
                if node is macro:
                    macro_only = True
                    break
            if not macro_only and node.ident not in runtime:
                runtime.append(node.ident)
        if isinstance(node, (Import, ImportFrom)):
            continue
        for field_name in _py_ast_field_names(node):
            if field_name not in ("annotation", "return_ty", "ty", "span"):
                pending.append(_py_ast_field_value(node, field_name, None))
    return tuple(runtime)

# Stable classifier identity; a replaced reader keeps the uncached route.
_FIELD_DISCOVERY_RUNTIME_NAMES = dataclasses_field_runtime_names


def _field_discovery_classifier_is_original():
    return dataclasses_field_runtime_names is _FIELD_DISCOVERY_RUNTIME_NAMES


# Answers of the two functions below that parse a whole source. A process
# that compiles several programs asks about the same library modules again.
_SOURCE_ANSWERS: dict = {}


def native_projections_only(source: str, provider: str, library: bool = False) -> bool:
    """Prove that every use of the imported provider has a native owner.

    A module of the library (``library``) can use ``sys`` and the namespace of
    another object: it does not reach the provider through them.

    The live namespace publishes eval and exec, which require the full source
    parser. A type value is already the runtime's canonical object. Direct
    ``weakref.ref`` calls use the native weak reference constructor. Preserve
    module bindings for other uses.
    """
    if provider not in ("builtins", "weakref") or type(source) is not str or provider not in source:
        return False
    key = (source, provider, library)
    answer = _SOURCE_ANSWERS.get(key)
    if answer is None:
        answer = _SOURCE_ANSWERS[key] = _source_question.answer(
            "native " + provider + (" in the library" if library else ""), source,
            lambda: _native_projections_only(source, provider, library),
        )
    return answer


def _native_projections_only(source: str, provider: str, library: bool) -> bool:
    from pcc.frontends.python.py_ast import (
        Assign, Attr, Call, Compare, FuncDef, Import, ImportFrom, Name, Return, Type,
    )
    from pcc.frontends.python.builtin_function_values import BUILTIN_HELPER_PREFIX
    from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value
    from pcc.frontends.python.py_lift import parse_and_lift

    try:
        module = parse_and_lift(source, "<builtin-import-scan>", "<scan>")
    except Exception:
        return False
    # A builtin function's value is the runtime's own object as well.
    types = NATIVE_IMPORT_FROMS["builtins"] | {"abs", "open"}
    imports = 0
    uses = 0
    direct_import = False
    dotted = False
    own_namespace = False
    pending = [(statement, False) for statement in module.body]
    while pending:
        node, value_position = pending.pop()
        if node is None or isinstance(node, (str, int, float, bool, Type)):
            continue
        if isinstance(node, (tuple, list)):
            for child in node:
                pending.append((child, value_position))
            continue
        if isinstance(node, FuncDef) and node.name.startswith(BUILTIN_HELPER_PREFIX):
            continue  # the compiler's own, not of this source
        if isinstance(node, Import):
            for name, alias in node.names:
                if name == provider:
                    if alias or direct_import or not any(node is s for s in module.body):
                        return False
                    direct_import = True
                    imports += 1
            continue
        if isinstance(node, ImportFrom):
            if not library and (node.module in ("sys", "importlib") or any(name == "*" for name, _ in node.names)):
                return False
            if node.module == "builtins" and any(attr not in types for attr, _ in node.names):
                return False
            if node.module == provider:
                if provider != "builtins" or node.level or not any(node is s for s in module.body):
                    return False
                for attr, alias in node.names:
                    if attr not in types or alias == "builtins":
                        return False
                imports += 1
            continue
        if isinstance(node, Name) and node.ident in (
            provider, "__builtins__", "globals", "locals", "vars", "dir", "eval",
            "exec", "__import__", "importlib", "sys",
        ) and not (library and node.ident == "sys"):
            if not library or node.ident != "globals":
                return False
            own_namespace = True
        if provider == "weakref" and isinstance(node, Call):
            fn = node.func
            if (isinstance(fn, Attr) and isinstance(fn.obj, Name) and fn.obj.ident == provider):
                if (fn.name != "ref" or node.kwargs or len(node.args) not in (1, 2)
                        or not native_builtin_dispatch_owns(provider, fn.name)):
                    return False
                for argument in node.args:
                    if (isinstance(argument, Call) and isinstance(argument.func, Name)
                            and argument.func.ident in ("*", "**")):
                        return False
                    pending.append((argument, True))
                uses += 1
                dotted = True
                continue
        if isinstance(node, Attr):
            if node.name in ("__globals__", "__dict__", "modules", "globals", "locals", "vars",
                             "dir", "eval", "exec", "__import__"
                             ) and not (library and node.name in ("__globals__", "__dict__")):
                return False
            if isinstance(node.obj, Name) and node.obj.ident == provider:
                if provider != "builtins" or not value_position or node.name not in types:
                    return False
                uses += 1
                dotted = True
                continue
        for field in _py_ast_field_names(node):
            if field in ("span", "ty", "annotation", "return_ty"):
                continue
            read = ((isinstance(node, (Assign, Return)) and field == "value")
                    or (isinstance(node, Call) and field in ("func", "args", "kwargs"))
                    or isinstance(node, Compare))
            pending.append((_py_ast_field_value(node, field, None), read))
    # Unaccounted spellings (including hidden bindings or string lookups)
    # are ambiguous. A bare module import still initializes its provider.
    # __weakref__ in __slots__ is not a use.
    # globals() of a library module that binds names of the provider, not the
    # provider, does not reach it.
    if own_namespace and direct_import:
        return False
    return (imports > 0 and direct_import == dotted
            and source.replace("__weakref__", "").count(provider) == imports + uses)


def native_gc_call(name: str, args, kwargs) -> bool:
    """Whether the compiler lowers the call ``gc.name(...)`` itself. Any other
    use of the module, and a call that must check its arguments, is the
    provider's."""
    if kwargs or not native_builtin_dispatch_owns("gc", name):
        return False
    if name == "collect":
        return not args or (len(args) == 1 and type(args[0]).__name__ == "IntLit" and args[0].value in (0, 1, 2))
    if name == "set_threshold":
        return 1 <= len(args) <= 3 and all(
            type(arg).__name__ == "IntLit" and 0 <= arg.value <= 2147483647 for arg in args)
    return len(args) == (
        1 if name in ("is_tracked", "is_finalized", "get_referents", "get_referrers", "immortalize") else 0)


def uses_only_native_dispatch(source: str, module_name: str, imported: bool = False) -> bool:
    """Whether a module needs ``threading`` or ``gc`` only for calls that the
    compiler lowers itself, so that its import adds no compiled provider.

    Every use is a call such as ``threading.Lock()``, ``gc.collect()`` or, of
    a name that ``from threading import Lock`` binds, ``Lock()``, or it is an
    annotation. Another module can import such a name from a module that is
    ``imported`` itself, and gets the class.
    """
    if type(source) is not str or module_name not in source:
        return False
    imported = imported and module_name == "threading"
    key = (source, module_name, imported)
    answer = _SOURCE_ANSWERS.get(key)
    if answer is None:
        question = "native " + module_name + (" calls of a module" if imported else " calls")
        answer = _SOURCE_ANSWERS[key] = _source_question.answer(
            question, source, lambda: _uses_only_native_dispatch(source, module_name, imported),
        )
    return answer


# What the runtime's locks, events and conditions take from their classes,
# as far as another object hardly has the name.
_THREADING_CLASS_NAMES = frozenset(
    {"__class__", "isSet", "notifyAll", "_at_fork_reinit", "_is_owned", "_release_save", "_acquire_restore"})


def _uses_only_native_dispatch(source: str, module_name: str, imported: bool) -> bool:
    from pcc.frontends.python.py_ast import Attr, Call, Import, ImportFrom, Name, Type
    from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value
    from pcc.frontends.python.py_lift import parse_and_lift

    try:
        module = parse_and_lift(source, "<native-import-scan>", "<scan>")
    except Exception:
        return False
    in_gc = module_name == "gc"
    aliases = set()
    names = set()
    pending = list(module.body)
    while pending:
        node = pending.pop()
        if node is None or isinstance(node, (str, int, float, bool, Type)):
            continue
        if isinstance(node, (tuple, list)):
            pending.extend(node)
            continue
        if isinstance(node, Import):
            for name, alias in node.names:
                if name == module_name:
                    aliases.add(alias or name)
            continue
        if isinstance(node, ImportFrom):
            if node.module == module_name and not node.level:
                for name, alias in node.names:
                    # The arguments of a call through a gc name are not checked here.
                    if in_gc or imported or name not in THREADING_DISPATCH_OWNED:
                        return False
                    aliases.add(alias or name)
            continue
        if isinstance(node, Name):
            names.add(node.ident)
            continue
        if isinstance(node, Call) and isinstance(node.func, Name) and not in_gc and node.func.ident != "type":
            # A call of a name is not a read of its value; type(lock) is one
            # of the lock's class.
            pending.extend(node.args)
            pending.extend(value for _key, value in node.kwargs)
            continue
        if isinstance(node, Attr) and node.name in _THREADING_CLASS_NAMES and not in_gc:
            return False
        if isinstance(node, Call) and isinstance(node.func, Attr):
            owner = node.func.obj
            name = node.func.name
            if in_gc:
                # gc.callbacks is the runtime's own list.
                owned = (native_gc_call(name, node.args, node.kwargs)
                         or (name in ("append", "remove") and isinstance(owner, Attr) and owner.name == "callbacks"
                             and len(node.args) == 1 and not node.kwargs))
                if owned and isinstance(owner, Attr) and owner.name == "callbacks":
                    owner = owner.obj
            else:
                owned = name in THREADING_DISPATCH_OWNED
            if owned and isinstance(owner, Name):
                pending.extend(node.args)
                pending.extend(value for _key, value in node.kwargs)
                continue
        for field in _py_ast_field_names(node):
            if field not in ("span", "ty", "annotation", "return_ty"):
                pending.append(_py_ast_field_value(node, field, None))
    if not in_gc and "type" in names:
        return False
    return aliases.isdisjoint(names)


COMPILE_TIME_ONLY_IMPORT_MODULES = frozenset(
    {"__future__", "typing", "click", "abc"}
)

# Compile-time-only modules whose provider has no run-time role: their import
# statements are dropped and the compiler lowers every name they bind (abc.ABC
# is the runtime's class). A linked provider is never initialized, so a read of
# one of its class globals finds NULL. typing is not one of them: its provider
# brings the owned _typing module that typing's run-time values live in.
UNLINKED_COMPILE_TIME_PROVIDERS = frozenset({"click", "abc"})

# ``from __future__ import feature`` is a compiler directive that imports
# nothing at run time. ``import __future__`` binds the module itself, whose
# owned provider is CPython's own __future__.py (Cython reads its features).
RUNTIME_IMPORTED_DIRECTIVE_MODULES = frozenset({"__future__"})

TEST_FACADE_IMPORT_MODULES = ("pytest", "pcc.test_runner")

# Only runtime components shared with stdlib providers and the proof library
# resolve from the pcc source/install root. A proved module imports pcc.proof
# to run, and the checker is itself a program; neither uses the rest of the
# compiler. Applications use ordinary project or package-site imports.
PCC_OWNED_COMPONENT_IMPORT_PREFIXES: tuple[str, ...] = (
    "pcc.driver.python_target",
    "pcc.proof",
    "pcc.stdlib._structseq",
)


def is_pcc_owned_component(mod_name: str) -> bool:
    for prefix in PCC_OWNED_COMPONENT_IMPORT_PREFIXES:
        if mod_name == prefix or mod_name.startswith(prefix + "."):
            return True
    return False


def is_component_without_package(mod_name: str) -> bool:
    """Whether the package around ``mod_name``, a component, is not one itself."""
    return is_pcc_owned_component(mod_name) and not is_pcc_owned_component(mod_name.rpartition(".")[0])


ANNOTATION_ONLY_IMPORT_MODULES = frozenset(
    {"llvmlite.binding", "llvmlite.ir"}
)
# This candidate set only applies when runtime-name analysis proves a binding
# unused. Live imports obey the same owned/strict policy as every other module.

NATIVE_BUILTIN_IMPORTS = frozenset(
    {
        "builtins",
        "sys",
        "os",
        "time",
        "string",
        "shlex",
        "math",
        "gc",
        "weakref",
        "copy",
        "functools",
        "threading",
        "pcc.virtual_thread",
        "pcc",
        "inspect",
        "contextlib",
        "contextvars",
    }
)

# Most builtin-native modules need no compiled provider because dedicated
# lowering owns their values. contextvars' `Context`/`copy_context` belong to
# its pcc-Python provider in the closed world: dedicated lowering owns
# `ContextVar` only, so without a walked provider `copy_context()` resolved
# through CPython and took every function that called it -- including
# `asyncio.Task.__init__` -- down to a fail-closed no-libpython stub.
NATIVE_BUILTIN_IMPORTS_WITH_COMPILED_PROVIDER = frozenset(
    # ``contextlib``: builtin dispatch covers ``with`` statement lowering, not
    # ``contextmanager``/``nullcontext`` as values.  ``pcc/frontends/c/codegen/c_codegen``
    # imports both at module scope, so a pcc1 carrying the C frontend emitted
    # a native module import for a module its closure did not contain and
    # died at runtime with "No module named 'contextlib'".
    # functools also exposes real factories and metadata-bearing callable
    # values; recognizing decorator syntax alone cannot own its imports.
    # ``os``: intrinsic lowering owns filesystem operations, but ``PathLike``
    # and ``fspath`` are semantic objects in its compiled provider. Excluding
    # it routes those attributes through CPython and stubs callers in strict
    # no-libpython mode, including compiler error reporting.
    # ``shlex``: intrinsic dispatch owns the narrow split call, while quote,
    # join and imported callable values belong to the existing source provider.
    # Worker command construction needs those values in the native closure.
    # ``weakref``: builtin dispatch owns the call ``weakref.ref(...)``; every
    # value of the module, ``ref`` included, is CPython's own weakref.py's.
    # ``inspect``: every function is the provider's. PLY's lex
    # and yacc validators call getmodule, getsourcefile and getsourcelines,
    # and value_model walks currentframe(), so each of those functions was
    # a fail-closed no-libpython stub.
    # sys: direct attributes retain builtin dispatch. Passing the module
    # itself to hasattr (as traceback.print_last does) needs its live object
    # in the executable closure. Keep shallow IR export graphs unchanged.
    # string constants use direct lowering. Template and capwords need
    # the module's Python definitions in both import modes.
    # Dynamic lookups on builtins read the shared module namespace.
    # ``copy``: builtin dispatch owns the calls ``copy.copy(x)`` and
    # ``copy.deepcopy(x)``. The functions as values, as in
    # ``for f in (copy.copy, copy.deepcopy)``, ``copy.replace`` and
    # ``copy.Error`` are the provider's.
    # threading: builtin dispatch owns the locks, events, conditions and
    # semaphores; Thread, its subclasses and the module functions are the
    # provider's.
    # gc: builtin dispatch owns the calls that need no argument check.
    {"builtins", "copy", "gc", "os", "contextvars", "contextlib", "functools", "string",
     "math", "time", "shlex", "weakref", "inspect", "sys", "threading"}
)



# Values of compiler-owned modules that class lowering implements as bases:
# typing's generic and protocol markers (typing is compile-time only) and the
# runtime's two abc classes.
CLASS_LOWERING_OWNED_BASES = frozenset(
    {"typing.Generic", "typing.Protocol", "abc.ABC", "abc.ABCMeta"}
)


def owned_base_module(module_name: str) -> bool:
    """Whether a base named through ``module_name`` can only be a value of
    compiler-owned lowering: a builtin-dispatch module without a compiled
    provider, or a compile-time-only module. builtins' types have their own
    base handling; a provider's classes resolve as ordinary classes."""
    if module_name == "builtins":
        return False
    if module_name in COMPILE_TIME_ONLY_IMPORT_MODULES:
        return True
    return (module_name in NATIVE_BUILTIN_IMPORTS
            and module_name not in NATIVE_BUILTIN_IMPORTS_WITH_COMPILED_PROVIDER)


def owned_base(module_name: str, name: str) -> bool:
    """owned_base_module for one name: threading has a compiled provider with
    the classes of its events, conditions and semaphores."""
    if module_name == "threading":
        return name == "get_ident"
    return owned_base_module(module_name)


# ``weakref.ref(...)`` called through the module. As a value, ``ref`` is the
# class ReferenceType, which the provider binds; both make the same objects.
_WEAKREF_DISPATCH_OWNED = frozenset({"ref"})

# The runtime's own synchronization objects.
THREADING_DISPATCH_OWNED = frozenset(
    {"Lock", "RLock", "Event", "Condition", "Semaphore", "BoundedSemaphore", "get_ident"}
)


def native_builtin_dispatch_owns(module_name: str, attribute: str) -> bool:
    """Whether builtin dispatch lowers ``module.attribute(...)`` although the
    module also has a compiled provider binding."""
    if module_name == "weakref":
        return attribute in _WEAKREF_DISPATCH_OWNED
    if module_name == "gc":
        # gc.immortalize is pcc's own.
        return attribute == "immortalize" or attribute in NATIVE_IMPORT_FROMS["gc"]
    return module_name == "threading" and attribute in THREADING_DISPATCH_OWNED


def native_builtin_import_from_owns(module_name: str, attribute: str) -> bool:
    """Whether ``from module import attribute`` binds builtin dispatch's
    value although the module has a compiled provider."""
    if module_name == "string":
        return attribute in _STRING_CONSTANTS
    return module_name == "threading" and attribute in THREADING_DISPATCH_OWNED


def native_import_binds_value(module_name: str) -> bool:
    """Whether a name that builtin dispatch owns is also bound to its value
    in the compiled provider: calls of it lower directly, and any other use
    (``isinstance(x, Lock)``, another module's ``from here import Lock``)
    reads the class."""
    return module_name == "threading"


# A shallow explicit multi-file compile normally admits every directly
# imported pcc-owned provider.  Entries are needed here only when the module is
# also classified as compiler-owned builtin dispatch but still exposes
# semantic objects that require its compiled provider.
REQUIRED_COMPILED_STDLIB_PROVIDERS = frozenset(
    {"builtins", "gc", "os", "contextvars", "contextlib", "functools", "string",
     "math", "time", "shlex", "weakref", "threading"}
)

NATIVE_IMPORT_FROMS = {
    "builtins": frozenset(
        {
            "bool",
            "bytes",
            "bytearray",
            "complex",
            "dict",
            "float",
            "int",
            "list",
            "memoryview",
            "object",
            "str",
            "tuple",
        }
    ),
    "sys": frozenset({"exit", "getrecursionlimit"}),
    "os": frozenset({"path", "name", "sep", "linesep", "altsep", "pathsep"}),
    "time": frozenset(
        {
            "monotonic",
            "perf_counter",
            "time",
            "strftime",
            "monotonic_ns",
            "perf_counter_ns",
            "time_ns",
        }
    ),
    "string": _STRING_CONSTANTS,
    "math": frozenset(
        {
            "floor",
            "ceil",
            "sqrt",
            "trunc",
            "gcd",
            "factorial",
            "isqrt",
            "pow",
            "pi",
            "e",
            "tau",
            "inf",
            "nan",
        }
    ),
    "gc": frozenset(
        {
            "collect",
            "disable",
            "enable",
            "isenabled",
            "is_tracked",
            "is_finalized",
            "get_count",
            "get_threshold",
            "set_threshold",
            "get_stats",
            "freeze",
            "unfreeze",
            "get_freeze_count",
            "get_objects",
            "get_referents",
            "get_referrers",
        }
    ),
    "threading": THREADING_DISPATCH_OWNED,
    "pcc.virtual_thread": frozenset(
        {
            "OUTCOME_PENDING",
            "OUTCOME_RETURNED",
            "OUTCOME_RAISED",
            "OUTCOME_CANCELLED",
            "RECV_VALUE",
            "RECV_SENDER_CLOSED",
            "RECV_RECEIVER_CLOSED",
            "SELECT_LEFT",
            "SELECT_RIGHT",
            "spawn",
            "scope",
            "event_loop",
            "continuation",
            "completed",
            "continuation_factory",
            "call",
            "join",
            "cancel",
            "mpsc",
            "oneshot",
            "sender_clone",
            "send",
            "recv",
            "close_sender",
            "close_receiver",
            "select2",
            "run",
            "run_until_idle",
            "carrier_pool_start",
            "carrier_pool_stop",
            "io_backend",
            "current",
            "yield_now",
            "sleep_current",
            "block_current_on_fd",
            "wait_current_on_fd",
            "readable",
            "writable",
            "tcp_listen",
            "tcp_accept",
            "tcp_connect",
            "tcp_recv",
            "tcp_send_all",
            "tcp_close",
            "result",
            "exception",
            "outcome",
            "state",
            "sleep",
            "block_on_fd",
        }
    ),
    "contextlib": frozenset({"contextmanager"}),
    "contextvars": frozenset({"ContextVar"}),
    "pcc": frozenset(
        {
            "valueclass",
            "i64",
            "u64",
            "i64_buffer",
            "guarded_i64_dot",
            "guarded_loop_counter",
        }
    ),
    "typing": frozenset(
        {
            "Generic",
            "Protocol",
            "TypeVar",
            "runtime_checkable",
            "get_origin",
            "get_args",
            "Optional",
        }
    ),
}

SCAFFOLD_IMPORT_MODULES = frozenset(
    {"pcc.extern", "pcc.ir", "pcc.ir.compat", "pcc.unsafe"}
)
