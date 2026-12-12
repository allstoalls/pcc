"""Stopped mutators retain raw roots even after blocking-entry frames return."""
from __future__ import annotations

import ast
import os
import subprocess
from pathlib import Path

import pytest


SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_thread_kernel_pthread.py"


class SnapshotMemory:
    def __init__(self):
        self.words = {}
        self.record = 0x8000
        self.low = 0x1000
        self.high = self.low + 64
        self.next = 0x10000
        self.freed = []
        self.allocations = []
        self.gray_worklist_events = []
        self.epoch = 1
        self.globals = {"pcc_tls_thread_record_py": self.record,
                        "pcc_thread_records_head_py": self.record,
                        "pcc_thread_conservative_roots_enabled": 1}
        self.words[self.record] = 0
        self.words[self.record + 32] = self.high - 16
        self.words[self.record + 48] = 0
        self.words[self.record + 56] = 0
        self.words[self.record + 64] = 0
        for offset in range(0, 64, 8):
            self.words[self.low + offset] = 0xABC000 + offset
        self.namespace = {
            "i64": int, "global_addr": lambda name: name,
            "global_load_ptr": self.globals.__getitem__,
            "atomic_load_i32": lambda name, offset, order: self.globals[name],
            "ptr_add": lambda base, offset: base + offset,
            "ptr_to_int": int, "ptr_is_null": lambda ptr: ptr == 0,
            "load_i64": lambda base, offset: self.words[base + offset],
            "load_ptr": lambda base, offset: self.words[base + offset],
            "store_i64": self.store, "store_ptr": self.store,
            "null": lambda: 0, "malloc": self.allocate, "free": self.freed.append,
            "memcpy": self.copy, "capture_gc_registers": self.capture,
            "pcc_platform_abort": self.abort,
            # Snapshot memory does not contain a persistent queue. Record its
            # publication boundary without claiming queue visibility coverage.
            "_thread_conservative_stack_high": lambda record, low: self.words[record + 32] + 16,
            "pcc_thread_world_stop_epoch_held": lambda: self.epoch,
            "call_void_ptr2": lambda callback, word, context: callback(word, context),
        }
        tree = ast.parse(SOURCE.read_text())
        selected = []
        names = {"_thread_snapshot_roots", "_thread_record_mark"}
        for node in tree.body:
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if node.target.id.startswith("_THREAD_"):
                    selected.append(node)
            if isinstance(node, ast.FunctionDef) and node.name in names:
                node.decorator_list = []
                selected.append(node)
        exec(compile(ast.Module(body=selected, type_ignores=[]), str(SOURCE), "exec"), self.namespace)

    def store(self, base, offset, value):
        self.words[base + offset] = value

    def allocate(self, size):
        result = self.next
        self.next += size + 256
        self.allocations.append(size)
        return result

    def copy(self, destination, source, size):
        assert size % 8 == 0
        for offset in range(0, size, 8):
            self.words[destination + offset] = self.words[source + offset]

    def capture(self, buffer):
        for offset in range(0, 128, 8):
            self.words[buffer + offset] = 0xDEF000 + offset
        return self.low

    def abort(self):
        raise RuntimeError("invalid stack snapshot")


@pytest.mark.parametrize("state", (1, 2))
def test_published_park_and_exit_snapshots_survive_source_stack_reuse(state):
    memory = SnapshotMemory()
    memory.namespace["_thread_record_mark"](state, 0x1238)
    for offset in range(0, 64, 8):
        memory.words[memory.low + offset] = 0
    data = memory.words[memory.record + 48]
    assert [memory.words[data + i] for i in range(0, 64, 8)] == [
        0xABC000 + i for i in range(0, 64, 8)
    ]
    assert memory.words[memory.record + 16] == state
    assert memory.words[memory.record + 24] == 0x1238


def test_disabled_snapshots_leave_the_existing_park_protocol_unchanged():
    memory = SnapshotMemory()
    memory.globals["pcc_thread_conservative_roots_enabled"] = 0
    memory.namespace["_thread_record_mark"](1, 0x1238)
    assert memory.allocations == []
    assert memory.words[memory.record + 56] == 0
    assert memory.words[memory.record + 16] == 1


def test_snapshot_storage_reuses_capacity_but_replaces_live_words():
    memory = SnapshotMemory()
    capture = memory.namespace["_thread_snapshot_roots"]
    capture(memory.record)
    first = memory.words[memory.record + 48]
    memory.words[memory.low] = 0xFACE
    capture(memory.record)
    assert memory.allocations == [64]
    assert memory.words[first] == 0xFACE
    memory.words[memory.record + 32] += 16
    memory.words[memory.low + 64] = 1
    memory.words[memory.low + 72] = 2
    capture(memory.record)
    assert memory.allocations == [64, 80]
    assert first in memory.freed
    assert memory.words[memory.record + 56] == 80


@pytest.mark.parametrize("high", (0, 0x1000 - 8, 0x1000 + 1073741825))
def test_invalid_stack_bounds_fail_before_copying(high):
    memory = SnapshotMemory()
    memory.words[memory.record + 32] = high - 16
    with pytest.raises(RuntimeError, match="invalid stack snapshot"):
        memory.namespace["_thread_snapshot_roots"](memory.record)
    assert memory.allocations == []
