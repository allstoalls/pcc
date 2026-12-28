"""Iterator, tuple, dict and set rooted reads with callback-relocation owner reloads.

Split from ``test_gc_threading_substrate.py``; collected only through
that facade so pytest node ids stay stable.
"""
import re as _re

from _gc_substrate_common import *  # noqa: F401,F403
from tests.python.runtime_body_model import load_functions as _load_functions
from tests.python.test_set_binary_result_roots import BinaryMemory as _BinaryMemory
from tests.python.test_set_call_slot_roots import (
    Block as _Block,
    Collision as _Collision,
    Object as _Object,
)


class _SharedSet(_BinaryMemory):
    """Runs py_set.py's public entry points on one set that other threads use.

    The set may change only under its lock: the graph lock, or in container
    mode the set's own lock. Its table and counters must agree whenever a
    lock is released, before a removed key is dropped, and while user code
    runs, because another thread or a finalizer can look at the set then.
    """

    def __init__(self, values, container_mode):
        super().__init__("none")
        self.target = None
        self.mode.fields[0] = container_mode
        self.releases = 0
        self.at_finish = []
        flags = {"pcc_gc_refcount_atomic": 1, "pcc_gc_foreign_lease_active": 0,
                 "pcc_diagnostics_runtime_log_fast_state": 0}
        words = {name: _Block() for name in flags}
        for name, value in flags.items():
            words[name].fields[0] = value
        global_addr = self.ns["global_addr"]
        self.ns.update(
            global_addr=lambda name: words[name] if name in words else global_addr(name),
            atomic_load_i64=lambda ptr, offset, _order: self.read(ptr, offset),
            pcc_gc_try_init_ptr_locked=self.try_init,
            py_decref=self.decref, py_incref=self.incref, untag_int=int,
            # The other keys are objects of the program: its code hashes and
            # compares them.
            py_obj_plain_hash=lambda item, output: 0, _plain_key_eq_locked=lambda a, b, depth: -1,
        )
        _load_functions(RUNTIME_DIR / "py" / "py_set.py",
                        ["py_set_add", "py_set_contains", "py_set_remove"], self.ns)
        self.target = self.wrap(values)

    def run(self, entry, key):
        result = self.ns[entry](self.target, self.wrap(key))
        assert self.error is None and not self.frames
        assert self.depth == 0 and not self.container_held
        assert self.target.leases == 0
        self.check()
        return result

    def check(self):
        words, entries = self.target.fields, self.target.fields[40].fields
        slots = [(entries.get(index * 16), entries.get(index * 16 + 8))
                 for index in range(words[24])]
        live = [(hash_value, key) for hash_value, key in slots
                if key is not None and key is not self.dummy]
        assert words[16] == len(live), "size"
        assert words[32] == sum(key is not None for _hash, key in slots), "fill"
        for hash_value, key in live:
            assert hash_value == hash(key.value if isinstance(key, _Object) else key), "hash"

    def replace_table(self, values):
        """Another thread's finished transaction."""
        fresh = self.wrap(values)
        for offset in (16, 24, 32, 40):
            self.target.fields[offset] = fresh.fields[offset]

    def write(self, ptr, offset, value):
        block, _offset = self.location(ptr, offset)
        if self.target is not None and (block is self.target or block is self.target.fields[40]):
            if self.mode.fields[0] != 0:
                assert self.container_held == [self.target], "changed without the set's lock"
            else:
                assert self.depth > 0, "changed without the graph lock"
        super().write(ptr, offset, value)

    def container_lock(self, objs):
        # An add or contains of an int or str holds this lock alone. The
        # other commits need the graph lock too (Memory.plan_commit).
        assert not self.container_held
        self.container_held = objs

    def container_unlock(self, objs):
        super().container_unlock(objs)
        self.releases += 1
        self.check()

    def unlock(self):
        assert not self.container_held
        super().unlock()
        self.releases += 1
        self.check()

    def try_init(self, field, source):
        assert self.read(field, 0) is None
        value = self.read(source, 0)
        if isinstance(value, _Object):
            value.refs += 1
        self.write(field, 0, value)
        return 1

    def plan_finish(self, plan):
        self.before_drop()
        super().plan_finish(plan)

    def incref(self, value):
        if isinstance(value, _Object):
            assert value.alive
            value.refs += 1

    def decref(self, value):
        """The one-transaction removal drops the key it took out itself."""
        self.before_drop()
        if isinstance(value, _Object):
            assert value.alive
            value.refs -= 1

    def before_drop(self):
        assert self.depth == 0 and not self.container_held
        self.check()
        self.at_finish.append(self.values(self.target))

    @staticmethod
    def held(value):
        """Alive whatever becomes of the caller's reference: by a lease, or
        by an owner of the operation's own."""
        return value.leases > 0 or value.refs > 1

    def user_code(self, *operands):
        if any(isinstance(operand, _Object) for operand in operands):
            assert self.held(self.target), "the set is not held"
            assert self.depth == 0 and not self.container_held
            self.check()

    def hash(self, obj):
        self.user_code(obj)
        if isinstance(obj, _Object):
            assert obj.alive and self.held(obj), "the key is not held"
            self.collect("callback")
            return hash(obj.value)
        return super().hash(obj)

    def equal(self, lhs, rhs):
        self.user_code(lhs, rhs)
        return super().equal(lhs, rhs)


def test_py_obj_next_roots_internal_iterator_state_across_call_and_equality():

    py_source = (RUNTIME_DIR / "py" / "py_iter.py").read_text(encoding="utf-8")
    py_body = py_source.split("def py_obj_next(it_obj):", 1)[1].split(
        '@c_abi_export("py_enumerate_list")', 1
    )[0]
    # The sentinel comparison may run user code; the iterator state is read
    # back from its slot afterwards and the sentinel released after it.
    eq_at = py_body.index("is_stop: int = py_obj_eq(")
    assert py_body.index("py_decref(load_ptr(sentinel_slot, 0))", eq_at) > eq_at
    done_at = py_body.index("store_i64(it_obj, 24, -2)", eq_at)
    assert py_body.rindex("load_ptr(it_slot, 0)", eq_at, done_at) < done_at


def test_tuple_method_scans_share_rooted_callback_and_owned_element_cleanup():

    py_source = (RUNTIME_DIR / "py" / "py_tuple.py").read_text(encoding="utf-8")
    py_scan = py_source.split("def _tuple_method_scan(", 1)[1].split(
        '@c_abi_export("py_tuple_count")', 1
    )[0]
    eq_at = py_scan.index("equal: int = py_obj_eq(")
    assert py_scan.index("py_decref(element)", eq_at) > eq_at


def test_dict_get_contains_use_rooted_restartable_hash_equality_lookup():
    # The equality candidate is retained and compared outside the lock, and
    # the probe goes on only in the tables it read. What another carrier may
    # do meanwhile is in test_dict_shared_table_model.py.

    py_source = (RUNTIME_DIR / "py" / "py_dict.py").read_text(encoding="utf-8")
    py_probe = py_source.split("def _dict_probe_rooted(", 1)[1].split("\n\n\n", 1)[0]
    eq_at = py_probe.index("equal = py_obj_eq(candidate, key)")
    retained_at = py_probe.index("_dict_retain_locked(\n                        candidate_slot")
    unlocked_at = py_probe.rindex("_dict_probe_unlock(d, graph)", 0, eq_at)
    locked_at = py_probe.index("_dict_probe_lock(d, graph)", eq_at)
    assert retained_at < unlocked_at < eq_at < locked_at
    assert locked_at < py_probe.index("_dict_same_tables_locked(", locked_at)
    # A hash that is code of the program runs with owners of the operands,
    # before the operation starts.
    py_read = py_source.split("def _dict_rooted_op(", 1)[1].split("\n\n\n", 1)[0]
    owned_at = py_read.index("py_incref(key)")
    hashed_at = py_read.index("py_obj_hash(key)")
    assert owned_at < hashed_at < py_read.index("_dict_rooted_attempts(") < py_read.index("py_decref(key)")
    assert "_dict_probe_rooted(" in py_source.split("def _dict_rooted_attempts(", 1)[1].split("\n\n\n", 1)[0]


def test_set_contains_uses_rooted_restartable_hash_equality_lookup():
    # The model fails when an operand has no lease while __hash__ or __eq__
    # runs. All keys here share one hash.
    for container_mode in (0, 1):
        # The comparison with 1 replaces the table. Probing on in the old
        # table would miss 2, which is now in the first slot.
        shared = _SharedSet({_Collision(1)}, container_mode)
        shared.on_equal = lambda: shared.replace_table({_Collision(2)})
        assert shared.run("py_set_contains", _Collision(2)) == 1
        assert shared.on_equal is None

        # The equal key is removed while it is compared.
        shared = _SharedSet({_Collision(1)}, container_mode)
        shared.on_equal = lambda: shared.replace_table(set())
        assert shared.run("py_set_contains", _Collision(1)) == 0
        assert shared.on_equal is None


def test_set_remove_commits_tombstone_and_size_before_decref_finish():
    for container_mode in (0, 1):
        for key in (_Collision(2), 7):
            shared = _SharedSet({_Collision(1), key}, container_mode)
            assert shared.run("py_set_remove", key) == 0
            # Finish drops the removed key and can run its finalizer, which
            # must find the set without the key and unlocked.
            assert shared.at_finish and all(seen == {_Collision(1)} for seen in shared.at_finish)
            size, fill = shared.target.fields[16], shared.target.fields[32]
            assert (size, fill) == (1, 2), "the slot keeps a tombstone"


def test_set_add_commits_key_hash_and_counters_under_graph_lock():
    # An int takes the one-transaction path, the other key the rooted one.
    for container_mode in (0, 1):
        for key in (_Collision(2), 7):
            shared = _SharedSet({_Collision(1)}, container_mode)
            shared.run("py_set_add", key)
            assert shared.values(shared.target) == {_Collision(1), key}
            assert shared.releases > 0
            # A second add after a removal takes the tombstone: fill stays.
            assert shared.run("py_set_remove", key) == 0
            shared.run("py_set_add", key)
            assert shared.values(shared.target) == {_Collision(1), key}
            assert shared.target.fields[32] == 2


def test_strict_cext_managed_dealloc_flag_matches_public_bit62_abi():
    header = (REPO_ROOT / "utils" / "fake_libc_include" / "Python.h").read_text(encoding="utf-8")
    flags = {name: 1 << int(shift) for name, shift in
             _re.findall(r"#define (P\w+_TPFLAGS_\w+) \(1UL << (\d+)\)", header)}
    managed = flags["PCC_TPFLAGS_MANAGED_DEALLOC"]
    assert managed == 1 << 62
    # The runtime's own extension types publish the flag. Deallocation does
    # not depend on it: tp_dealloc runs for every extension type, as in
    # CPython (test_pcc_native_extension_loader.py runs both kinds).
    # A slice and a context variable are pcc's own objects. PyType_Ready adds
    # the READY bit.
    for name in ("seqiter",):
        words = {}

        def store(_type, offset, value):
            words[offset] = value

        namespace = {
            "global_addr": str, "cstr": str, "function_addr": str,
            "atomic_load_i32": lambda _type, _offset, _order: 0, "store_i64": store, "store_ptr": store,
            "pcc_capi_cext_tag_for": lambda _type: 0, "_fill_methods": lambda: None,
            "PyType_Ready": lambda _type: 0,
        }
        _load_functions(RUNTIME_DIR / "py" / f"py_capi_{name}_runtime.py", [f"_{name}_type"], namespace)
        namespace[f"_{name}_type"]()
        expected = flags["Py_TPFLAGS_HAVE_GC"] | managed
        assert words[176] == expected, name
