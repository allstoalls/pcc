"""The collector's frame-slot and object-node indexes."""

from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

from tests.owned_c_execution import run_c_build
from tests.runtime_build_cache import cached_pcc_python_runtime

REPO_ROOT = Path(__file__).absolute().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"


def _cc() -> str:
    return os.environ.get("CC", "cc")


def test_gc_frame_index_accepts_raw_slot_pointer_keys(tmp_path):
    work_runtime = cached_pcc_python_runtime()
    src = tmp_path / "frame_index_raw_pointer_probe.c"
    exe = tmp_path / "frame_index_raw_pointer_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_internal.h"
            #include <stdint.h>

            int main(void) {
                char storage[32];
                void *odd_slot_key = (void *)(storage + 1);
                uintptr_t node = 0x1234;
                if (pcc_gc_frame_index_insert(odd_slot_key, &node) != 1) {
                    return 3;
                }
                if (pcc_gc_frame_index_find(odd_slot_key) != &node) {
                    return 4;
                }
                uintptr_t replacement = 0x5678;
                if (pcc_gc_frame_index_replace(odd_slot_key, &replacement) != &node) {
                    return 5;
                }
                if (pcc_gc_frame_index_find(odd_slot_key) != &replacement) {
                    return 6;
                }
                if (pcc_gc_frame_index_remove(odd_slot_key) != &replacement) {
                    return 7;
                }
                if (pcc_gc_frame_index_find(odd_slot_key) != 0) {
                    return 8;
                }
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    build = run_c_build(
        [
            _cc(),
            "-std=c11",
            f"-I{work_runtime / 'include'}",
            f"-I{work_runtime / 'src'}",
            str(src),
            str(work_runtime / "libpy_runtime_pcc_py.a"),
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr


def test_default_gc_implementations_share_object_node_index_source_of_truth():
    py_collector = (
        RUNTIME_DIR / "py" / "freestanding_gc_backend0_collector.py"
    ).read_text(encoding="utf-8")
    py_tracking = (
        RUNTIME_DIR / "py" / "freestanding_gc_tracking.py"
    ).read_text(encoding="utf-8")
    py_index = (
        RUNTIME_DIR / "py" / "freestanding_gc_index_table.py"
    ).read_text(encoding="utf-8")

    for symbol in ("py_gc_index_find", "py_gc_index_insert", "py_gc_index_remove"):
        assert f'@c_abi_export("{symbol}")' in py_index

    assert 'extern("py_gc_index_remove"' in py_collector
    assert 'extern("py_gc_index_insert"' in py_tracking
    assert 'extern("py_gc_index_remove"' in py_tracking
