"""Error cleanup keeps the selecting exception across reentrant disposal.

These run production lowering against a moving-root model, including the real
weakref callback boundary. Host IR and stack-map checks are separate from the
still-required native qualification with a source-matched runtime.
"""

import os
from pathlib import Path
import re
import subprocess
import sys
import textwrap
from types import SimpleNamespace

import pytest

from pcc.frontends.python.codegen.call_object_lowering import CallObjectLoweringMixin
from pcc.frontends.python.codegen.ownership_lowering import OwnershipLoweringMixin
from tests.python.owned_regression_support import (
    assert_owned_program,
    assert_reference_program,
    explicit_owned_runtime,
)
from tests.python.runtime_body_model import RUNTIME, load_functions
from tests.python.test_gc0_weakref_batch import WeakBatch


class CleanupModel(CallObjectLoweringMixin):
    _value_is_never_gc_object = OwnershipLoweringMixin._value_is_never_gc_object

    def __init__(self, owners, callback, move, pending=True, *, backend=0):
        self.pending = 900 if pending else 0
        self.original = self.pending
        # py_exc_pending_threads: this thread counts while its slot is set.
        self.pending_threads = int(pending)
        self.tls_handle = int(pending)
        self.saved = None
        self.roots = {name: 100 + index * 2 for index, name in enumerate(owners)}
        self.registered = list(owners)
        self.retired = []
        self.flags = {}
        self.events = []
        self.callback = callback
        self.move = move
        self.callback_count = 0
        self.builder = SimpleNamespace(
            _block="entry", position_at_end=self.position, call=self.call,
            branch=lambda target: self.events.append(("branch", target)),
            store=self.store_flag, _direct_indexed_no_text=False,
        )
        self.current_function = SimpleNamespace(append_basic_block=lambda label: label)
        self.module = SimpleNamespace(globals={"py_tls_exc_swap_slot": "py_tls_exc_swap_slot"})
        self.runtime = {name: name for name in (
            "pcc_gc_store_root", "py_current_exception", "py_clear_exception",
            "pcc_gc_load_ptr", "py_raise", "pcc_gc_foreign_lease_release",
            "py_cleanup_one_root_preserving_exception",
            "py_cleanup_two_roots_preserving_exception",
            "py_cleanup_three_roots_preserving_exception",
            "py_cleanup_four_roots_preserving_exception",
            "py_cleanup_five_roots_preserving_exception",
            "py_cleanup_one_lease_preserving_exception",
        )}
        self._slot_call_root_records = [(name, None, True) for name in owners]
        self._slot_call_borrowed_operands = {}
        self._slot_call_read_operands = {}
        # Reuse the raw-memory/RC model that loads py_weakref.py through the
        # shared runtime_body_model loader. Its production GC0 queue retains
        # weakrefs; tracing collectors instead use the relocation-aware scan.
        self.weakrefs = WeakBatch(backend)
        self.weakref_forwarding = {}
        self.weakref_relocation_reads = []
        self.callback_transfers = []
        self.weakref_ns = self.weakrefs.ns
        self.weakref_ns.update(
            py_clear_exception=self.clear,
            # Cleanup transfers pending TLS to its registered owner before
            # disposal. An unexpected nonempty TLS must not be hidden here.
            py_current_exception=lambda: self.pending,
            pcc_gc_note_relocation_read=self.weakref_resolve,
            py_tuple_new=self.weakref_tuple_new,
        )
        if backend == 0:
            # Observe the real source-loaded take, not a substitute store.
            # Immediate disposal moves the sole field owner into the queue.
            take = self.weakref_ns["pcc_gc_take_slot"]
            def observe_take(slot):
                value = self.weakrefs.load(slot)
                before = self.weakrefs.refcounts[value]
                result = take(slot)
                assert result == value and self.weakrefs.load(slot) == 0
                assert self.weakrefs.refcounts[value] == before
                self.callback_transfers.append((slot, value))
                return result
            self.weakref_ns["pcc_gc_take_slot"] = observe_take
            # Unlike the batch model's general retaining store double, the
            # actual counted store drops the outgoing field reference.
            store_ns = dict(
                load_i32=lambda name, offset: {
                    "pcc_gc_config_initialized": 1,
                    "pcc_gc_backend_selected": 0,
                    "pcc_diagnostics_runtime_log_fast_state": 0,
                }[name],
                global_addr=lambda name: name,
                ptr_is_null=lambda value: int(value == 0),
                ptr_eq=lambda left, right: int(left == right),
                pcc_gc_backend=lambda: 0,
                load_ptr=self.weakrefs.load, store_ptr=self.weakrefs.store,
                py_incref=self.weakrefs.incref, py_decref=self.weakrefs.decref,
            )
            load_functions(RUNTIME / "py_obj.py", {"pcc_gc_store_ptr"}, store_ns)
            self.weakref_ns["pcc_gc_store_ptr"] = store_ns["pcc_gc_store_ptr"]
        self.swap_ns = dict(
            global_load_ptr=lambda name: (
                self.pending if name == "py_tls_current_exc_storage" else self.tls_handle
            ),
            load_ptr=self.root_word,
            global_store_ptr=self.tls_store, global_addr=lambda name: name,
            null=lambda: 0, ptr_is_null=lambda value: int(value == 0),
            pcc_gc_load_ptr=lambda owner, slot: (
                self.pending if slot == "py_tls_current_exc_storage" else self.roots[slot]
            ),
            pcc_gc_scheduler_root_register_handle=self.register_tls,
            pcc_gc_scheduler_root_unregister_handle=lambda handle: None,
            pcc_platform_abort=lambda: pytest.fail("TLS root registration failed"),
            pcc_py_gc_minor_graph_lock=lambda: None,
            pcc_py_gc_minor_graph_unlock=lambda: None,
            # Container mode reads 0 and the thread has no unregistering exit,
            # so the swap keeps the graph lock and releases an emptied root.
            load_i32=lambda name, offset: 0,
            pcc_thread_exit_unregisters=lambda: 0,
            pcc_gc_note_slot_write_barrier=lambda *_: None,
            store_ptr=lambda slot, offset, value: self.roots.__setitem__(slot, value),
            atomic_rmw_i64=self.count_pending,
        )
        load_functions(RUNTIME / "py_substrate.py", {"py_tls_exc_swap_slot", "_exc_root_handle_released_when_empty"}, self.swap_ns)

    def position(self, block):
        self.builder._block = block

    def _fresh(self, label):
        return label

    def _as_gc_ptr(self, slot):
        return slot

    def _alloca_in_entry(self, _type, *, name, init_null):
        assert init_null
        self.saved = name
        self.roots[name] = 0
        return name

    def _gc_one_slot_frame_map(self):
        return "one owned slot"

    def _emit_current_gc_frame_enter_lifo(self, frame_map, slot):
        assert not self.roots[slot]
        self.registered.append(slot)
        self.collect()
        self.events.append(("register", slot))

    def _emit_gc_frame_leave_lifo_for_slot(self, slot):
        assert self.roots[slot] == 0
        assert self.registered and self.registered[-1] == slot, (slot, self.registered)
        self.registered.pop()
        if slot == self.saved:
            assert self.pending == self.original
            self.events.append(("retire-exception", slot))
        else:
            self.retired.append(slot)
            self.events.append(("retire-owner", slot))

    def store_flag(self, value, flag):
        self.flags[flag] = value.value
        self.events.append(("flag", flag))

    def root_word(self, slot, offset):
        assert offset == 0
        return self.roots[slot]

    def tls_store(self, name, value):
        if name == "py_tls_current_exc_storage":
            self.pending = value
        else:
            assert name == "py_tls_current_exc_root_handle"
            self.tls_handle = value

    def register_tls(self, slot):
        assert slot == "py_tls_current_exc_storage"
        self.collect()
        return 1

    def set_pending(self, value):
        """py_tls_exc_set: the slot and its py_exc_pending_threads share."""
        self.pending_threads += int(bool(value)) - int(bool(self.pending))
        self.pending = value

    def clear(self):
        self.set_pending(0)
        self.events.append(("clear",))

    def count_pending(self, op, base, offset, value, order):
        assert (op, base, offset, order) == ("add", "py_exc_pending_threads", 192, "relaxed")
        self.pending_threads += value

    def weakref_resolve(self, value):
        self.weakref_relocation_reads.append(value)
        return self.weakref_forwarding.get(value, value)

    def weakref_tuple_new(self, size):
        args = self.weakrefs.tuple_new(size)
        if self.weakrefs.backend == 0:
            # Count-based invalidation forgets the callback attribute before
            # creating its argument. A counted hold must keep the same
            # callback alive; only a moving collector could relocate it.
            assert self.weakrefs.load(self.live_weakref, 24) == 0
            assert self.weakrefs.refcounts[0x8000] == 1
            self.collect()
        elif self.move:
            # Allocation invalidates the callback borrowed before tuple_new.
            # The production callback boundary must reload its owner's slot.
            self.weakrefs.store(self.live_weakref, 24, 0x8100)
            self.weakrefs.callbacks[0x8000] = lambda _wr: pytest.fail(
                "weakref callback was not reloaded after allocation"
            )
            self.collect()
        return args

    def prepare_weakrefs(self, target):
        self.weakref_target = target
        self.unrelated_target = target + 2
        self.unrelated_weakref = self.weakrefs.ref(self.unrelated_target)
        self.silent_weakref = self.weakrefs.ref(target)
        self.live_weakref = self.weakrefs.ref(target, 0x8000)
        self.weakrefs.callbacks.update({
            0x8000: self.weakref_callback,
            0x8100: self.weakref_callback,
        })
        if self.weakrefs.backend == 0:
            self.weakrefs.refcounts[0x8000] = 1  # Only the callback field owns it.
            self.weakrefs.callbacks[0x8100] = lambda _wr: pytest.fail(
                "counted callback was replaced instead of retained"
            )
        if self.move and self.weakrefs.backend != 0:
            stale = target + 0x200000
            self.weakrefs.store(self.live_weakref, 16, stale)
            self.weakref_forwarding[stale] = target
            self.weakref_forwarding[self.unrelated_target] = self.unrelated_target + 1000

    def assert_weakrefs_retired(self):
        weakrefs = self.weakrefs
        assert weakrefs.calls == [self.live_weakref]
        assert weakrefs.load(self.live_weakref, 16) == 0
        assert weakrefs.load(self.silent_weakref, 16) == 0
        unrelated = self.unrelated_target
        if self.move and weakrefs.backend != 0:
            unrelated += 1000
        assert weakrefs.load(self.unrelated_weakref, 16) == unrelated
        assert all(weakrefs.refcounts[wr] == 1 for wr in (
            self.live_weakref, self.silent_weakref, self.unrelated_weakref,
        ))
        assert not weakrefs.tuples
        assert len(weakrefs.tuple_allocated) == 1
        assert weakrefs.raw_freed == weakrefs.allocated
        assert weakrefs.managed_freed == weakrefs.tuple_allocated
        assert weakrefs.freed == weakrefs.tuple_allocated + weakrefs.allocated
        # GC0 must prepare and free a counted callback queue, whereas tracing
        # must actually take the old relocation-aware chain walk.
        if weakrefs.backend == 0:
            assert weakrefs.load(self.live_weakref, 24) == 0
            assert weakrefs.refcounts[0x8000] == 0
            assert self.callback_transfers == [(self.live_weakref + 24, 0x8000)]
            assert weakrefs.events.count(("retain", 0x8000)) == 0
            assert weakrefs.events.count(("release", 0x8000)) == 1
            assert weakrefs.malloc_calls == 1
            assert self.weakref_relocation_reads == []
            assert weakrefs.events.count(("retain", self.live_weakref)) == 2
        else:
            assert weakrefs.malloc_calls == 0
            assert len(self.weakref_relocation_reads) == 3
            assert weakrefs.events.count(("retain", self.live_weakref)) == 1

    def collect(self):
        if not self.move:
            return
        # Rewrite authoritative roots after a callback. Restoring a borrowed
        # pre-disposal exception or releasing a stale raw operand would fail.
        old = self.original
        for name, value in self.roots.items():
            if value:
                self.roots[name] = value + 1000
        if self.pending:
            self.pending += 1000
        self.original = old + 1000 if old else 0
        self.events.append(("collect",))

    def weakref_callback(self, wr):
        assert wr == self.live_weakref
        assert self.pending == 0
        assert self.weakrefs.load(wr, 16) == 0
        if self.weakrefs.backend == 0:
            assert self.weakrefs.load(wr, 24) == 0
            assert self.weakrefs.refcounts[0x8000] == 1
            assert self.callback_transfers == [(wr + 24, 0x8000)]
        # Only GC0 clears the whole target cut before invoking the callback.
        assert self.weakrefs.load(self.silent_weakref, 16) == (
            0 if self.weakrefs.backend == 0 else self.weakref_target
        )
        assert self.weakrefs.load(self.unrelated_weakref, 16) == self.unrelated_target
        self.callback_count += 1
        self.collect()
        self.set_pending(-1)  # The real weakref boundary clears an unraisable error.
        return 0

    def call(self, runtime, arguments, **_kwargs):
        if runtime.startswith("py_cleanup_"):
            from pcc.ir.compat import ir
            # Execute the production helper against the same moving-root model.
            namespace = dict(
                C_POINTER_SIZE=8, null=lambda: 0,
                stack_alloc=lambda size: self._alloca_in_entry(None, name="helper.exception", init_null=True),
                store_ptr=lambda slot, offset, value: self.roots.__setitem__(slot, value),
                global_addr=lambda name: name,
                pcc_gc_frame_enter_lifo=self._emit_current_gc_frame_enter_lifo,
                pcc_gc_frame_leave_lifo=self._emit_gc_frame_leave_lifo_for_slot,
                py_tls_exc_swap_slot=lambda slot: self.call("py_tls_exc_swap_slot", [slot]),
                py_clear_exception=self.clear,
                pcc_gc_try_clear_nonfinal_root=lambda slot: 0,  # Collector probe.
                pcc_gc_store_root=lambda slot, value: self.call("pcc_gc_store_root", [slot, ir.Constant(ir.IntType(8).as_pointer(), None)]),
                pcc_gc_foreign_lease_release=lambda slot, token: self.call("pcc_gc_foreign_lease_release", [slot, token]),
            )
            load_functions(RUNTIME / "py_cleanup_runtime.py", {runtime}, namespace)
            return namespace[runtime](*arguments)
        if runtime == "py_tls_exc_swap_slot":
            self.swap_ns[runtime](arguments[0])
            self.events.append(("swap", arguments[0]))
            return
        if runtime == "py_current_exception":
            return self.pending
        if runtime == "py_clear_exception":
            return self.clear()
        if runtime == "pcc_gc_load_ptr":
            return self.roots[arguments[1]]
        if runtime == "py_raise":
            assert arguments[0] == self.original
            self.set_pending(arguments[0])
            self.events.append(("restore", self.pending))
            return
        if runtime == "pcc_gc_foreign_lease_release":
            self.events.append(("lease", arguments[0]))
            return 0
        assert runtime == "pcc_gc_store_root"
        slot, value = arguments
        assert value.value is None
        old = self.roots[slot]
        assert slot in self.registered
        self.roots[slot] = 0  # Publication precedes finalizers and collection.
        self.events.append(("dispose", slot))
        if not old or self.callback_count:
            return
        if self.callback == "weakref":
            self.prepare_weakrefs(old)
            self.weakref_ns["py_weakref_invalidate"](old)
            self.assert_weakrefs_retired()
        else:
            self.callback_count += 1
            saved = self.pending
            self.collect()
            self.set_pending(-1)  # __del__ raises after collection.
            # The production __del__ boundary preserves caller TLS.
            self.set_pending(saved + (1000 if self.move and saved else 0))


@pytest.mark.parametrize("owners", [
    ("output", "argument"),
    ("output", "source", "keys"),
    ("output", "source", "keys", "key", "value"),
    ("output", "callee", "argument"),
], ids=("two-root-error", "dict-keys-error", "dict-item-error", "generic-call-error"))
@pytest.mark.parametrize("callback", ["weakref", "finalizer"])
@pytest.mark.parametrize("move", [False, True])
@pytest.mark.parametrize("pending", [False, True])
def test_real_cleanup_preserves_exception_and_retires_owners(owners, callback, move, pending):
    # Keep the existing pytest node matrix while exercising both production
    # invalidation branches for every pending-exception/relocation scenario.
    for backend in (0,):
        model = CleanupModel(owners, callback, move, pending, backend=backend)
        model._slot_call_cleanup_block(owners, "handler")
        assert model.pending == model.original, "root disposal lost the selecting exception"
        assert model.pending_threads == int(bool(model.pending))
        assert model.callback_count == 1
        assert model.retired == list(reversed(owners))
        kinds = [event[0] for event in model.events]
        assert max(i for i, kind in enumerate(kinds) if kind == "dispose") < kinds.index("retire-exception")
        assert kinds.index("retire-exception") < kinds.index("retire-owner")
        assert model.registered == [] and not any(model.roots.values())
        assert model.events[-1] == ("branch", "handler")
        assert model.builder._block == "entry"

        if callback == "weakref":
            # A failed queue allocation must abort GC0 before clearing any
            # weak target or calling user code. Tracing has no such allocation
            # and must finish normally with the same allocator failure armed.
            failure = CleanupModel(owners, callback, move, pending, backend=backend)
            failure.weakrefs.fail_at = 1
            if backend == 0:
                with pytest.raises(RuntimeError, match="^abort$"):
                    failure._slot_call_cleanup_block(owners, "handler")
                assert failure.weakrefs.malloc_calls == 1
                assert failure.callback_count == 0
                assert failure.weakrefs.calls == []
                assert failure.weakrefs.load(failure.live_weakref, 16) == failure.weakref_target
                assert failure.weakrefs.load(failure.silent_weakref, 16) == failure.weakref_target
                assert failure.weakrefs.load(failure.live_weakref, 24) == 0x8000
                assert failure.weakrefs.refcounts[0x8000] == 1
                assert failure.pending == 0
                assert failure.roots[failure.saved] == failure.original
                assert failure.registered[-1] == failure.saved
            else:
                failure._slot_call_cleanup_block(owners, "handler")
                assert failure.pending == failure.original
                assert failure.callback_count == 1
                assert failure.registered == [] and not any(failure.roots.values())


def test_lease_only_cleanup_preserves_exception_with_balanced_helper_owner():
    model = CleanupModel((), "weakref", False)
    model._slot_call_cleanup_block((), "handler", (("argument", 1),))
    assert model.pending == model.original
    assert model.callback_count == 0 and model.registered == []
    assert [event[0] for event in model.events] == [
        "register", "swap", "lease", "clear", "swap", "retire-exception", "branch",
    ]


@pytest.mark.parametrize("pending", [False, True])
def test_empty_output_root_still_balances_cleanup_without_callback(pending):
    model = CleanupModel(("output",), "weakref", True, pending)
    model.roots["output"] = 0
    model._slot_call_cleanup_block(("output",), "handler")
    assert model.pending == model.original
    assert model.callback_count == 0
    assert model.registered == [] and not any(model.roots.values())


def test_combined_cleanup_saves_exception_before_releasing_leases_and_roots():
    model = CleanupModel(("output", "argument"), "weakref", True)
    model._slot_call_cleanup_block(("output", "argument"), "handler", (("argument", 1),))
    events = [event[0] for event in model.events]
    assert events.index("swap") < events.index("lease") < events.index("dispose")
    assert model.pending == model.original and model.registered == []


def test_generator_cleanup_clears_flags_but_retains_function_root_frames():
    owners = ("output", "argument")
    model = CleanupModel(owners, "weakref", True)
    model._slot_call_root_records = [(name, name + ".owned", False) for name in owners]
    model.flags = {name + ".owned": 1 for name in owners}
    model._slot_call_cleanup_block(owners, "handler")
    assert model.pending == model.original
    assert model.registered == list(owners) and model.retired == []
    assert not any(model.roots.values()) and not any(model.flags.values())
    for name in owners:
        assert model.events.index(("flag", name + ".owned")) < model.events.index(("dispose", name))


def assert_dict_copy_error_cleanup(body):
    """Check the edge of the copying call, its owner set and TLS scope."""
    aliases = dict(re.findall(r"(%[\w.]+) = bitcast ptr (%[\w.]+) to ptr", body))

    def original(slot):
        while slot in aliases:
            slot = aliases[slot]
        return slot

    blocks = dict(re.findall(r"^([\w.]+):\n(.*?)(?=^[\w.]+:|\Z)", body, re.M | re.S))

    def reachable(start):
        visited, queue = set(), [start]
        while queue:
            name = queue.pop()
            if name in visited:
                continue
            visited.add(name)
            queue.extend(re.findall(r"label %([\w.]+)", blocks.get(name, "")))
        return visited

    cleanup_by_owners = {}
    for name, block in blocks.items():
        if not name.startswith("call.slot.cleanup."):
            continue
        # One helper saves the pending exception, clears the owners it is given
        # and restores the exception; the block then only ends the root frames.
        helpers = re.findall(r"@py_cleanup_\w+_roots?_preserving_exception\(([^)]*)\)", block)
        if not helpers:
            continue  # Lease-only cleanup cannot finalize an operand.
        assert len(helpers) == 1, block
        slots = [original(slot) for slot in re.findall(r"ptr (%[\w.]+)", helpers[0])]
        owners = frozenset(slot.split(".operand")[0].lstrip("%") for slot in slots)
        assert "@py_current_exception" not in block and "@pcc_gc_store_root" not in block, block
        leaves = re.findall(r"@pcc_gc_frame_leave_lifo\w*\(ptr (%[\w.]+)\)", block)
        left = [original(slot) for slot in leaves]
        assert left == left[:1] + [slot for slot in reversed(slots) if slot not in left[:1]], block
        assert "err.exit" in reachable(name), block
        cleanup_by_owners.setdefault(owners, set()).add(name)

    # The mapping stays in its parameter's slot, which keeps it.
    cleanup = cleanup_by_owners[frozenset({"dict.constructor.result"})]
    calls = [name for name, block in blocks.items() if "@py_dict_update_slots(" in block]
    assert calls and all(reachable(name) & cleanup for name in calls)


def test_cleanup_scopes_do_not_enroll_function_owners():
    from tests.python.test_slot_call_lexical_roots import _emit

    codegen, text = _emit("def probe(source: dict, value):\n    return dict(source, name=value)\n")
    # Plain owners take the runtime helpers; no cleanup-local exception
    # owner exists, inline or not, among the function's owners.
    assert "@py_cleanup_one_root_preserving_exception(" in text
    assert not any("call.slot.exception" in name for name in codegen._owned_local_names)
    assert not any("call.slot.exception" in name for name in codegen.env)


@pytest.mark.parametrize("source", [
    "source = {'a': 1}\ncopy = dict(source)\n",
    "def probe(source):\n    try:\n        return dict(source)\n    except Exception:\n        return None\n",
    "def probe(source):\n    try:\n        yield dict(source)\n    except Exception:\n        yield None\n",
])
def test_cleanup_local_frames_balance_at_module_function_and_generator_errors(source):
    from pcc.backend.self_backend_precise_stackmaps import build_stack_map_plans
    from pcc.backend.self_backend_prepare import prepare_module_for_target
    from pcc.backend.self_backend_x86_64_linux import _aggregate_returned_indirect
    from tests.python.test_slot_call_lexical_roots import _emit

    _codegen, text = _emit(source)
    assert ("@py_tls_exc_swap_slot(" in text
            or re.search(r"@py_cleanup_\w+_roots?_preserving_exception\(", text))
    prepared = prepare_module_for_target(text, aggregate_returned_indirect=_aggregate_returned_indirect)
    plans = build_stack_map_plans(prepared.functions, prepared.globals_, target="x86_64-linux")
    assert len(plans) == len(prepared.functions)


PROGRAM = textwrap.dedent('''\
    import gc
    import weakref

    events = []
    references = []
    selected = ValueError("selected")

    class Token:
        def __init__(self, raises):
            self.raises = raises
        def __del__(self):
            events.append("finalizer")
            gc.collect()
            if self.raises:
                raise RuntimeError("unraisable finalizer")

    def callback(reference):
        events.append("weakref")
        gc.collect()

    def make(raises):
        token = Token(raises)
        references.append(weakref.ref(token, callback))
        return token

    def fail():
        raise selected

    def consume(*, value, later, **extras):
        raise AssertionError("entered callee")

    def main():
        for raises in (False, True):
            events.clear()
            try:
                consume(value=make(raises), later=fail())
            except ValueError as caught:
                assert caught is selected
            else:
                raise AssertionError("lost selecting exception")
            gc.collect()
            assert events == ["finalizer", "weakref"]
            assert references[-1]() is None
        print("SLOT_CLEANUP_EXCEPTION_OK")

    main()
''')


TWO_ROOT_PROGRAM = textwrap.dedent('''\
    import gc
    import weakref

    events = []
    references = []
    selected = ValueError("two-root selected")

    class Token:
        def __del__(self):
            events.append("finalizer")
            gc.collect()

    def callback(reference):
        events.append("weakref")
        gc.collect()

    def make():
        token = Token()
        references.append(weakref.ref(token, callback))
        return token

    def fail():
        raise selected

    def consume(*arguments):
        raise AssertionError("entered callee")

    def probe(callee):
        # Unpacking requires an argument tuple. fail() raises before the
        # empty mapping is evaluated, while the first argument is owned.
        # The error goes to a handler: a function's own error exit empties
        # all of its operands.
        try:
            return callee(make(), fail(), **{})
        except KeyError:
            raise

    def main():
        try:
            probe(consume)
        except ValueError as caught:
            assert caught is selected
            # The completed argument's owner must have been released by
            # the two-root error edge before this handler can observe it.
            assert events == ["finalizer", "weakref"]
            assert references[-1]() is None
        else:
            raise AssertionError("lost selecting exception")
        gc.collect()
        assert events == ["finalizer", "weakref"]
        print("TWO_ROOT_CLEANUP_EXCEPTION_OK")

    main()
''')


def _assert_two_root_program_error_edge(program=TWO_ROOT_PROGRAM):
    from tests.python.test_owned_cleanup_helper_ir import verify_stackmaps
    from tests.python.test_shared_call_binding import _function
    from tests.python.test_slot_call_lexical_roots import _emit

    codegen, text = _emit(program, "two_root_cleanup")
    verify_stackmaps(text)
    body = _function(text, "user_two_root_cleanup_probe")
    assert "@py_list_new(" not in body and "@py_tuple_from_list(" not in body
    blocks = dict(re.findall(r"^([\w.]+):\n(.*?)(?=^[\w.]+:|^})", body, re.M | re.S))
    aliases = dict(re.findall(r"(%[\w.]+) = bitcast ptr (%[\w.]+) to ptr", body))

    def original(slot):
        while slot in aliases:
            slot = aliases[slot]
        return slot

    exact_edges = set()
    for name, block in blocks.items():
        call = re.search(
            r"@py_cleanup_two_roots_preserving_exception\(ptr (%[\w.]+), ptr (%[\w.]+)\)",
            block,
        )
        if call is None:
            continue
        roots = tuple(original(slot) for slot in call.groups())
        if not (".args.operand." in roots[0] and ".args.item.operand." in roots[1]):
            continue
        # These exact stack cells have production private-root provenance.
        # The leave must pair with the actual enter's local/mapped choice;
        # accepting a spelling without checking its owner would mask ABI drift.
        suffix = "_local_mapped" if codegen._precise_stack_frames_mapped else "_local"
        enter_symbol = "pcc_gc_frame_enter_lifo" + suffix
        leave_symbol = "pcc_gc_frame_leave_lifo" + suffix
        proofs = codegen._private_frame_scopes["user_two_root_cleanup_probe"]
        for root in roots:
            proof = [record for record in proofs.values() if str(record[1]) == root]
            assert len(proof) == 1 and proof[0][2] & 2
            assert proof[0][3][2] == enter_symbol
            frame_map, count, capacity = proof[0][4][2]
            assert count == capacity == 1 and frame_map.global_constant
            entries = re.findall(
                r"@" + enter_symbol + r"\(ptr ([%@][\w.]+), ptr (%[\w.]+)\)", body,
            )
            entries = [(mapping, slot) for mapping, slot in entries if original(slot) == root]
            assert len(entries) == 1
            # Resolve the map's cast too, including a direct global operand.
            map_aliases = dict(re.findall(r"(%[\w.]+) = bitcast ptr (@[\w.]+) to ptr", body))
            mapping = map_aliases.get(entries[0][0], entries[0][0])
            assert mapping == "@" + frame_map.name
        leaves = re.findall(
            r"@(pcc_gc_frame_leave_lifo(?:_local_mapped|_mapped|_local)?)\(ptr (%[\w.]+)\)",
            block,
        )
        assert tuple(original(slot) for _symbol, slot in leaves) == tuple(reversed(roots))
        assert all(symbol == leave_symbol for symbol, _slot in leaves)
        assert call.end() < block.index("@" + leave_symbol + "(")
        assert "@py_tls_exc_swap_slot(" not in block and "@pcc_gc_store_root(" not in block
        exact_edges.add(name)
    assert len(exact_edges) == 1
    failures = [name for name, block in blocks.items()
                if re.search(r"\bcall\b[^\n]*@user_two_root_cleanup_fail\(", block)]
    assert len(failures) == 1
    # Follow the successful publication/lease-status checks to the pending-TLS
    # check after fail(). A lease-failure edge alone does not witness this case.
    name = failures[0]
    visited = set()
    while True:
        assert name not in visited
        visited.add(name)
        block = blocks[name]
        branch = re.search(
            r"br i1 (%[\w.]+), label %([\w.]+), label %([\w.]+)", block,
        )
        assert branch is not None
        flag = re.search(r"(%[\w.]+) = call i64 \(\) @py_err_occurred\(\)", block)
        if flag is not None:
            assert re.search(
                re.escape(branch[1]) + r" = icmp ne i64 " + re.escape(flag[1]) + r", 0", block,
            )
            name = branch[2]
            break
        # The inline no-op lease gates (pcc_gc_leases_inert set, or a 0
        # token at release): both edges join before the status check.
        gate = re.search(re.escape(branch[1]) + r" = icmp ne i32 (%[\w.]+), 0", block)
        if gate is not None and re.search(
            re.escape(gate[1]) + r" = load i32, ptr @pcc_gc_leases_inert", block,
        ):
            name = branch[2]
            continue
        if ".lease.none." in branch[1] and re.search(
            re.escape(branch[1]) + r" = icmp eq i64 %[^,]+, 0", block,
        ):
            name = branch[2]
            continue
        assert re.search(re.escape(branch[1]) + r" = icmp slt i64 %[^,]+, 0", block)
        name = branch[3]
    # This pending-error edge must reach the exact helper through unconditional
    # cleanup branches, rather than merely being able to reach it in the CFG.
    while name not in exact_edges:
        assert name not in visited
        visited.add(name)
        branch = re.search(r"br label %([\w.]+)", blocks[name])
        assert branch is not None and "br i1 " not in blocks[name]
        name = branch[1]
    return text


def test_two_root_cleanup_program_reference_and_error_edge(tmp_path):
    assert_reference_program(TWO_ROOT_PROGRAM, "TWO_ROOT_CLEANUP_EXCEPTION_OK\n", tmp_path)
    (tmp_path / "two-root-cleanup.ll").write_text(_assert_two_root_program_error_edge())


def test_two_root_cyclic_program_reference_and_error_edge(tmp_path):
    from tests.python.two_root_lifecycle_support import TRACING_TWO_ROOT_PROGRAM

    assert_reference_program(TRACING_TWO_ROOT_PROGRAM, "TWO_ROOT_TRACING_CLEANUP_OK\n", tmp_path)
    (tmp_path / "two-root-cyclic-cleanup.ll").write_text(
        _assert_two_root_program_error_edge(TRACING_TWO_ROOT_PROGRAM),
    )


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_two_root_cleanup_error_path_native_five_gc(
    python_program_compiler, request, explicit_owned_runtime, tmp_path, capfd,
):
    from tests.python.two_root_lifecycle_support import (
        TRACING_TWO_ROOT_PROGRAM,
        assert_compiler_two_root_error_edge,
        assert_two_root_slots_native,
    )

    # Immediate reference-counted death and cyclic collection are separate
    # observations under the same collector, not alternative event orders.
    (tmp_path / "two-root-cleanup.ll").write_text(_assert_two_root_program_error_edge())
    (tmp_path / "two-root-tracing-cleanup.ll").write_text(
        _assert_two_root_program_error_edge(TRACING_TWO_ROOT_PROGRAM),
    )
    mode = request.node.callspec.params["python_program_compiler"]
    counted = tmp_path / "gc0"
    tracing = tmp_path / "tracing"
    slots = tmp_path / "slots"
    for directory in (counted, tracing, slots):
        directory.mkdir()
    assert_owned_program(
        TWO_ROOT_PROGRAM, "TWO_ROOT_CLEANUP_EXCEPTION_OK\n", counted,
        python_program_compiler, mode, explicit_owned_runtime, capfd,
        provenance_probe="2",
        emitted_ir_check=assert_compiler_two_root_error_edge,
        raw_spool_marker="TWO_ROOT_CLEANUP_EXCEPTION_OK",
    )
    # This native ABI witness checks NULL slots and the original TLS error
    # before any observing/producer thread can exit and hide a leaked root.
    assert_two_root_slots_native(
        python_program_compiler, mode, explicit_owned_runtime, slots, capfd,
    )
    assert_owned_program(
        TRACING_TWO_ROOT_PROGRAM, "TWO_ROOT_TRACING_CLEANUP_OK\n", tracing,
        python_program_compiler, mode, explicit_owned_runtime, capfd,
        provenance_probe="2",
        emitted_ir_check=assert_compiler_two_root_error_edge,
        raw_spool_marker="TWO_ROOT_TRACING_CLEANUP_OK",
    )


def test_cleanup_callback_program_reference(tmp_path):
    source = tmp_path / "reference.py"
    source.write_text(PROGRAM)
    result = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=10)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "SLOT_CLEANUP_EXCEPTION_OK\n"


@pytest.mark.integration
def test_cleanup_callback_program_native_five_gc(tmp_path):
    from tests.python.test_native_container_builtin_error_paths import _run_native

    assert os.environ.get("PCC_RUNTIME_ARCHIVE"), "Select an explicit source-matched runtime archive"
    result = _run_native(tmp_path, PROGRAM)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "SLOT_CLEANUP_EXCEPTION_OK\n"
    for backend in (0,):
        result = subprocess.run(
            [str(tmp_path / "prog.out")],
            env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
            capture_output=True, text=True, timeout=60,
        )
        assert result.returncode == 0, (backend, result.stdout, result.stderr)
        assert result.stdout == "SLOT_CLEANUP_EXCEPTION_OK\n", backend
