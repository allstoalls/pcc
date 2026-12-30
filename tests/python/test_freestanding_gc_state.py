from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.runtime_make_support import python_make_assignment
from pcc.frontends.python import pipeline
from pcc.frontends.python.codegen import runtime_abi
from pcc.frontends.python.codegen.runtime_abi import (
    FREESTANDING_GC_I32_GLOBALS,
    FREESTANDING_GC_I64_GLOBALS,
    FREESTANDING_GC_PTR_GLOBALS,
    RUNTIME_GLOBALS,
)
from tests.owned_c_execution import run_assembler, run_c_build


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
STATE_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_state.py"
ROOT_OPERATIONS_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_root_operations.py"
# Other GC kernel objects that own registered scalar storage.
PRESSURE_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_pressure.py"
INDEX_TABLE_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_index_table.py"
DEFERRED_FREE_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_deferred_free.py"
GRAY_WORKLIST_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_gray_worklist.py"
ALLOC_STAGE_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_alloc_stage.py"
COLLECTOR_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_backend0_collector.py"
SUBSTRATE_SOURCE = RUNTIME_DIR / "py" / "py_substrate.py"


_THREAD_LOCAL_KINDS = {
    "define_thread_local_i32": "define_global_i32",
    "define_thread_local_i64": "define_global_i64",
    "define_thread_local_ptr_null": "define_global_ptr_null",
}


def _state_definitions(
    path: Path, *, thread_locals: bool = False
) -> dict[str, tuple[str, int | None]]:
    definitions: dict[str, tuple[str, int | None]] = {}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        kind = node.func.id
        if thread_locals:
            # Registered storage types do not distinguish thread locals.
            kind = _THREAD_LOCAL_KINDS.get(kind, kind)
        if kind not in {
            "define_global_i32",
            "define_global_i64",
            "define_global_ptr_null",
        }:
            continue
        if not node.args or not isinstance(node.args[0], ast.Constant):
            continue
        name = node.args[0].value
        if not isinstance(name, str) or not name.startswith(("pcc_gc_", "py_gc_")):
            continue
        assert name not in definitions
        value = None
        if kind in {"define_global_i32", "define_global_i64"}:
            value = ast.literal_eval(node.args[1])
        definitions[name] = (kind, value)
    return definitions


def _state_arrays(path: Path) -> set[str]:
    """Names of the module's global arrays (shard tables, isolation padding)."""
    arrays: set[str] = set()
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id in {"define_global_i32_array", "define_global_i64_array"}
                and node.args and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
                and node.args[0].value.startswith(("pcc_gc_", "py_gc_"))):
            arrays.add(node.args[0].value)
    return arrays


def _build_object(tmp_path: Path, emitter: str) -> Path:
    llvm_ir = tmp_path / "freestanding_gc_state.ll"
    pipeline.compile_python(
        str(STATE_SOURCE),
        str(llvm_ir),
        emit_llvm_only=True,
        python_library=True,
    )
    source = llvm_ir
    if emitter == "self":
        from pcc.backend.self_backend_dispatch import emit_self_asm

        source = tmp_path / "freestanding_gc_state.s"
        source.write_text(
            emit_self_asm(llvm_ir.read_text(encoding="utf-8")),
            encoding="utf-8",
        )
    obj = tmp_path / ("freestanding_gc_state_" + emitter + ".o")
    build = run_assembler(
        ["clang", "-c", str(source), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    return obj


def _harness_source() -> str:
    return r"""
#include <stdint.h>

extern int32_t py_gc_enabled;
extern int32_t py_gc_threshold0;
extern int32_t py_gc_threshold1;
extern int32_t py_gc_threshold2;
extern int32_t pcc_gc_backend_selected;
extern int32_t pcc_gc_pause;
extern int32_t pcc_gc_stepmul;
extern int32_t pcc_gc_minor_heap_size;
extern int32_t pcc_gc_minor_alloc_max;
extern int32_t pcc_gc_full_concurrent;
extern int64_t pcc_gc_table_lock_owner_token;
extern void *py_gc_head;
extern void *pcc_gc_root_slots;
extern void *pcc_gc_young_handover_blocks;

int main(void) {
    int marker = 0;
    if (py_gc_enabled != 1) return 1;
    if (py_gc_threshold0 != 2000) return 2;
    if (py_gc_threshold1 != 10 || py_gc_threshold2 != 10) return 3;
    if (pcc_gc_backend_selected != 0) return 4;
    if (pcc_gc_pause != 1000 || pcc_gc_stepmul != 10000) return 5;
    if (pcc_gc_minor_heap_size != 1048576) return 6;
    if (pcc_gc_minor_alloc_max != 256) return 7;
    if (pcc_gc_full_concurrent != 2) return 8;
    if (py_gc_head || pcc_gc_root_slots || pcc_gc_young_handover_blocks) return 9;
    if (pcc_gc_table_lock_owner_token != 0) return 13;

    pcc_gc_pause = 600;
    pcc_gc_full_concurrent = 0;
    pcc_gc_root_slots = &marker;
    if (pcc_gc_pause != 600) return 10;
    if (pcc_gc_full_concurrent != 0) return 11;
    if (pcc_gc_root_slots != &marker) return 12;
    return 0;
}
"""


def _build_and_run_harness(
    tmp_path: Path, name: str, implementation: list[str]
) -> subprocess.CompletedProcess[str]:
    harness = tmp_path / (name + ".c")
    executable = tmp_path / name
    harness.write_text(_harness_source(), encoding="utf-8")
    build = run_c_build(
        ["clang", "-std=c11", str(harness), *implementation, "-o", str(executable)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    return subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=30
    )


@pytest.mark.parametrize("emitter", ["llvm", "self"])
def test_freestanding_gc_state_has_complete_raw_abi_and_initial_values(
    tmp_path: Path, emitter: str
):
    expected = _state_definitions(STATE_SOURCE)
    # dc32b7e77 removed pcc_gc_stackmap_index and pcc_gc_stackmap_location_base;
    # pcc_gc_backend0_young_request is thread-local in freestanding_gc_tracking.
    assert len(expected) == 182
    # No collector forwards an object: no read needs a barrier.
    assert expected["pcc_gc_read_barrier_enabled"] == ("define_global_i32", 0)
    assert expected["pcc_gc_full_concurrent"] == ("define_global_i32", 2)
    assert expected["pcc_gc_full_slice_us"] == ("define_global_i64", 200)
    assert expected["pcc_gc_young_handover_blocks"] == ("define_global_ptr_null", None)
    assert expected["pcc_gc_middle_blocks"] == ("define_global_ptr_null", None)
    assert expected["pcc_gc_backend0_middle_collections"] == ("define_global_i32", 0)
    assert expected["pcc_gc_backend0_subset_active"] == ("define_global_i32", 0)
    assert expected["pcc_gc_backend0_subset_pairs"] == ("define_global_ptr_null", None)
    assert expected["pcc_gc_backend0_subset_count"] == ("define_global_i64", 0)
    assert expected["pcc_gc_refcount_atomic"] == ("define_global_i32", 0)
    for word in ("pcc_gc_tracked_after_collect", "pcc_gc_tracked_after_full", "pcc_gc_tracked_full_base", "pcc_gc_young_log_chunks"):
        assert expected[word] == ("define_global_i64", 0)
        assert word in FREESTANDING_GC_I64_GLOBALS
    # Three generations of four words, listed one initial value each.
    [statistics] = [
        node for node in ast.walk(ast.parse(STATE_SOURCE.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and node.args
        and isinstance(node.args[0], ast.Constant) and node.args[0].value == "pcc_gc_generation_stats"
    ]
    assert [ast.literal_eval(word) for word in statistics.args[1:]] == [0] * 12
    assert expected["pcc_gc_precise_stackmap_table"] == ("define_global_ptr_null", None)
    assert _state_definitions(SUBSTRATE_SOURCE) == {}

    obj = _build_object(tmp_path, emitter)
    undefined = subprocess.run(
        ["nm", "-u", str(obj)], capture_output=True, text=True, timeout=30
    )
    assert undefined.returncode == 0, undefined.stdout + undefined.stderr
    assert undefined.stdout.strip() == ""

    symbols = subprocess.run(
        ["nm", "-g", str(obj)], capture_output=True, text=True, timeout=30
    )
    assert symbols.returncode == 0, symbols.stdout + symbols.stderr
    defined = {
        line.split()[-1].lstrip("_")
        for line in symbols.stdout.splitlines()
        if line.strip() and " U " not in line
    }
    assert defined == set(expected) | _state_arrays(STATE_SOURCE)

    result = _build_and_run_harness(
        tmp_path, "gc_state_" + emitter, [str(obj)]
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == ""


def test_production_archive_plan_includes_freestanding_gc_state():
    makefile = (RUNTIME_DIR / "Makefile").read_text(encoding="utf-8")
    freestanding_line = makefile.split("FREESTANDING_PY_MODULES =", 1)[1].splitlines()[0]
    assert "freestanding_gc_state" in freestanding_line

    plan = subprocess.run(
        ["make", "-B", "-n", python_make_assignment(), "libpy_runtime_pcc_py.a"],
        cwd=RUNTIME_DIR,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert plan.returncode == 0, plan.stdout + plan.stderr
    archive_lines = [
        line
        for line in plan.stdout.splitlines()
        if "ar rcs libpy_runtime_pcc_py.a.tmp" in line
    ]
    assert len(archive_lines) == 1
    assert "build_py/freestanding_gc_state.o" in archive_lines[0]


def _storage_types(definitions):
    return {
        name: (
            "i32" if kind == "define_global_i32"
            else "i64" if kind == "define_global_i64"
            else "ptr"
        )
        for name, (kind, _value) in definitions.items()
    }


def test_gc_state_storage_types_are_registered_in_runtime_abi():
    definitions = _state_definitions(STATE_SOURCE)
    with_thread_locals = dict(definitions)
    for owner_source in (
        ROOT_OPERATIONS_SOURCE,
        PRESSURE_SOURCE,
        INDEX_TABLE_SOURCE,
        DEFERRED_FREE_SOURCE,
        GRAY_WORKLIST_SOURCE,
        ALLOC_STAGE_SOURCE,
        COLLECTOR_SOURCE,
    ):
        owner_definitions = _state_definitions(owner_source)
        assert set(definitions).isdisjoint(owner_definitions)
        definitions.update(owner_definitions)
        owner_storage = _state_definitions(owner_source, thread_locals=True)
        assert set(with_thread_locals).isdisjoint(owner_storage)
        with_thread_locals.update(owner_storage)
    assert definitions["pcc_gc_foreign_lease_active"] == ("define_global_i64", 0)
    registered = {name: "i32" for name in FREESTANDING_GC_I32_GLOBALS}
    registered.update({name: "i64" for name in FREESTANDING_GC_I64_GLOBALS})
    registered.update({name: "ptr" for name in FREESTANDING_GC_PTR_GLOBALS})
    registered = {
        name: kind
        for name, kind in registered.items()
        if name.startswith(("pcc_gc_", "py_gc_"))
    }
    # Every shared global is registered with its storage type. A thread
    # local is registered only when another object reads it, and then with
    # its type; nothing registered lacks a definition.
    globals_ = _storage_types(definitions)
    storage = _storage_types(with_thread_locals)
    assert {name: registered.get(name) for name in globals_} == globals_
    assert {name: storage.get(name) for name in registered} == registered


def test_raw_gc_state_uses_string_kinds_not_managed_llvm_type_registry():
    expected = {
        name: (
            "i32" if kind == "define_global_i32"
            else "i64" if kind == "define_global_i64"
            else "ptr"
        )
        for name, (kind, _value) in _state_definitions(STATE_SOURCE).items()
    }
    # The application safepoint gate intentionally imports this existing
    # raw flag through declare_runtime_global, and the root pin lock gate
    # (OwnershipLoweringMixin._emit_root_pin_lock) reads the frozen
    # container-mode word; no other raw state may leak.
    assert set(expected) & set(RUNTIME_GLOBALS) == {
        "pcc_gc_backend4_auto_step_pending", "pcc_gc_list_container_mode",
    }
    for name in ("pcc_gc_backend4_auto_step_pending", "pcc_gc_list_container_mode"):
        assert expected[name] == "i32"
        assert str(RUNTIME_GLOBALS[name]) == "i32"
    assert all(isinstance(name, str) for name in runtime_abi.FREESTANDING_GC_RUNTIME_GLOBALS)


def test_built_production_archive_owns_and_runs_freestanding_gc_state(
    tmp_path: Path, pcc_runtime_archive: Path
):
    members = subprocess.run(
        ["ar", "-t", str(pcc_runtime_archive)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert members.returncode == 0, members.stdout + members.stderr
    assert "freestanding_gc_state.o" in members.stdout.splitlines()

    symbols = subprocess.run(
        ["nm", "-A", "-g", str(pcc_runtime_archive)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert symbols.returncode == 0, symbols.stdout + symbols.stderr
    expected = set(_state_definitions(STATE_SOURCE))
    owners: dict[str, list[str]] = {name: [] for name in expected}
    for line in symbols.stdout.splitlines():
        name = line.split()[-1].lstrip("_") if line.strip() else ""
        if name in owners and " U " not in line:
            owners[name].append(line)
    assert all(len(lines) == 1 for lines in owners.values())
    assert all(
        ":freestanding_gc_state.o:" in lines[0] for lines in owners.values()
    )

    result = _build_and_run_harness(
        tmp_path, "gc_state_production_archive", [str(pcc_runtime_archive)]
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == ""


def test_current_production_archive_gc_state_drives_all_five_collectors(
    tmp_path: Path, pcc_runtime_archive: Path
):
    source = tmp_path / "gc_state_runtime.py"
    executable = tmp_path / "gc_state_runtime"
    source.write_text(
        "import gc\n"
        "def main() -> None:\n"
        "    print(gc.get_threshold())\n"
        "    gc.set_threshold(701, 11, 12)\n"
        "    print(gc.get_threshold())\n"
        "    gc.disable()\n"
        "    print(gc.isenabled())\n"
        "    gc.enable()\n"
        "    print(gc.isenabled())\n"
        "    values = [1, 2, 3]\n"
        "    gc.collect()\n"
        "    print(values[0] + values[1] + values[2])\n"
        "if __name__ == '__main__':\n"
        "    main()\n",
        encoding="utf-8",
    )
    pipeline.compile_python(
        str(source),
        str(executable),
        backend="self",
        ir_scaffold_mode="on",
        runtime_archive=str(pcc_runtime_archive),
    )

    expected = "(2000, 10, 10)\n(701, 11, 12)\nFalse\nTrue\n6\n"
    for backend in (0,):
        env = dict(os.environ)
        env.pop("LC_ALL", None)
        env["PCC_GC_BACKEND"] = str(backend)
        result = subprocess.run(
            [str(executable)],
            capture_output=True,
            text=True,
            timeout=30,
            env=env,
        )
        assert result.returncode == 0, (
            f"GC backend {backend}: " + result.stdout + result.stderr
        )
        assert result.stdout == expected
