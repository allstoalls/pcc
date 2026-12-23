from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

import pytest
from tests.owned_c_execution import run_c_build


REPO_ROOT = Path(__file__).absolute().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"


# The pcc-Python runtime's tripwires are always armed: no special build.
@pytest.fixture(scope="module")
def armed_runtime(pcc_runtime_archive: Path) -> Path:
    return pcc_runtime_archive


@pytest.fixture(scope="module")
def armed_runtime_threaded(threaded_pcc_runtime_archive: Path) -> Path:
    return threaded_pcc_runtime_archive


def _compile_probe(tmp_path: Path, archive: Path, name: str, source: str) -> Path:
    src = tmp_path / f"{name}.c"
    exe = tmp_path / name
    src.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
    build = run_c_build(
        [
            os.environ.get("CC", "cc"),
            "-std=c11",
            f"-I{RUNTIME_DIR / 'include'}",
            f"-I{RUNTIME_DIR / 'src'}",
            str(src),
            str(archive),
            "-lm",
            "-pthread",
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    return exe


def test_tripwire_source_covers_named_runtime_boundaries():
    internal = (RUNTIME_DIR / "src" / "py_internal.h").read_text(encoding="utf-8")

    assert "#ifdef PCC_RUNTIME_TRIPWIRES" in internal
    assert "#define PCC_RT_TRIPWIRE(cond, msg) ((void)0)" in internal


def test_armed_tripwires_accept_registered_roots_and_native_handle(
    tmp_path: Path,
    armed_runtime: Path,
):
    exe = _compile_probe(
        tmp_path,
        armed_runtime,
        "tripwire_valid_probe",
        r'''
        #include "py_runtime.h"
        #include "py_internal.h"

        static int release_hits = 0;

        extern void pcc_gc_publish_initialized(PyObject *obj);

        static void release_foreign(void *ptr) {
            if (ptr == (void *)(uintptr_t)0x2000) release_hits++;
        }

        int main(void) {

            py_cpy_handle_set_release_fn(release_foreign);
            PyObject *handle = py_cpy_handle_new((void *)(uintptr_t)0x2000);
            if (handle == 0) return 3;
            py_decref(handle);
            if (release_hits != 1) return 4;

            PyObject *root = py_list_new(0);
            if (!root) return 5;
            pcc_gc_scheduler_root_register(&root);
            if (pcc_gc_scheduler_root_count() != 1) return 6;

            int32_t frame_map[2] = {1, 0};
            pcc_gc_register_continuation_root(frame_map, &root);
            if (pcc_gc_continuation_root_slot_count() != 1) return 7;

            PyObject *original = root;
            py_gc_collect();
            if (original != root || py_list_len(root) != 0) return 8;
            pcc_gc_unregister_continuation_root(&root);
            pcc_gc_scheduler_root_unregister(&root);
            py_decref(root);
            return 0;
        }
        ''',
    )
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr


def test_armed_tripwire_fault_injection_aborts_with_runtime_log(
    tmp_path: Path,
    armed_runtime: Path,
):
    exe = _compile_probe(
        tmp_path,
        armed_runtime,
        "tripwire_fault_probe",
        r'''
        #include "py_runtime.h"
        #include <stdint.h>

        int main(void) {
            PyObject *handle = py_cpy_handle_new((void *)(uintptr_t)0x1000);
            if (handle == 0) return 2;
            /* Deliberately omit py_cpy_handle_set_release_fn(). */
            py_decref(handle);
            return 3;
        }
        ''',
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "PCC_LOG": "runtime"},
    )
    assert result.returncode != 0
    assert "TRIPWIRE" in result.stderr
    assert "owned foreign reference has no release hook" in result.stderr


def test_armed_deferred_graph_tripwire_aborts_after_outer_unlock(
    tmp_path: Path,
    armed_runtime: Path,
):
    exe = _compile_probe(
        tmp_path,
        armed_runtime,
        "deferred_graph_tripwire_fault_probe",
        r'''
        #include "py_runtime.h"
        #include "py_internal.h"

        #include <stdio.h>
        extern int pcc_gc_tripwire_defer_or_fail(const char *, const char *, int);
        int main(void) {
            pcc_py_gc_minor_graph_lock();
            pcc_py_gc_minor_graph_lock();
            if (pcc_gc_tripwire_defer_or_fail("deferred graph invariant", __FILE__, __LINE__) != 1) return 2;
            pcc_py_gc_minor_graph_unlock();
            puts("inner unlock returned");
            fflush(stdout);
            pcc_py_gc_minor_graph_unlock();
            return 4;
        }
        ''',
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "PCC_LOG": "runtime"},
    )
    assert result.returncode != 0
    assert "TRIPWIRE" in result.stderr
    assert "inner unlock returned" in result.stdout
    assert "deferred graph invariant" in result.stderr


def test_armed_cpy_violation_defers_until_unlock_under_graph_lock(
    tmp_path: Path,
    armed_runtime_threaded: Path,
):
    """A graph-lock owner that violates the native-handle move contract must
    not enter the fatal log sink while locked: the violation reports only at
    the outer unlock, so reaching the unlock proves the deferral happened."""
    exe = _compile_probe(
        tmp_path,
        armed_runtime_threaded,
        "cpy_mixed_deferred_probe",
        r'''
        #include "py_runtime.h"
        #include "py_internal.h"
        #include <stdio.h>

        int main(void) {
            pcc_py_gc_minor_graph_lock();
            pcc_cpy_handle_move_owned_ref(NULL, NULL);
            /* Reaching this marker means no fatal log sink ran while the
             * thread owned the graph lock. */
            fprintf(stderr, "LOCK-HOLDER-CONTINUED\n");
            pcc_py_gc_minor_graph_unlock();
            return 7;  /* must never be reached: finish aborts */
        }
        ''',
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "PCC_LOG": "runtime"},
    )
    assert result.returncode != 0, result.stdout + result.stderr
    stderr = result.stderr
    assert "LOCK-HOLDER-CONTINUED" in stderr, stderr
    assert "invalid native-handle move" in stderr, stderr
    assert stderr.index("LOCK-HOLDER-CONTINUED") < stderr.index("TRIPWIRE")


def test_armed_cpy_violation_aborts_immediately_without_lock(
    tmp_path: Path,
    armed_runtime: Path,
):
    exe = _compile_probe(
        tmp_path,
        armed_runtime,
        "cpy_mixed_immediate_probe",
        r'''
        #include "py_runtime.h"
        #include "py_internal.h"

        int main(void) {
            pcc_cpy_handle_move_owned_ref(NULL, NULL);
            return 7;  /* must never be reached: immediate abort */
        }
        ''',
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=30,
        env={**os.environ, "PCC_LOG": "runtime"},
    )
    assert result.returncode != 0, result.stdout + result.stderr
    assert "invalid native-handle move" in result.stderr


LOCKED_DEFER_SITE_MESSAGES = (
    "forwarded-source payload retirement failed before target teardown",
    "source side-table commit failed after payload detachment",
    "forwarded-source granule retirement invariant violated",
    "forwarded-source payload retirement failed before normal teardown",
    "pcc_gc_backend4_note_forwarding_removed_on_page_unlocked: forwarding count underflow / duplicate removal",
)
# Sites inside a symbol exported by py_runtime.h cannot assume the caller
# holds the graph lock, so they route by lock ownership instead: deferred for
# an owner, still immediately fatal for an unlocked caller.
LOCKED_MIXED_SITE_MESSAGES = (
    "source side-table commit detached count mismatch",
)


def _site_window(source: str, message: str) -> str:
    """Return the call expression surrounding one invariant message."""
    assert source.count(message) == 1, message
    end = source.index(message) + len(message)
    start = max(0, source.rindex("(", 0, source.index(message)) - 200)
    return source[start:end]


def test_cpy_handle_move_checks_defer_under_graph_lock():
    # All three checks use the bailing owner macro: a violation must not
    # fall through to the move and drop an owned foreign reference.

    internal = (RUNTIME_DIR / "src" / "py_internal.h").read_text(
        encoding="utf-8"
    )
    owner_macro = internal.split(
        "#define PCC_GC_OWNER_TRIPWIRE(cond, msg)", 1
    )[1].split("#else", 1)[0]
    assert "pcc_gc_tripwire_defer_or_fail(" in owner_macro
    assert "return;" in owner_macro


def test_strict_port_routes_locked_fatal_logs_through_deferred_slot():
    substrate = (
        RUNTIME_DIR / "py" / "freestanding_runtime_high_substrate.py"
    ).read_text(encoding="utf-8")
    # Both exports pin exact ABI widths, so the strict port and the C oracle
    # cannot drift on the line argument or the seam's return type.
    defer_export = substrate.split("def pcc_py_gc_defer_tripwire(", 1)[0]
    assert (
        '"pcc_py_gc_defer_tripwire", "void", ("ptr", "ptr", "i32")'
        in defer_export
    )
    seam_export = substrate.split("def pcc_gc_tripwire_defer_or_fail(", 1)[0]
    assert (
        '"pcc_gc_tripwire_defer_or_fail", "i32", ("ptr", "ptr", "i32")'
        in seam_export
    )
    internal = (RUNTIME_DIR / "src" / "py_internal.h").read_text(
        encoding="utf-8"
    )
    seam_decl = internal.split(
        "int pcc_gc_tripwire_defer_or_fail(", 1
    )[1].split(");", 1)[0]
    assert "int32_t line" in seam_decl
    unlock = substrate.split("def pcc_py_gc_minor_graph_unlock()", 1)[1].split(
        "@c_abi_export", 1
    )[0]
    # The kernel's pcc_thread_graph_lock_release owns depth and the physical
    # release; it answers 1 only after the outermost release stored (or
    # handed off) the word with a tripwire deferred. One finish site: on
    # that answer, before this caller leaves no-park.
    assert unlock.count("_finish_deferred_tripwire()") == 1
    reported = unlock.split(
        'if pcc_thread_graph_lock_release(global_addr("g_pcc_py_gc_minor_graph_lock")) != 0:', 1
    )[1]
    assert reported.index("_finish_deferred_tripwire()") < reported.index(
        "pcc_thread_no_park_exit()"
    )
    kernel = (RUNTIME_DIR / "py" / "freestanding_thread_kernel_pthread.py").read_text(
        encoding="utf-8"
    )
    release_fn = kernel.split("def pcc_thread_graph_lock_release(lock_word) -> int:", 1)[1].split(
        "@c_abi_export", 1
    )[0]
    nested = release_fn.index("if (state & 281474959933440) != 0:")
    physical = release_fn.index('atomic_store_i32(lock_word, 0, 0, "release")')
    handoff = release_fn.index("_graph_wait_release(lock_word)")
    deferred = release_fn.index("return 1")
    # A nested level returns before any release; the report follows both
    # the physical store and the hand-off to a waiter.
    assert nested < handoff < deferred and nested < physical < deferred

    promotion = (RUNTIME_DIR / "py/freestanding_gc_generational_promotion.py").read_text()
    assert "pcc_py_gc_defer_tripwire(" in promotion
    assert "pcc_runtime_tripwire_fail(" not in promotion

    # Deallocation runs outside the graph lock and keeps immediate fatals.
    dealloc = (RUNTIME_DIR / "py" / "py_obj_dealloc.py").read_text(
        encoding="utf-8"
    )
    assert 'extern(\n    "pcc_runtime_tripwire_fail"' in dealloc


