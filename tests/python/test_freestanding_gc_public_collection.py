from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline
from pcc.frontends.python.codegen.runtime_abi import FREESTANDING_GC_RUNTIME_GLOBALS
from tests.owned_c_execution import COMPILER_SUPPORT, run_assembler


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
STRICT_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_public_collection.py"
MANAGED_SOURCE = RUNTIME_DIR / "py" / "py_gc_backend.py"
MAKEFILE = RUNTIME_DIR / "Makefile"

OWNED_SYMBOLS = {
    "pcc_gc_config_ensure",
    "pcc_gc_config_parse_env_i32",
}
OWNED_TLS_GLOBALS = {"pcc_gc_cms_worker_current"}
RAW_FUNCTION_IMPORTS = {
    "pcc_platform_getenv",
    "pcc_py_gc_minor_graph_lock",
    "pcc_py_gc_minor_graph_unlock",
    "pcc_threads_enabled",
    "pcc_publish_counts_alone",
}
RAW_GLOBAL_IMPORTS = {
    "pcc_allocator_double_free_audit",
    "pcc_gc_backend_selected",
    "pcc_gc_config_initialized",
    "pcc_gc_debt_threshold_override",
    "pcc_gc_frame_registry_inactive",
    "pcc_gc_leases_inert",
    "pcc_gc_minor_alloc_max",
    "pcc_gc_minor_heap_size",
    "pcc_gc_pause",
    "pcc_gc_pins_inert",
    "pcc_gc_refcount_atomic",
    "pcc_gc_refcount_fast",
    "pcc_gc_refcount_provenance_probe",
    "pcc_gc_stepmul",
}


def _exported_symbols(source: str) -> set[str]:
    return set(re.findall(r'@c_abi_export\("([^"]+)"\)', source))


def _literal_global_imports() -> set[str]:
    globals_: set[str] = set()
    tree = ast.parse(STRICT_SOURCE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        # Pointer globals read or written by name are imports as well.
        if node.func.id not in {
            "global_addr", "global_load_ptr", "global_store_ptr"
        } or not node.args:
            continue
        value = node.args[0]
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            globals_.add(value.value)
    return globals_ - OWNED_TLS_GLOBALS


def _compile_object(tmp_path: Path, emitter: str) -> Path:
    llvm_ir = tmp_path / ("freestanding_gc_public_collection_" + emitter + ".ll")
    pipeline.compile_python(
        str(STRICT_SOURCE),
        str(llvm_ir),
        emit_llvm_only=True,
        python_library=True,
    )
    source = llvm_ir
    if emitter == "self":
        from pcc.backend.self_backend_dispatch import emit_self_asm

        source = tmp_path / "freestanding_gc_public_collection.s"
        source.write_text(
            emit_self_asm(llvm_ir.read_text(encoding="utf-8")),
            encoding="utf-8",
        )
    obj = tmp_path / ("freestanding_gc_public_collection_" + emitter + ".o")
    result = run_assembler(
        ["clang", "-c", str(source), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return obj


def _compile_llvm_object(tmp_path: Path, source_path: Path, stem: str) -> Path:
    llvm_ir = tmp_path / (stem + ".ll")
    pipeline.compile_python(
        str(source_path),
        str(llvm_ir),
        emit_llvm_only=True,
        python_library=True,
    )
    obj = tmp_path / (stem + ".o")
    result = run_assembler(
        ["clang", "-c", str(llvm_ir), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    return obj


def test_public_collection_has_one_strict_source_owner():
    strict = STRICT_SOURCE.read_text(encoding="utf-8")
    managed = MANAGED_SOURCE.read_text(encoding="utf-8")
    makefile = MAKEFILE.read_text(encoding="utf-8")

    assert "__pcc_freestanding__ = True" in strict
    assert _exported_symbols(strict) == OWNED_SYMBOLS
    assert _exported_symbols(managed).isdisjoint(OWNED_SYMBOLS)
    assert "freestanding_gc_public_collection" in makefile
    assert '_init_config = extern("pcc_gc_config_ensure"' in managed
    for name in ("_parse_env_i32", "_init_config"):
        assert f"def {name}(" not in managed


def test_public_collection_publishes_policy_after_configuring_refcounts():
    strict = STRICT_SOURCE.read_text()
    config = strict[strict.index('def pcc_gc_config_ensure('):]
    lock = config.index("pcc_py_gc_minor_graph_lock()")
    backend = config.index('store_i32(global_addr("pcc_gc_backend_selected"), 0, backend)')
    counts = config.index('store_i32(global_addr("pcc_gc_refcount_atomic"), 0, refcount_atomic)')
    publish = config.index('atomic_store_i32(global_addr("pcc_gc_config_initialized"), 0, 1, "release")')
    assert lock < backend < counts < publish < config.rindex("pcc_py_gc_minor_graph_unlock()")
    assert "backend: i64 = 0" in config
    assert "PCC_GC_BACKEND" not in config


@pytest.mark.parametrize("emitter", ["llvm", "self"])
def test_public_collection_object_has_exact_raw_closure(
    tmp_path: Path, emitter: str
):
    obj = _compile_object(tmp_path, emitter)
    assert _literal_global_imports() == RAW_GLOBAL_IMPORTS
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
    expected_undefined = RAW_FUNCTION_IMPORTS | RAW_GLOBAL_IMPORTS
    # The collector thread's TLS marker (bcdd222c2) is a thread local.
    if sys.platform == "darwin":
        expected_undefined = expected_undefined | {"tlv_bootstrap"}
    assert undefined - COMPILER_SUPPORT == expected_undefined

    symbols_result = subprocess.run(
        ["nm", "-g", str(obj)], capture_output=True, text=True, timeout=30
    )
    assert symbols_result.returncode == 0, symbols_result.stdout + symbols_result.stderr
    defined = {
        line.split()[-1].lstrip("_")
        for line in symbols_result.stdout.splitlines()
        if line.strip() and " U " not in line
    }
    assert defined == OWNED_SYMBOLS | OWNED_TLS_GLOBALS


def test_production_archive_has_one_public_collection_owner(
    pcc_runtime_archive: Path,
):
    symbols_result = subprocess.run(
        ["nm", "-A", "-g", str(pcc_runtime_archive)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert symbols_result.returncode == 0, symbols_result.stdout + symbols_result.stderr
    for symbol in OWNED_SYMBOLS:
        owners = [
            line
            for line in symbols_result.stdout.splitlines()
            if line.strip()
            and line.split()[-1].lstrip("_") == symbol
            and " U " not in line
        ]
        assert len(owners) == 1, (symbol, owners)
        assert ":freestanding_gc_public_collection.o:" in owners[0]
        assert ":py_gc_backend.o:" not in owners[0]
