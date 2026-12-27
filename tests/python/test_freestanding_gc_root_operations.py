from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline
from pcc.frontends.python.codegen.runtime_abi import (
    FREESTANDING_GC_RUNTIME_GLOBALS,
    RUNTIME_SIGNATURES,
)
from tests.owned_c_execution import run_assembler, run_c_build


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
ROOT_OPS_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_root_operations.py"
MANAGED_SOURCE = RUNTIME_DIR / "py" / "py_gc_backend.py"
PIN_CALLER_SOURCE = RUNTIME_DIR / "py" / "py_obj.py"
TRANSFER_CALLER_SOURCE = RUNTIME_DIR / "py" / "py_os_path.py"
MAKEFILE = RUNTIME_DIR / "Makefile"

PIN_SYMBOLS = {"pcc_gc_pin", "pcc_gc_unpin"}
TRANSFER_SYMBOLS = {"pcc_gc_take_pinned_slot"}
LEASE_SYMBOLS = {"pcc_gc_borrowed_lease_acquire", "pcc_gc_foreign_lease_acquire", "pcc_gc_foreign_lease_release", "pcc_gc_object_is_address_pinned"}
# Object-list walks of the collector read the listed object's own node.
HANDLED_SYMBOLS = {
    "py_handled_context_push", "py_handled_context_pop", "py_handled_context_swap",
    "py_handled_exception_slot", "py_handled_context_head",
    "py_handled_context_enter", "py_handled_context_leave",
}
OWNED_DATA_SYMBOLS = {
    "pcc_gc_foreign_lease_active",
    "pcc_gc_mode_lease_shards",
    "pcc_gc_static_literal_keys", "pcc_gc_static_literal_low",
    "pcc_gc_static_literal_high",
    # Stack-region sharded pin balance and allocation count.
    "pcc_gc_metric_shards",
    "pcc_gc_foreign_lease_active_isolation_before",
    "pcc_gc_foreign_lease_active_isolation_after",
    "pcc_tls_handled_exception_context",
}
OWNED_SYMBOLS = {
    "pcc_gc_borrowed_lease_acquire",
    "pcc_gc_foreign_lease_acquire",
    "pcc_gc_foreign_lease_count_quiescent",
    "pcc_gc_foreign_lease_release",
    "pcc_gc_gray_count_decrement_acq_rel",
    "pcc_gc_gray_count_increment_acq_rel",
    "pcc_gc_init_admitted_ptr_locked",
    "pcc_gc_mark_root_gray_if_known",
    "pcc_gc_metric_pin_balance",
    "pcc_gc_metric_shard",
    "pcc_gc_metric_shard_sum",
    "pcc_gc_metric_store_count",
    "pcc_gc_mode_lease_release_shard",
    "pcc_gc_mode_lease_reserve_shard",
    "pcc_gc_mode_lease_shard_index",
    "pcc_gc_notice_callback_pin",
    "pcc_gc_object_is_address_pinned",
    "pcc_gc_object_is_known_no_lock",
    "pcc_gc_object_is_known_stable",
    "pcc_gc_pin",
    "pcc_gc_reassert_pin",
    "pcc_gc_release_nonterminal_alone",
    "pcc_gc_release_nonterminal_tail",
    "pcc_gc_resolve_borrowed_root_slot_unlocked",
    "pcc_gc_resolve_root_slot_mode",
    "pcc_gc_resolve_root_slot_unlocked",
    "pcc_gc_shade_gray_atomic",
    "pcc_gc_slot_lease_acquire",
    "pcc_gc_static_literal_contains",
    "pcc_gc_static_literal_probe",
    "pcc_gc_static_literal_record",
    "pcc_gc_take_pinned_slot",
    "pcc_gc_take_slot",
    "pcc_gc_try_init_ptr_locked",
    "pcc_gc_unpin",
    "py_handled_context_enter",
    "py_handled_context_leave",
    "py_handled_context_pop",
    "py_handled_context_head",
    "py_handled_context_push",
    "py_handled_context_swap",
    "py_handled_exception_slot",
}
RAW_FUNCTION_IMPORTS = {
    "pcc_gc_config_ensure",
    "pcc_gc_forwarding_index_find",
    "pcc_gc_granule_is_object_start",
    "pcc_gc_granule_span",
    "pcc_gc_managed_pointer_index_contains",
    "pcc_gc_managed_pointer_index_seen",
    "pcc_gc_object_index_find",
    "pcc_gc_object_index_find_stable",
    "pcc_gc_object_is_black",
    "pcc_gc_page_mark_set",
    "pcc_gc_page_mark_test",
    "pcc_platform_abort",
    "pcc_py_gc_minor_graph_lock",
    "pcc_py_gc_minor_graph_unlock",
    "py_decref",
    "py_incref",
}
RAW_GLOBAL_IMPORTS = {
    "pcc_diagnostics_runtime_log_fast_state",
    "pcc_gc_backend_frozen",
    "pcc_gc_callback_candidate_pin_dirty",
    "pcc_gc_config_initialized",
    "pcc_gc_forwarding_population",
    "pcc_gc_gray_count",
    "pcc_gc_mark_active",
    "pcc_gc_pins_inert",
    "pcc_gc_refcount_atomic",
    "pcc_gc_refcount_provenance_probe",
    "pcc_sole_thread",
    # The immortal empty tuple, like the singletons below, is never traced.
    "pcc_empty_tuple_storage",
    "py_ellipsis_storage",
    "py_false_storage",
    "py_none_storage",
    "py_notimplemented_storage",
    "py_true_storage",
}


def _exported_symbols(source: str) -> set[str]:
    return set(re.findall(r'@c_abi_export\("([^"]+)"\)', source))


def _compile_object(tmp_path: Path, emitter: str) -> Path:
    llvm_ir = tmp_path / ("freestanding_gc_root_operations_" + emitter + ".ll")
    pipeline.compile_python(
        str(ROOT_OPS_SOURCE),
        str(llvm_ir),
        emit_llvm_only=True,
        python_library=True,
    )
    ir_text = llvm_ir.read_text(encoding="utf-8")
    source = llvm_ir
    if emitter == "self":
        from pcc.backend.self_backend_dispatch import emit_self_asm

        source = tmp_path / "freestanding_gc_root_operations.s"
        source.write_text(emit_self_asm(ir_text), encoding="utf-8")
    obj = tmp_path / ("freestanding_gc_root_operations_" + emitter + ".o")
    result = run_assembler(
        ["clang", "-c", str(source), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return obj


def test_root_operations_have_one_strict_source_owner():
    strict = ROOT_OPS_SOURCE.read_text()
    assert "__pcc_freestanding__ = True" in strict
    assert _exported_symbols(strict) == OWNED_SYMBOLS
    assert _exported_symbols(MANAGED_SOURCE.read_text()).isdisjoint(OWNED_SYMBOLS)
    assert "freestanding_gc_root_operations" in MAKEFILE.read_text()
    assert OWNED_SYMBOLS >= PIN_SYMBOLS | TRANSFER_SYMBOLS | HANDLED_SYMBOLS | LEASE_SYMBOLS
    assert '"pcc_gc_init_admitted_ptr_locked"' in (RUNTIME_DIR / "py/py_list.py").read_text()


def test_strict_gc3_known_object_gate_rejects_deallocating_header_state():
    strict = ROOT_OPS_SOURCE.read_text(encoding="utf-8")
    body = strict.split("def pcc_gc_object_is_known_no_lock(", 1)[1].split(
        '@c_abi_export("pcc_gc_mark_root_gray_if_known")', 1
    )[0]
    assert "524288" in body
    assert (
        body.index("pcc_gc_object_index_find(obj)")
        < body.index("load_i64(node, 32)")
        < body.index("flags: i64 = load_i32(obj, 12)")
        < body.index("524288")
    )


@pytest.mark.parametrize("emitter", ["llvm", "self"])
# The C harness and the object checks are written for ELF and Mach-O hosts.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_root_operations_object_has_exact_raw_closure(tmp_path: Path, emitter: str):
    obj = _compile_object(tmp_path, emitter)
    # These control words belong to the diagnostic runtime and to the thread
    # kernel, not the GC global inventory. The exact object import check below
    # still rejects every unlisted dependency.
    control_globals = {
        "pcc_diagnostics_runtime_log_fast_state",
        "pcc_sole_thread",
    }
    assert RAW_GLOBAL_IMPORTS - control_globals <= FREESTANDING_GC_RUNTIME_GLOBALS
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
    assert undefined == RAW_FUNCTION_IMPORTS | RAW_GLOBAL_IMPORTS | ({"tlv_bootstrap"} if sys.platform == "darwin" else set())

    symbols_result = subprocess.run(
        ["nm", "-g", str(obj)], capture_output=True, text=True, timeout=30
    )
    assert symbols_result.returncode == 0, symbols_result.stdout + symbols_result.stderr
    defined = {
        line.split()[-1].lstrip("_")
        for line in symbols_result.stdout.splitlines()
        if line.strip() and " U " not in line
    }
    assert defined == OWNED_SYMBOLS | OWNED_DATA_SYMBOLS


def _root_operations_harness_source() -> str:
    return r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern PyObject *pcc_gc_resolve_root_slot_unlocked(PyObject **, int64_t);
extern PyObject *pcc_gc_resolve_borrowed_root_slot_unlocked(PyObject **, int64_t);
int main(void) {
    PyObject *obj = py_list_new(0);
    if (!obj) return 1;
    PyObject *slots[2] = {NULL, obj};
    if (pcc_gc_resolve_root_slot_unlocked(slots, 8) != obj) return 2;
    if (pcc_gc_resolve_borrowed_root_slot_unlocked(slots, 8) != obj) return 3;
    if (slots[0] || slots[1] != obj) return 4;
    py_decref(obj);
    puts("root:stable");
    return 0;
}
'''


def _counter_thread_harness_source() -> str:
    return r'''
#include "py_runtime.h"
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>

enum { THREADS = 4, ROUNDS = 4096 };
extern int32_t pcc_gc_gray_count;
extern void pcc_gc_gray_count_increment_acq_rel(void);
extern void pcc_gc_gray_count_decrement_acq_rel(void);

static void *mutate(void *raw) {
    (void)raw;
    for (int i = 0; i < ROUNDS; i++) {
        pcc_gc_gray_count_increment_acq_rel();
        pcc_gc_gray_count_decrement_acq_rel();
    }
    return NULL;
}

int main(void) {
    __atomic_store_n(&pcc_gc_gray_count, 0, __ATOMIC_RELEASE);
    pthread_t workers[THREADS];
    for (int i = 0; i < THREADS; i++) {
        if (pthread_create(&workers[i], NULL, mutate, NULL) != 0) return 2;
    }
    for (int i = 0; i < THREADS; i++) pthread_join(workers[i], NULL);
    printf("final:%lld\n", (long long)__atomic_load_n(&pcc_gc_gray_count, __ATOMIC_ACQUIRE));
    return 0;
}
'''


def _gc3_deallocating_known_harness_source() -> str:
    return r'''
#define _GNU_SOURCE
#include "py_runtime.h"
#include "py_internal.h"
#include <stdint.h>
#include <sys/mman.h>

extern int64_t pcc_gc_object_is_known_no_lock(PyObject *obj);

typedef struct {
    PyObjectHeader h;
    int64_t length;
    int64_t capacity;
    PyObject **items;
} ProbeListObject;

int main(void) {
    void *guard = mmap(
        0, 4096, PROT_NONE, MAP_PRIVATE | MAP_ANON, -1, 0
    );
    if (guard == MAP_FAILED) return 3;
    if (pcc_gc_object_is_known_no_lock((PyObject *)guard) != 0) return 4;
    if (munmap(guard, 4096) != 0) return 5;
    ProbeListObject *obj = (ProbeListObject *)pcc_gc_alloc(
        64, PY_TYPE_LIST, 0
    );
    if (obj == 0) return 6;
    obj->length = 0;
    obj->capacity = 0;
    obj->items = 0;
    if (pcc_gc_object_is_known_no_lock((PyObject *)obj) != 0) return 7;
    py_header_flags_or(&obj->h, PY_FLAG_GC_DEALLOCATING);
    if (pcc_gc_object_is_known_no_lock((PyObject *)obj) != 0) return 8;
    py_header_flags_and(&obj->h, ~PY_FLAG_GC_DEALLOCATING);
    pcc_gc_release((PyObject *)obj);
    return 0;
}
'''


def _link_harness(tmp_path: Path, name: str, source_text: str, archive: Path) -> Path:
    source = tmp_path / (name + ".c")
    executable = tmp_path / name
    source.write_text(source_text, encoding="utf-8")
    result = run_c_build(
        [
            "clang",
            "-std=c11",
            f"-I{RUNTIME_DIR / 'include'}",
            f"-I{RUNTIME_DIR / 'src'}",
            str(source),
            str(archive),
            "-pthread",
            "-o",
            str(executable),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return executable


def _pin_protocol_harness_source() -> str:
    from pcc.runtime.py.py_abi_constants import PY_FLAG_GC_PINNED

    return f"#define PROBE_FLAG_GC_PINNED {PY_FLAG_GC_PINNED}\n" + r"""
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>

extern int64_t pcc_gc_metric_pin_balance(void);

static int pinned(PyObject *obj) {
    return (((PyObjectHeader *)obj)->flags & PROBE_FLAG_GC_PINNED) != 0;
}

int main(int argc, char **argv) {
    if (argc != 1) return 2;
    py_gc_disable();
    PyObject *obj = py_list_new(0);
    if (obj == NULL) return 3;
    int64_t balance = pcc_gc_metric_pin_balance();
    pcc_gc_pin(obj);
    int after_pin = pinned(obj);
    int64_t pin_delta = pcc_gc_metric_pin_balance() - balance;
    pcc_gc_unpin(obj);
    printf("%d %lld %d %lld\n", after_pin, (long long)pin_delta, pinned(obj),
           (long long)(pcc_gc_metric_pin_balance() - balance));
    return 0;
}
"""


def test_pins_are_inert_on_the_counted_collector(
    tmp_path: Path, pcc_runtime_archive: Path
):
    """An ordinary retained object keeps its pin bit and balance across the inert ABI."""
    executable = _link_harness(
        tmp_path, "pin_protocol", _pin_protocol_harness_source(), pcc_runtime_archive
    )
    result = subprocess.run([executable], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout) == (0, "0 0 0 0\n"), result.stderr


def test_archive_owns_root_operations_and_executes_semantics(
    tmp_path: Path, pcc_runtime_archive: Path
):
    symbols_result = subprocess.run(
        ["nm", "-A", "-g", str(pcc_runtime_archive)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert symbols_result.returncode == 0, symbols_result.stdout + symbols_result.stderr
    owners: dict[str, list[str]] = {symbol: [] for symbol in OWNED_SYMBOLS}
    for line in symbols_result.stdout.splitlines():
        symbol = line.split()[-1].lstrip("_") if line.strip() else ""
        if symbol in owners and " U " not in line:
            owners[symbol].append(line)
    assert all(len(lines) == 1 for lines in owners.values())
    assert all(
        ":freestanding_gc_root_operations.o:" in lines[0]
        for lines in owners.values()
    )

    executable = _link_harness(
        tmp_path,
        "root_operations_pcc_python",
        _root_operations_harness_source(),
        pcc_runtime_archive,
    )
    result = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "root:stable\n"


def test_gray_counter_survives_threaded_increment_decrement(
    tmp_path: Path, pcc_runtime_archive: Path
):
    executable = _link_harness(
        tmp_path,
        "root_operations_counter_threads",
        _counter_thread_harness_source(),
        pcc_runtime_archive,
    )
    result = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "final:0\n"


# The C harness and the object checks are written for ELF and Mach-O hosts.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_strict_gc3_known_object_gate_executes_deallocating_rejection(
    tmp_path: Path,
    pcc_runtime_archive: Path,
):
    executable = _link_harness(
        tmp_path,
        "root_operations_gc3_deallocating",
        _gc3_deallocating_known_harness_source(),
        pcc_runtime_archive,
    )
    result = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=30
    )
    assert result.returncode == 0, result.stdout + result.stderr
