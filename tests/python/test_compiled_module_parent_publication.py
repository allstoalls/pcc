"""Execute the real registry bodies with owned native-memory operations modeled.

These component tests are not native qualification. The matching emitted
program gate exercises ordinary module-object attribute lookup separately.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest


PORT = Path(os.environ.get("PCC_MODULE_REGISTRY_MODEL_SOURCE", str(
    Path(__file__).resolve().parents[2] /
    "pcc/runtime/py/py_compiled_module_runtime.py"
)))


class _Block:
    def __init__(self, size=0, kind="raw"):
        self.bytes = bytearray(size)
        self.fields = {}
        self.kind = kind
        self.refs = 1
        self.pin = False
        self.alive = True
        self.text = ""


class _Memory:
    def __init__(self, *, phase="", fail=""):
        self.frames = []
        self.globals = {}
        self.attrs = {}
        self.objects = []
        self.raw = []
        self.error = None
        self.cleanup_callback = None
        self.phase, self.fail = phase, fail
        self.collections = 0
        self.decoy = self.object("decoy")
        self.module_cache = self.object("dict")
        self.none = self.object("none")
        lock = threading.Lock()
        changed = threading.Condition(lock)
        self.waiting = threading.Event()

        def wait(condition, mutex):
            assert mutex is lock and condition is changed
            self.waiting.set()
            return 0 if condition.wait(timeout=5) else -1

        self.ns = {
            "C_POINTER_SIZE": 8, "_MI_TEMP": 0, "_MI_CREATOR": 1, "_MI_AUX": 2,
            "_MI_ERROR": 3, "_MI_OUTPUT": 4, "_MI_CACHE": 5, "_MI_COUNT": 6,
            "PYINSTANCEOBJECT_FIELDS_OFFSET": 24,
            "py_current_exception": lambda: self.error,
            "py_clear_exception": self.clear_error,
            "py_tls_exc_set": self.set_tls_error,
            "c_abi_export": lambda _name: lambda fn: fn,
            "null": lambda: None, "ptr_is_null": lambda p: p is None,
            "malloc": self.malloc, "calloc": lambda n, s: self.malloc(n * s),
            "free": self.free, "memcpy": self.memcpy,
            "cstr": self.cstr, "strlen": lambda p: len(self.text(p)),
            "strncmp": lambda a, b, n: int(self.text(a)[:n] != self.text(b)[:n]),
            "_memcmp": lambda a, b, n: int(self.text(a)[:n] != self.text(b)[:n]),
            "pcc_name_hash": lambda text, length: hash(self.text(text)[:length]),
            # Another thread may run: every import takes the whole way.
            "pcc_gc_counts_alone": lambda: 0,
            "ptr_add": self.add, "load_i8": self.byte,
            "store_i8": self.setbyte, "load_i32": self.read,
            "store_i32": self.write, "load_ptr": self.read,
            "store_ptr": self.write,
            "load_i64": self.word, "store_i64": self.write,
            "logical_shift_right_i64": lambda value, by: (value & ((1 << 64) - 1)) >> by,
            "atomic_load_i64": lambda obj, offset, mode: (
                self.globals.get(obj, 0) if isinstance(obj, str) else self.read(obj, offset)),
            "atomic_store_i64": lambda obj, offset, value, mode: self.write(obj, offset, value),
            "pcc_current_thread_id": threading.get_ident,
            "py_virtual_thread_current_identity": lambda: 0,
            "pcc_mutex_new": lambda: lock, "pcc_cond_new": lambda: changed,
            "pcc_mutex_lock": lambda mutex: 0 if mutex.acquire(timeout=5) else -1,
            "pcc_mutex_unlock": lambda mutex: mutex.release() or 0,
            "pcc_cond_broadcast": lambda condition: condition.notify_all() or 0,
            "pcc_cond_wait": wait,
            "stack_alloc": self.malloc, "global_addr": lambda name: name,
            "memset": lambda ptr, value, size: ptr.bytes.__setitem__(slice(0, size), bytes([value])*size),
            "pcc_gc_frame_enter": self.frame_enter,
            "py_sys_modules_owner_drop": self.owner_drop,
            "py_sys_modules_owner_finish": self.owner_finish,
            "global_load_ptr": self.globals.get,
            "global_store_ptr": self.globals.__setitem__,
            "py_class_new": lambda *_args: self.object("class"),
            "py_class_new_builtin": lambda *_args: self.object("class"),
            "pcc_gc_pin": self.pin, "pcc_gc_unpin": self.unpin,
            "py_err_occurred": lambda: int(self.error is not None),
            "py_module_attrs_dict": self.attrs_dict,
            "py_module_attr_set": self.attr_set,
            "py_module_attr_store": self.attr_store,
            "py_module_attr_get": self.attr_get,
            "py_weakref_new": self.weak_new, "py_weakref_call": self.weak_call,
            "py_dict_new": lambda: self.object("dict"),
            "py_dict_update_object": self.dict_update, "py_dict_clear": self.dict_clear,
            "pcc_gc_load_ptr": lambda _owner, slot: self.read(slot, 0),
            "ptr_eq": lambda a, b: a is b,
            "py_sys_modules_import_cached": self.cache_import,
            "py_sys_modules_publish": self.cache_publish,
            "py_sys_modules_rollback": self.cache_rollback,
            "py_sys_modules_finish_import": self.cache_finish,
            "py_instance_new": lambda _cls: self.new_module(),
            "pcc_gc_store_ptr": self.store_ref,
            "pcc_gc_store_field_ptr": self.store_ref,
            "pcc_class_instance_field_load": self.field_load,
            "py_str_new": self.string, "py_instance_setattr": self.setattr,
            "py_incref": self.incref, "py_decref": self.decref,
            "py_exc_new": lambda *_args: "out of memory",
            "py_raise_owned": self.raise_error,
            "call_void_ptr0": lambda fn: fn(),
        }
        parsed = ast.parse(PORT.read_text(), filename=str(PORT))
        functions = [node for node in parsed.body if isinstance(node, ast.FunctionDef)
                     or (isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                         and node.targets[0].id.startswith(("_WAITER_", "_INIT_", "_AGAIN_")))]
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(PORT), "exec"), self.ns)

    def frame_enter(self, mapping, slots):
        assert mapping in ("pcc_compiled_module_frame_map", "pcc_extension_module_frame_map")
        assert len(slots.bytes) == 48
        self.frames.append(slots)

    def owner_drop(self, slots, index):
        # py_sys_modules_owner_drop: clear the root; the one collector takes
        # no lease (item 2 (d)).
        value = self.read(slots, index * 8)
        self.write(slots, index * 8, None)
        self.decref(value)

    def owner_finish(self, slots):
        error, self.error = self.error, None
        if error is not None:
            self.owner_drop(slots, 4)
        for index in (0, 1, 2, 3, 5):
            self.owner_drop(slots, index)
        self.clear_error()
        self.error = error
        value = self.read(slots, 32)
        self.write(slots, 32, None)
        assert self.frames.pop() is slots
        return value

    def object(self, kind):
        value = _Block(kind=kind)
        self.objects.append(value)
        return value

    def gate(self, phase):
        # A collection point of the one collector: it never moves an object
        # and frees nothing that a counted reference still owns.
        if phase != self.phase:
            return
        assert all(obj.refs > 0 for obj in self.objects if obj.alive)
        self.collections += 1

    def malloc(self, size):
        value = _Block(size)
        self.raw.append(value)
        return value

    def free(self, value):
        assert value.alive and value.kind == "raw"
        value.alive = False

    def pointer(self, value):
        return value if isinstance(value, tuple) else (value, 0)

    def add(self, value, offset):
        obj, base = self.pointer(value)
        return obj, base + offset

    def read(self, value, offset):
        obj, base = self.pointer(value)
        assert obj.alive, "stale registry/module address"
        if obj.kind != "raw" and base + offset == 12:
            return 64 if obj.pin else 0
        return obj.fields.get(base + offset, 0 if offset == 16 else None)

    def word(self, value, offset):
        obj, base = self.pointer(value)
        at = base + offset
        if obj.kind == "raw" and at not in obj.fields and at + 8 <= len(obj.bytes):
            # The last eight bytes of a name.
            return int.from_bytes(obj.bytes[at:at + 8], "little", signed=True)
        return self.read(value, offset)

    def write(self, value, offset, item):
        obj, base = self.pointer(value)
        assert obj.alive, "stale registry/module address"
        obj.fields[base + offset] = item

    def byte(self, value, offset):
        obj, base = self.pointer(value)
        assert obj.alive
        return obj.bytes[base + offset]

    def setbyte(self, value, offset, byte):
        obj, base = self.pointer(value)
        obj.bytes[base + offset] = byte

    def memcpy(self, dest, source, count):
        d, db = self.pointer(dest)
        s, sb = self.pointer(source)
        d.bytes[db:db + count] = s.bytes[sb:sb + count]

    def cstr(self, text):
        value = _Block()
        value.bytes = bytearray(text.encode() + b"\0")
        return value

    def text(self, value):
        obj, base = self.pointer(value)
        return bytes(obj.bytes[base:]).split(b"\0", 1)[0].decode()

    def pin(self, value):
        assert value.alive
        assert not value.pin
        value.pin = True

    def unpin(self, value):
        assert value.alive and value.pin
        value.pin = False

    def incref(self, value):
        if isinstance(value, _Block):
            assert value.alive, "stale owned module/value"
            value.refs += 1

    def decref(self, value):
        if isinstance(value, _Block):
            assert value.alive, "stale cleanup address"
            value.refs -= 1
            assert value.refs >= 0
            if value.refs == 0:
                assert not value.pin, "leaked pin after last owner"
                value.alive = False
                for item in value.fields.values():
                    self.decref(item)
                if value.kind == "module" and self.cleanup_callback:
                    self.cleanup_callback()

    def attrs_dict(self, name, create):
        key = self.text(name)
        if create and key not in self.attrs:
            self.attrs[key] = self.object("dict")
            self.attrs[key].pin = True
        return self.attrs.get(key)

    def cache_import(self, name):
        value = self.module_cache.fields.get(self.text(name))
        if value is self.none:
            self.raise_error("None in sys.modules")
            return None
        self.incref(value)
        return value

    def cache_publish(self, name, value):
        self.setdict(self.module_cache, self.text(name), value)
        return 0

    def cache_rollback(self, name):
        key = self.text(name)
        if key in self.module_cache.fields:
            self.decref(self.module_cache.fields.pop(key))

    def cache_finish(self, name, original):
        value = self.module_cache.fields.get(self.text(name))
        self.incref(value)
        failed = self.ns["_publish_compiled_module_parent"](name, value) != 0
        self.decref(original)
        if failed:
            self.decref(value)
            return None
        return value

    def new_module(self):
        self.gate("allocation")
        return None if self.fail == "module" else self.object("module")

    def field_load(self, owner, offset, out):
        self.gate("field_load")
        assert self.read(out, 0) is None
        if self.fail == "field_load":
            self.raise_error("field load failed")
            return -1
        value = self.read(owner, offset)
        self.incref(value)
        self.write(out, 0, value)
        return 0

    def store_ref(self, owner, slot, value):
        self.gate("store")
        assert owner.alive
        obj, offset = self.pointer(slot)
        self.incref(value)
        old = obj.fields.get(offset)
        obj.fields[offset] = value
        self.decref(old)

    def string(self, text, size):
        self.gate("string")
        if self.fail == "string":
            return None
        value = self.object("str")
        value.text = self.text(text)[:size]
        return value

    def setdict(self, attrs, key, value):
        self.incref(value)
        old = attrs.fields.get(key)
        attrs.fields[key] = value
        self.decref(old)

    def setattr(self, module, name, value):
        self.gate("setattr")
        assert module.alive
        if self.fail == "name":
            return -1
        self.setdict(module.fields[24], self.text(name), value)
        return 0

    def attr_set(self, name, key, value):
        self.gate("parent")
        assert value.alive
        if self.fail == "publication":
            self.raise_error("publication failed")
            return -1
        self.setdict(self.attrs_dict(name, 1), self.text(key), value)
        return 0

    def attr_store(self, name, key, value):
        self.setdict(self.attrs_dict(name, 1), self.text(key), value)
        return 0

    def attr_get(self, name, key):
        attrs = self.attrs_dict(name, 0)
        value = attrs.fields.get(self.text(key)) if attrs else None
        self.incref(value)
        return value

    def weak_new(self, target, _callback):
        if self.fail == "weakref":
            return None
        value = self.object("weakref")
        value.target = target
        return value

    def weak_call(self, reference):
        value = reference.target if reference.target.alive else self.none
        self.incref(value)
        return value

    def dict_update(self, target, source):
        for key, value in source.fields.items():
            self.setdict(target, key, value)
        return 0

    def dict_clear(self, target):
        fields = dict(target.fields)
        target.fields.clear()
        for value in fields.values():
            self.decref(value)

    def raise_error(self, error):
        old = self.error
        self.error = self.object("exception")
        self.error.text = error
        self.decref(old)

    def clear_error(self):
        old, self.error = self.error, None
        self.decref(old)

    def set_tls_error(self, error):
        self.error = error

    def register(self, name, init=None):
        if init is None:
            init = lambda: self.attrs_dict(self.cstr(name), 1)
        assert self.ns["py_compiled_module_register_init"](self.cstr(name), init) == 0

    def import_module(self, name):
        return self.ns["py_compiled_module_import_by_name"](self.cstr(name))

    def namespace(self, module):
        assert module.alive
        return module.fields[24].fields

    def live_modules(self):
        return [obj for obj in self.objects if obj.kind == "module" and obj.alive]


@pytest.mark.parametrize("completion", (2, -1))
def test_same_module_waiters_recheck_after_publication_or_rollback(completion):
    memory = _Memory()
    memory.register("fresh")
    lookup = memory.ns["_lookup_init_node"]
    claim = memory.ns["_claim_import"]
    finish = memory.ns["_finish_import_claim"]
    node = lookup(memory.cstr("fresh"))
    assert claim(node) == 1
    assert claim(node) == 0
    results = []

    def wait():
        result = claim(node)
        results.append(result)
        if result == 1:
            finish(node)

    worker = threading.Thread(target=wait)
    worker.start()
    assert memory.waiting.wait(timeout=3)
    assert not results
    memory.write(node, 16, completion)
    finish(node)
    worker.join(timeout=5)
    assert not worker.is_alive()
    assert results == [0 if completion == 2 else 1]
    assert memory.globals["pcc_compiled_import_waiters"] is None


def test_independent_imports_run_concurrently_and_break_only_a_real_wait_cycle():
    memory = _Memory()
    memory.register("first")
    memory.register("second")
    claim = memory.ns["_claim_import"]
    finish = memory.ns["_finish_import_claim"]
    first, second = (memory.ns["_lookup_init_node"](memory.cstr(name))
                     for name in ("first", "second"))
    assert claim(first) == 1
    results = []

    def run():
        results.append(claim(second))
        results.append(claim(first))
        memory.write(second, 16, 2)
        finish(second)

    worker = threading.Thread(target=run)
    worker.start()
    assert memory.waiting.wait(timeout=3)
    assert results == [1]
    assert claim(second) == 2
    memory.write(first, 16, 2)
    finish(first)
    worker.join(timeout=5)
    assert not worker.is_alive()
    assert results == [1, 0]
    assert claim(second) == 0
    assert memory.globals["pcc_compiled_import_waiters"] is None


@pytest.mark.integration
def test_native_threads_cannot_observe_another_threads_partial_import(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    from scripts.verify_nolibpython import check_native_linkage

    (tmp_path / "import_events.py").write_text(
        "import threading\nentered = threading.Event()\nstarted = threading.Event()\n"
        "executions = []\n", encoding="utf-8",
    )
    (tmp_path / "delayed_import.py").write_text('''\
import import_events as events
import time

events.executions.append(1)
events.entered.set()
assert events.started.wait(5)
time.sleep(0.05)
value = [42]
''', encoding="utf-8")
    source = tmp_path / "main.py"
    source.write_text('''\
import import_events as events
import threading

results = []
def run():
    from delayed_import import value
    results.append(value)

first = threading.Thread(target=run)
first.start()
assert events.entered.wait(5)
events.started.set()
run()
first.join()
print(events.executions, len(results), results[0] is results[1], results[1])
''', encoding="utf-8")
    output = tmp_path / ("probe.exe" if os.name == "nt" else "probe")
    compile_python(str(source), str(output), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    check_native_linkage(output)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, timeout=15)
    assert expected.returncode == 0, expected.stderr
    assert expected.stdout.strip() == b"[1] 2 True [42]"
    for _ in range(3):
        result = subprocess.run([str(output)], env=dict(os.environ, PATH=""),
                                capture_output=True, timeout=15)
        assert result.returncode == 0, result.stderr
        assert result.stdout.splitlines() == expected.stdout.splitlines()
        assert result.stderr == expected.stderr


def test_first_import_publishes_live_child_and_cached_import_preserves_override():
    m = _Memory()
    order = []
    for name in ("pkg", "pkg.child"):
        m.register(name, lambda name=name: (order.append(name), m.attrs_dict(m.cstr(name), 1)))
    child = m.import_module("pkg.child")
    parent = m.import_module("pkg")
    assert m.namespace(parent)["child"] is child
    assert child.refs == 3  # registry, parent namespace, returned reference
    assert order == ["pkg", "pkg.child"]
    replacement = m.object("value")
    m.setdict(m.attrs["pkg"], "child", replacement)
    cached = m.import_module("pkg.child")
    assert cached is child and m.namespace(parent)["child"] is replacement
    assert order == ["pkg", "pkg.child"]
    m.decref(cached)
    m.decref(child)
    assert child.refs == 1 and not child.pin


def test_deep_package_publishes_each_edge_with_single_identity():
    m = _Memory()
    for name in ("pkg", "pkg.middle", "pkg.middle.leaf"):
        m.register(name)
    leaf = m.import_module("pkg.middle.leaf")
    parent = m.import_module("pkg")
    middle = m.namespace(parent)["middle"]
    assert m.namespace(middle)["leaf"] is leaf
    assert m.import_module("pkg.middle") is middle
    assert len(m.live_modules()) == 3


def test_parent_initializer_importing_requested_child_reuses_its_object():
    m = _Memory()
    seen = []
    m.register("pkg", lambda: seen.append(m.import_module("pkg.child")))
    m.register("pkg.child")
    child = m.import_module("pkg.child")
    assert child is seen[0]
    assert m.attrs["pkg"].fields["child"] is child
    assert len(m.live_modules()) == 2


def test_circular_import_observes_same_partial_object_before_parent_publication():
    m = _Memory()
    seen = []
    m.register("pkg")
    def init_child():
        assert "child" not in m.attrs["pkg"].fields
        again = m.import_module("pkg.child")
        assert "child" not in m.attrs["pkg"].fields
        m.setdict(m.attrs["pkg.child"], "progress", 42)
        seen.append(again)
    m.register("pkg.child", init_child)
    child = m.import_module("pkg.child")
    assert child is seen[0]
    assert m.namespace(child)["progress"] == 42
    assert m.attrs["pkg"].fields["child"] is child
    assert len(m.live_modules()) == 2


def test_exception_removes_registry_owner_without_publishing_failed_child():
    m = _Memory()
    escaped = []
    m.register("pkg")
    def failing():
        escaped.append(m.import_module("pkg.child"))
        m.raise_error("original error")
    m.register("pkg.child", failing)
    assert m.import_module("pkg.child") is None
    assert m.error.text == "original error"
    assert "child" not in m.attrs["pkg"].fields
    child = escaped[0]
    assert child.alive and child.refs == 1 and not child.pin
    assert "pkg.child" not in m.module_cache.fields
    assert m.ns["_lookup_init_node"](m.cstr("pkg.child")).fields[16] == -1
    m.decref(child)
    assert not child.alive


def test_library_component_leaves_the_packages_around_it_alone():
    """sys imports pcc.driver.python_target while the compiler's own package,
    present when the program is the compiler, needs a finished sys."""
    events = []
    memory = _Memory()
    memory.register("a", lambda: events.append("a"))
    memory.register("a.b", lambda: events.append("a.b"))
    register = memory.ns["py_compiled_module_register_component"]
    assert register(memory.cstr("a.b.c"), lambda: events.append("a.b.c")) == 0

    component = memory.import_module("a.b.c")
    assert events == ["a.b.c"]
    memory.import_module("a.b")
    assert events == ["a.b.c", "a", "a.b"]
    assert memory.import_module("a.b.c") is component


def test_parent_exception_never_starts_child():
    m = _Memory()
    called = []
    m.register("pkg", lambda: m.raise_error("parent failed"))
    m.register("pkg.child", lambda: called.append(True))
    assert m.import_module("pkg.child") is None
    assert not called and m.error.text == "parent failed"
    assert not m.live_modules()


@pytest.mark.parametrize("fail", ("module", "string", "name", "weakref"))
def test_creation_failure_releases_module_owner_and_pin(fail):
    m = _Memory(fail=fail)
    m.register("mod")
    assert m.import_module("mod") is None
    assert not m.live_modules()


def test_failed_parent_publication_retains_only_the_completed_cache_owner():
    m = _Memory()
    m.register("pkg")
    m.register("pkg.child")
    parent = m.import_module("pkg")
    m.fail = "publication"
    assert m.import_module("pkg.child") is None
    assert m.error.text == "publication failed"
    assert "child" not in m.namespace(parent)
    module = m.module_cache.fields["pkg.child"]
    assert module.refs == 1 and not module.pin


@pytest.mark.parametrize("phase", ("allocation", "store", "string", "setattr", "parent"))
def test_registry_modules_survive_each_collection_point(phase):
    m = _Memory(phase=phase)
    m.register("pkg")
    m.register("pkg.child")
    child = m.import_module("pkg.child")
    parent = m.import_module("pkg")
    assert m.namespace(parent)["child"] is child
    assert len(m.live_modules()) == 2
    assert all(not obj.pin for obj in m.live_modules())
    assert m.collections > 0  # the collection point actually ran


def test_unknown_module_does_not_materialize_a_namespace():
    m = _Memory()
    assert m.import_module("missing.child") is None
    assert m.attrs == {} and not m.live_modules()


@pytest.mark.parametrize("prior_pin", (False, True))
@pytest.mark.parametrize("callback_error", (False, True))
def test_failed_init_preserves_exact_exception_across_cleanup_callbacks(prior_pin, callback_error):
    m = _Memory()
    original = []
    def failing():
        m.raise_error("initializer failure")
        m.error.pin = prior_pin
        original.append(m.error)
    m.register("mod", failing)
    def cleanup():
        assert m.error is None
        if callback_error:
            m.raise_error("callback failure")
    m.cleanup_callback = cleanup
    assert m.import_module("mod") is None
    assert m.error is original[0]
    assert m.error.refs == 1 and m.error.pin == prior_pin
    assert not m.live_modules()


def _count_runs(memory, name, asked):
    def initialize():
        asked.append(memory.ns["py_compiled_module_runs_again"](memory.cstr(name)))
        values = memory.attrs_dict(memory.cstr(name), 1)
        number = memory.object("value")
        memory.setdict(values, "run", number)
        memory.decref(number)
    return initialize


def test_import_after_deletion_runs_the_code_again_with_empty_globals():
    m = _Memory()
    asked = []
    m.register("mod", _count_runs(m, "mod", asked))
    old = m.import_module("mod")
    marker = m.namespace(old)["run"]
    m.decref(m.module_cache.fields.pop("mod"))
    new = m.import_module("mod")
    assert new is not old and asked == [0, 2]
    # The former module keeps its contents in a dictionary of its own.
    assert m.namespace(old)["run"] is marker and marker.alive
    assert new.fields[24] is m.attrs["mod"] and m.namespace(new)["run"] is not marker
    assert m.import_module("mod") is new and asked == [0, 2]


def test_failed_code_runs_again_at_the_next_import():
    m = _Memory()
    asked = []
    run = _count_runs(m, "mod", asked)

    def initialize():
        run()
        if len(asked) == 1:
            m.raise_error("first run fails")

    m.register("mod", initialize)
    assert m.import_module("mod") is None and m.error.text == "first run fails"
    assert not m.live_modules()
    m.clear_error()
    assert m.import_module("mod") is not None and asked == [0, 2]


def test_module_code_runs_in_the_object_that_the_import_system_made():
    m = _Memory()
    asked = []
    m.ns["py_isinstance"] = lambda value, _cls: int(value.kind == "module")
    m.register("mod", _count_runs(m, "mod", asked))
    execute = m.ns["py_linked_module_exec"]
    name = m.cstr("mod")

    def made():
        module = m.object("module")
        module.fields[24] = m.object("dict")
        m.setdict(module.fields[24], "__spec__", m.none)
        return module

    first = made()
    assert m.ns["py_linked_module_state"](name) == 1
    assert execute(name, first, 1) == 0 and asked == [0]
    assert first.fields[24] is m.attrs["mod"] and m.namespace(first)["__spec__"] is m.none
    # A reload keeps the globals, and a module of the interpreter does not run.
    assert execute(name, first, 1) == 0 and asked == [0, 1]
    assert execute(name, first, 0) == 0 and asked == [0, 1]
    second = made()
    assert execute(name, second, 1) == 0 and asked == [0, 1, 2]
    assert second.fields[24] is m.attrs["mod"] and first.fields[24] is not m.attrs["mod"]
    assert not m.frames


def test_module_namespace_snapshot_is_owned_until_exchange_finishes():
    m = _Memory(phase="field_load")
    m.ns["py_isinstance"] = lambda value, _cls: int(value.kind == "module")
    m.register("mod")
    name=m.cstr("mod")
    module=m.object("module")
    old=m.object("dict")
    module.fields[24]=old
    marker=m.object("str")
    m.setdict(old,"marker",marker)
    update=m.dict_update
    seen=[]
    def inspect(target,source):
        if source is old:
            # Local snapshot and receiver field each own it until commit.
            assert source.refs==2
            seen.append(source)
        return update(target,source)
    m.ns["py_dict_update_object"]=inspect
    assert m.ns["py_linked_module_exec"](name,module,1)==0
    assert seen==[old] and not old.alive
    assert m.namespace(module)["marker"] is marker
    assert not m.frames and m.collections>=2


def test_failed_module_snapshot_releases_frame_but_not_field():
    m = _Memory(fail="field_load")
    m.ns["py_isinstance"] = lambda value, _cls: int(value.kind == "module")
    m.register("mod")
    module=m.object("module")
    old=m.object("dict")
    module.fields[24]=old
    assert m.ns["py_linked_module_exec"](m.cstr("mod"),module,1)==-1
    assert module.refs==1 and old.refs==1 and old.alive
    assert not m.frames and m.error.text=="field load failed"


@pytest.mark.parametrize("failure",["second_load","dict_copy"])
def test_failed_adoption_drops_temporary_owner_and_keeps_original_field(failure):
    m=_Memory()
    m.ns["py_isinstance"]=lambda value,_cls:int(value.kind=="module")
    m.register("mod")
    module=m.object("module")
    old=m.object("dict")
    module.fields[24]=old
    calls=[]
    load=m.field_load
    def maybe_fail(owner,offset,out):
        calls.append(owner)
        if failure=="second_load" and len(calls)==2:
            m.raise_error("second load failed")
            return -1
        return load(owner,offset,out)
    m.ns["pcc_class_instance_field_load"]=maybe_fail
    def fail_copy(target,source):
        assert source is old and old.refs==2
        m.raise_error("copy failed")
        return -1
    if failure=="dict_copy":
        m.ns["py_dict_update_object"]=fail_copy
    assert m.ns["py_linked_module_exec"](m.cstr("mod"),module,1)==-1
    assert len(calls)==2 and module.fields[24] is old
    assert old.refs==1 and old.alive and module.refs==1
    assert not m.frames and m.error is not None


def test_failed_former_namespace_copy_preserves_both_module_fields():
    m=_Memory()
    m.ns["py_isinstance"]=lambda value,_cls:int(value.kind=="module")
    m.register("mod")
    former=m.import_module("mod")
    namespace=m.attrs["mod"]
    current=m.object("module")
    old=m.object("dict")
    current.fields[24]=old
    before=namespace.refs
    def fail_copy(target,source):
        assert source is namespace
        m.raise_error("former copy failed")
        return -1
    m.ns["py_dict_update_object"]=fail_copy
    assert m.ns["py_linked_module_exec"](m.cstr("mod"),current,1)==-1
    assert former.fields[24] is namespace and namespace.refs==before
    assert current.fields[24] is old and old.refs==1
    assert not m.frames and m.error.text=="former copy failed"
