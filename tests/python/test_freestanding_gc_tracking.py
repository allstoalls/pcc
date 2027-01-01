from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline
from pcc.frontends.python.codegen.runtime_abi import FREESTANDING_GC_RUNTIME_GLOBALS
from tests.owned_c_execution import COMPILER_SUPPORT, run_assembler, run_c_build


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
TRACKING_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_tracking.py"
STATE_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_state.py"
MANAGED_SOURCE = RUNTIME_DIR / "py" / "py_obj_gc.py"
COLLECTOR_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_cycle_collector.py"
MAKEFILE = RUNTIME_DIR / "Makefile"

PUBLIC_SYMBOLS = {"py_gc_track", "py_gc_untrack"}
INTERNAL_SYMBOLS = {
    # Where py_gc_track and py_gc_untrack go on, unless the only thread is done.
    "pcc_gc_track_shared",
    "pcc_gc_untrack_shared",
    # Per-thread batches of the flag-mode tracked count.
    "pcc_gc_tracked_count_note",
    "pcc_gc_tracked_count_flush",
    # The young log of generational collection.
    "pcc_gc_young_log_allocate",
    "pcc_gc_young_log_thread_exit",
    "pcc_gc_young_log_pace_full",
    # This thread's young collection request (thread-local; see
    # test_young_request_per_thread.py).
    "pcc_gc_young_request_set",
    "pcc_gc_young_requested",
    "pcc_gc_young_log_note",
    "pcc_gc_young_log_forget",
    "pcc_gc_young_log_collect",
    "pcc_gc_collect_logged_items",
    "pcc_gc_visit_young_log",
    "pcc_gc_release_tracked_view",
    "pcc_gc_materialize_one",
    "pcc_gc_young_log_reset",
    # The middle generation (pcc/proof/generations.py).
    "pcc_gc_middle_note",
    "pcc_gc_young_kept_in_middle",
    "pcc_gc_young_log_sweep",
    "pcc_gc_middle_drop",
    "pcc_gc_middle_rejoin",
    "pcc_gc_default_drain_deferred_nodes",
    "pcc_gc_default_table_lock",
    "pcc_gc_default_table_unlock",
    "pcc_gc_default_table_release_held",
    "pcc_gc_default_table_reacquire_held",
    "pcc_gc_default_unlink_tracked_node",
    "pcc_gc_tracked_node_pool_cached_count",
    "pcc_gc_tracked_node_pool_drain",
    "pcc_gc_tracked_node_recycle",
    "pcc_gc_tracked_node_pool_take",
    "pcc_gc_tracked_shard_address",
    "pcc_gc_tracked_shard_index",
    "pcc_gc_tracked_primary_index_cells",
    "pcc_gc_tracked_table_owned_by_current",
    "pcc_gc_tracked_shard_lock",
    "pcc_gc_tracked_shard_unlock",
    # GC0/count-free GC1/2 flag tracking and its cold temporary nodes.
    "pcc_gc_flag_only_tracking",
    "pcc_gc_track_flags_if_mortal",
    "pcc_gc_tracked_growth",
    "pcc_gc_tracked_materialize",
    "pcc_gc_tracked_dematerialize",
    "pcc_gc_tracking_enter_flag_mode",
}
RAW_FUNCTION_IMPORTS = {
    # The Darwin thread-local descriptor bootstrap of pcc_tls_tracked_delta.
    *(["tlv_bootstrap"] if sys.platform == "darwin" else []),
    # The young log keeps an entry only while its address is a live object.
    "pcc_gc_cycle_full_abort",
    "pcc_gc_young_sieve",
    "pcc_allocator_granule_object_slot",
    "pcc_gc_granule_is_object_start",
    "pcc_gc_managed_pointer_index_contains",
    "free",
    "malloc",
    "pcc_current_native_thread_token",
    "pcc_current_thread_id",
    "pcc_thread_safepoint",
    "pcc_thread_no_park_enter",
    "pcc_thread_no_park_exit",
    "pcc_platform_abort",
    "py_gc_index_insert",
    "py_gc_index_remove",
    # Collection-time discovery of the flagged objects.
    "pcc_allocator_object_cells_enumerate",
    "pcc_gc_managed_pointer_index_enumerate",
}
# A full log is looked through while no other thread runs.
RAW_PROCESS_IMPORTS = {"pcc_counts_alone"}
RAW_GLOBAL_IMPORTS = {
    # Generational collection: the young bit, the young view and its log.
    "pcc_gc_tracking_young_bit",
    "pcc_gc_tracking_young_view",
    "pcc_gc_young_log_chunks",
    "pcc_gc_young_handover_blocks",
    "pcc_gc_middle_blocks",
    "pcc_gc_young_log_lost",
    "pcc_gc_young_log_chunk_count",
    "pcc_gc_full_handover_active",
    "pcc_gc_full_phase",
    "pcc_gc_full_slice_pending",
    "pcc_gc_full_view_active",
    "pcc_gc_tracking_flag_mode",
    "pcc_gc_tracking_materialized",
    # py_gc_track schedules GC0's automatic cycle collection.
    "pcc_gc_tracked_after_collect",
    "pcc_gc_auto_step_pending",
    "py_gc_enabled",
    "py_gc_threshold0",
    "pcc_gc_deferred_node_free_head",
    "pcc_gc_table_lock_owner_token",
    "pcc_gc_table_lock_depth",
    "pcc_gc_tracked_shards",
    # Free nodes stay in their shards' pools; only the shared budget is global.
    "pcc_gc_tracked_node_pool_count",
    "py_gc_head",
    "py_gc_tracked_count",
}
# py_gc_track and py_gc_untrack skip the immutable empty-tuple image object
# by address (it has no tracked heap cell); py_tuple defines it, so it is an
# image import rather than a collector global.
RAW_IMAGE_IMPORTS = {
    "pcc_empty_tuple_storage",
}


def _exported_symbols(source: str) -> set[str]:
    return set(re.findall(r'@c_abi_export\("([^"]+)"\)', source))


def _compile_tracking_object(tmp_path: Path, emitter: str) -> tuple[Path, str]:
    llvm_ir = tmp_path / ("freestanding_gc_tracking_" + emitter + ".ll")
    pipeline.compile_python(
        str(TRACKING_SOURCE),
        str(llvm_ir),
        emit_llvm_only=True,
        python_library=True,
    )
    ir_text = llvm_ir.read_text(encoding="utf-8")
    source = llvm_ir
    if emitter == "self":
        from pcc.backend.self_backend_dispatch import emit_self_asm

        source = tmp_path / "freestanding_gc_tracking.s"
        source.write_text(emit_self_asm(ir_text), encoding="utf-8")
    obj = tmp_path / ("freestanding_gc_tracking_" + emitter + ".o")
    result = run_assembler(
        ["clang", "-c", str(source), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return obj, ir_text


def _harness_source(concurrent: bool) -> str:
    if concurrent:
        return r"""
#include "py_runtime.h"
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

enum { THREADS = 4, PER_THREAD = 256 };

typedef union {
    uint64_t align[2];
    unsigned char bytes[16];
} ObjectStorage;

static ObjectStorage objects[THREADS * PER_THREAD];
static void *tokens[THREADS];
static atomic_int named;

/* A raw pthread that calls into the runtime joins the live set; like a
 * PyGILState_Ensure thread it must leave it before it exits, or every later
 * stop-the-world waits for a thread that no longer exists. */

static void *track_range(void *raw) {
    intptr_t thread = (intptr_t)raw;
    tokens[thread] = pcc_current_native_thread_token();
    /* A token is unique among live threads: an exited thread's is used again.
     * Not registered yet, this thread cannot hold up a stop while it waits. */
    atomic_fetch_add(&named, 1);
    while (atomic_load(&named) < THREADS) sched_yield();
    int start = (int)thread * PER_THREAD;
    int end = start + PER_THREAD;
    for (int i = start; i < end; i++) {
        py_gc_track((PyObject *)objects[i].bytes);
    }
    pcc_thread_unregister_current();
    return NULL;
}

static void *untrack_range(void *raw) {
    intptr_t thread = (intptr_t)raw;
    int start = (int)thread * PER_THREAD;
    int end = start + PER_THREAD;
    for (int i = start; i < end; i++) {
        py_gc_untrack((PyObject *)objects[i].bytes);
    }
    pcc_thread_unregister_current();
    return NULL;
}

static void *collect_rounds(void *raw) {
    (void)raw;
    for (int i = 0; i < 256; i++) py_gc_collect();
    pcc_thread_unregister_current();
    return NULL;
}

/* The main thread is registered (py_gc_init polls a safepoint). Waiting in a
 * raw pthread_join, it must be in the blocking state, as a CPython thread
 * releases the GIL around a blocking call, or a stop never completes. */
static void join_all(pthread_t *threads, int count, pthread_t collector) {
    int64_t entered = pcc_thread_blocking_enter(__builtin_frame_address(0));
    for (int i = 0; i < count; i++) pthread_join(threads[i], NULL);
    pthread_join(collector, NULL);
    pcc_thread_blocking_leave(entered);
}

int main(void) {
    pthread_t threads[THREADS];
    pthread_t collector;
    memset(objects, 0, sizeof(objects));
    py_gc_init();
    if (pthread_create(&collector, NULL, collect_rounds, NULL) != 0) return 1;
    for (intptr_t i = 0; i < THREADS; i++) {
        if (pthread_create(&threads[i], NULL, track_range, (void *)i) != 0) return 2;
    }
    join_all(threads, THREADS, collector);
    for (int i = 0; i < THREADS; i++) {
        if (tokens[i] == NULL) return 5;
        for (int j = i + 1; j < THREADS; j++) {
            if (tokens[i] == tokens[j]) return 6;
        }
    }
    int tracked = 0;
    for (int i = 0; i < THREADS * PER_THREAD; i++) {
        tracked += (int)py_gc_is_tracked((PyObject *)objects[i].bytes);
    }
    printf("tracked:%lld,%d\n", (long long)py_gc_get_count(0), tracked);

    if (pthread_create(&collector, NULL, collect_rounds, NULL) != 0) return 4;
    for (intptr_t i = 0; i < THREADS; i++) {
        if (pthread_create(&threads[i], NULL, untrack_range, (void *)i) != 0) return 3;
    }
    join_all(threads, THREADS, collector);
    int remaining = 0;
    for (int i = 0; i < THREADS * PER_THREAD; i++) {
        remaining += (int)py_gc_is_tracked((PyObject *)objects[i].bytes);
    }
    printf("untracked:%lld,%d\n", (long long)py_gc_get_count(0), remaining);
    return 0;
}
"""
    return r"""
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

typedef union {
    uint64_t align[2];
    unsigned char bytes[16];
} ObjectStorage;

int main(void) {
    ObjectStorage first = {{0, 0}};
    ObjectStorage second = {{0, 0}};
    py_gc_init();
    py_gc_track(NULL);
    py_gc_track((PyObject *)(uintptr_t)1);
    printf("ignored:%lld\n", (long long)py_gc_get_count(0));
    py_gc_track((PyObject *)first.bytes);
    printf("first:%lld,%lld\n", (long long)py_gc_get_count(0),
           (long long)py_gc_is_tracked((PyObject *)first.bytes));
    py_gc_track((PyObject *)first.bytes);
    printf("duplicate:%lld\n", (long long)py_gc_get_count(0));
    py_gc_track((PyObject *)second.bytes);
    printf("second:%lld,%lld\n", (long long)py_gc_get_count(0),
           (long long)py_gc_is_tracked((PyObject *)second.bytes));
    py_gc_untrack((PyObject *)first.bytes);
    printf("untrack-first:%lld,%lld,%lld\n", (long long)py_gc_get_count(0),
           (long long)py_gc_is_tracked((PyObject *)first.bytes),
           (long long)py_gc_is_tracked((PyObject *)second.bytes));
    py_gc_untrack((PyObject *)first.bytes);
    py_gc_untrack((PyObject *)second.bytes);
    printf("empty:%lld\n", (long long)py_gc_get_count(0));
    return 0;
}
"""


def _link_harness(
    tmp_path: Path, name: str, archive: Path, *, concurrent: bool = False
) -> Path:
    source = tmp_path / (name + ".c")
    executable = tmp_path / name
    source.write_text(_harness_source(concurrent), encoding="utf-8")
    command = [
        "clang",
        "-std=c11",
        f"-I{RUNTIME_DIR / 'include'}",
        str(source),
        str(archive),
    ]
    if concurrent:
        command.append("-pthread")
    command.extend(["-o", str(executable)])
    result = run_c_build(command, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    return executable


def test_gc_tracking_has_one_strict_source_owner_and_one_unlink_rule():
    tracking = TRACKING_SOURCE.read_text(encoding="utf-8")
    managed = MANAGED_SOURCE.read_text(encoding="utf-8")
    collector = COLLECTOR_SOURCE.read_text(encoding="utf-8")
    makefile = MAKEFILE.read_text(encoding="utf-8")

    assert "__pcc_freestanding__ = True" in tracking
    assert _exported_symbols(tracking) == PUBLIC_SYMBOLS | INTERNAL_SYMBOLS
    assert _exported_symbols(managed).isdisjoint(PUBLIC_SYMBOLS | INTERNAL_SYMBOLS)
    assert "def _unlink_node(" not in managed
    assert "pcc_gc_default_unlink_tracked_node = extern(" in collector
    assert "freestanding_gc_tracking" in makefile

    state = STATE_SOURCE.read_text(encoding="utf-8")
    assert '"pcc_gc_tracked_shards"' in state
    assert '_SHARD_COUNT: i64 = 32' in tracking
    assert '_SHARD_STRIDE: i64 = 128' in tracking
    assert '_NODE_SHARD: i64 = 20' in tracking
    assert 'atomic_cas_i32(shard, _SHARD_LOCK, 0, 1, "acq_rel", "acquire")' in tracking
    assert 'atomic_store_i32(_tracked_shard_address(index), _SHARD_LOCK, 0, "release")' in tracking
    assert 'global_addr("pcc_gc_table_lock_owner_token")' in tracking
    assert 'global_addr("pcc_gc_table_lock_depth")' in tracking
    assert "pcc_current_native_thread_token()" in tracking
    assert "pcc_thread_safepoint()" in tracking
    assert "pcc_thread_no_park_enter()" in tracking
    assert "pcc_thread_no_park_exit()" in tracking
    assert "_POOL_LIMIT: i64 = 4096" in tracking
    assert "count >= _POOL_LIMIT" in tracking
    for name in ("_track_shared", "_untrack_shared"):
        port_body = tracking.split("def " + name, 1)[1].split("\n\n@", 1)[0]
        assert "_tracked_table_owned_by_current()" in port_body
        assert "_tracked_shard_lock(index)" in port_body
        assert "_tracked_shard_unlock(index)" in port_body


@pytest.mark.parametrize("emitter", ["llvm", "self"])
def test_gc_tracking_object_has_exact_raw_closure_and_atomic_lock(
    tmp_path: Path, emitter: str
):
    obj, ir_text = _compile_tracking_object(tmp_path, emitter)
    assert RAW_GLOBAL_IMPORTS <= FREESTANDING_GC_RUNTIME_GLOBALS

    undefined_result = subprocess.run(
        ["nm", "-u", str(obj)], capture_output=True, text=True, timeout=30
    )
    assert undefined_result.returncode == 0, (
        undefined_result.stdout + undefined_result.stderr
    )
    undefined = {
        line.split()[-1].lstrip("_")
        for line in undefined_result.stdout.splitlines()
        if line.strip()
    }
    assert undefined - COMPILER_SUPPORT == RAW_FUNCTION_IMPORTS | RAW_GLOBAL_IMPORTS | RAW_PROCESS_IMPORTS | RAW_IMAGE_IMPORTS

    symbols_result = subprocess.run(
        ["nm", "-g", str(obj)], capture_output=True, text=True, timeout=30
    )
    assert symbols_result.returncode == 0, symbols_result.stdout + symbols_result.stderr
    defined = {
        line.split()[-1].lstrip("_")
        for line in symbols_result.stdout.splitlines()
        if line.strip() and " U " not in line
    }
    # The object also defines its thread-local pending-count word.
    assert defined == PUBLIC_SYMBOLS | INTERNAL_SYMBOLS | {
        "pcc_tls_tracked_delta", "pcc_tls_young_log_chunk", "pcc_tls_young_log_unbuffered",
        "pcc_gc_cycle_young_request",
        # The log of the only thread.
        "pcc_alone_young_log",
    }
    assert "cmpxchg ptr" in ir_text
    assert "acq_rel acquire" in ir_text
    assert "store atomic i32" in ir_text
    assert "release" in ir_text


# What the harness printed under every collector against the retired C
# runtime oracle.
TRACKING_EXPECTED = (
    "ignored:0\n"
    "first:1,1\n"
    "duplicate:1\n"
    "second:2,1\n"
    "untrack-first:1,0,1\n"
    "empty:0\n"
)
# The threaded GC4 tracks the objects it allocates in its own object index;
# the CPython-compatible table ignores track and untrack, so storage GC4 did
# not allocate stays untracked and uncounted.



def test_production_archive_uniquely_owns_tracking(
    tmp_path: Path,
    pcc_runtime_archive: Path,
):
    members_result = subprocess.run(
        ["ar", "-t", str(pcc_runtime_archive)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert members_result.returncode == 0, members_result.stdout + members_result.stderr
    assert "freestanding_gc_tracking.o" in members_result.stdout.splitlines()

    symbols_result = subprocess.run(
        ["nm", "-A", "-g", str(pcc_runtime_archive)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert symbols_result.returncode == 0, symbols_result.stdout + symbols_result.stderr
    owners: dict[str, list[str]] = {
        symbol: [] for symbol in PUBLIC_SYMBOLS | INTERNAL_SYMBOLS
    }
    for line in symbols_result.stdout.splitlines():
        symbol = line.split()[-1].lstrip("_") if line.strip() else ""
        if symbol in owners and " U " not in line:
            owners[symbol].append(line)
    assert all(len(lines) == 1 for lines in owners.values())
    assert all(
        ":freestanding_gc_tracking.o:" in lines[0] for lines in owners.values()
    )
    assert not any(
        ":py_obj_gc.o:" in line for lines in owners.values() for line in lines
    )

    implementation = _link_harness(
        tmp_path, "gc_tracking_pcc_python", pcc_runtime_archive
    )
    env = {**os.environ}
    result = subprocess.run(
        [str(implementation)],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    expected = TRACKING_EXPECTED
    assert result.stdout == expected, f""


def test_production_archive_tracking_lock_survives_real_pthread_contention(
    tmp_path: Path,
    pcc_runtime_archive: Path,
):
    implementation = _link_harness(
        tmp_path,
        "gc_tracking_threads_pcc_python",
        pcc_runtime_archive,
        concurrent=True,
    )
    env = {**os.environ}
    result = subprocess.run(
        [str(implementation)], env=env, capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "tracked:1024,1024\nuntracked:0,0\n"
