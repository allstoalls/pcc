from __future__ import annotations

import ast
import re
import subprocess
import textwrap
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline
from pcc.frontends.python.codegen.runtime_abi import FREESTANDING_GC_RUNTIME_GLOBALS
from tests.owned_c_execution import COMPILER_SUPPORT, run_assembler


REPO_ROOT = Path(__file__).resolve().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
STRICT_SOURCE = RUNTIME_DIR / "py" / "freestanding_gc_zpage_lifecycle.py"
MANAGED_SOURCE = RUNTIME_DIR / "py" / "py_gc_backend.py"
DEALLOC_SOURCE = RUNTIME_DIR / "py" / "py_obj_dealloc.py"
MAKEFILE = RUNTIME_DIR / "Makefile"

OWNED_SYMBOLS = {
    "pcc_gc_backend4_zpage_find",
    "pcc_gc_backend4_zpage_remove_payload_span_base",
}
RAW_FUNCTION_IMPORTS = {
    "free",
    "pcc_gc_object_index_find",
    "pcc_gc_object_node_freeing",
    "pcc_gc_object_node_zpage",
    "pcc_gc_zpage_owner_index_find",
}
RAW_GLOBAL_IMPORTS = set()


def _exported_symbols(source: str) -> set[str]:
    return set(re.findall(r'@c_abi_export\("([^"]+)"\)', source))


def _literal_global_imports() -> set[str]:
    globals_: set[str] = set()
    tree = ast.parse(STRICT_SOURCE.read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
            continue
        if node.func.id not in {"global_addr", "global_load_ptr", "global_store_ptr"}:
            continue
        if not node.args:
            continue
        value = node.args[0]
        if isinstance(value, ast.Constant) and isinstance(value.value, str):
            globals_.add(value.value)
    return globals_


def test_zpage_lifecycle_declares_exact_raw_global_imports() -> None:
    # Keep this source contract independent of reference-compiler availability.
    assert _literal_global_imports() == RAW_GLOBAL_IMPORTS
    assert RAW_GLOBAL_IMPORTS <= FREESTANDING_GC_RUNTIME_GLOBALS


def test_zpage_lifecycle_has_one_strict_source_owner():
    strict = STRICT_SOURCE.read_text()
    managed = MANAGED_SOURCE.read_text()
    assert "__pcc_freestanding__ = True" in strict
    assert _exported_symbols(strict) == OWNED_SYMBOLS
    assert _exported_symbols(managed).isdisjoint(OWNED_SYMBOLS)
    assert "freestanding_gc_zpage_lifecycle" in MAKEFILE.read_text()


@pytest.mark.parametrize("emitter", ["llvm", "self"])
def test_zpage_lifecycle_has_exact_strict_object_closure(
    tmp_path: Path, emitter: str
) -> None:
    llvm_ir = tmp_path / ("zpage_lifecycle_" + emitter + ".ll")
    pipeline.compile_python(
        str(STRICT_SOURCE),
        str(llvm_ir),
        emit_llvm_only=True,
        python_library=True,
    )
    source = llvm_ir
    if emitter == "self":
        from pcc.backend.self_backend_dispatch import emit_self_asm

        source = tmp_path / "zpage_lifecycle.s"
        source.write_text(
            emit_self_asm(llvm_ir.read_text(encoding="utf-8")), encoding="utf-8"
        )
    obj = tmp_path / ("zpage_lifecycle_" + emitter + ".o")
    result = run_assembler(
        ["clang", "-c", str(source), "-o", str(obj)],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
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
    assert undefined - COMPILER_SUPPORT == RAW_FUNCTION_IMPORTS | RAW_GLOBAL_IMPORTS

    symbols_result = subprocess.run(
        ["nm", "-g", str(obj)], capture_output=True, text=True, timeout=30
    )
    assert symbols_result.returncode == 0, symbols_result.stdout + symbols_result.stderr
    defined = {
        line.split()[-1].lstrip("_")
        for line in symbols_result.stdout.splitlines()
        if line.strip() and " U " not in line
    }
    assert defined == OWNED_SYMBOLS


def test_production_archive_has_one_zpage_lifecycle_owner(
    pcc_runtime_archive: Path,
) -> None:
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
        assert ":freestanding_gc_zpage_lifecycle.o:" in owners[0]
        assert ":py_gc_backend.o:" not in owners[0]


def test_residual_owner_lookup_and_payload_span_unlink(tmp_path, pcc_runtime_archive):
    from tests.owned_runtime_c_fixture import link_c_harness_bounded

    source = tmp_path / "span.c"
    source.write_text(r"""
#include <stdint.h>
#include <stdlib.h>

extern void *pcc_gc_backend4_zpage_find(void *);
extern int64_t pcc_gc_backend4_zpage_remove_payload_span_base(void *, void *);
struct Span {
    void *reserved, *base;
    int64_t size, offset;
    void *page;
    struct Span *next;
};

int main(void) {
    if (pcc_gc_backend4_zpage_find(NULL) || pcc_gc_backend4_zpage_find((void *)1)) return 1;
    uint64_t owner[9] = {0}, page[2] = {0, 30};
    struct Span *first = calloc(1, sizeof(*first));
    struct Span *keep = calloc(1, sizeof(*keep));
    struct Span *last = calloc(1, sizeof(*last));
    if (!first || !keep || !last) return 2;
    first->base = owner; first->size = 12; first->page = page; first->next = keep;
    keep->base = keep; keep->size = 11; keep->page = page; keep->next = last;
    last->base = owner; last->size = 7; last->page = page;
    owner[8] = (uintptr_t)first;
    if (pcc_gc_backend4_zpage_remove_payload_span_base(owner, owner) != 2) return 3;
    if (owner[8] != (uintptr_t)keep || keep->next || page[1] != 11) return 4;
    if (pcc_gc_backend4_zpage_remove_payload_span_base(owner, owner) != 0) return 5;
    if (pcc_gc_backend4_zpage_remove_payload_span_base(owner, keep) != 1) return 6;
    return owner[8] || page[1];
}
""")
    binary = tmp_path / "span"
    built = link_c_harness_bounded(source, binary, runtime_archive=pcc_runtime_archive)
    assert built.returncode == 0, built.stdout + built.stderr
    result = subprocess.run([binary], capture_output=True, timeout=30)
    assert result.returncode == 0, (result.stdout, result.stderr)
