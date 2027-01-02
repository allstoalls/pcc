"""store_ptr prepare/commit/finish transaction, CAPI pin and lease lifetimes, sorted/min-max/enumerate root balance.

Split from ``test_gc_threading_substrate.py``; collected only through
that facade so pytest node ids stay stable.
"""
import re

import pytest

from _gc_substrate_common import *  # noqa: F401,F403


@pytest.mark.parametrize("kind", ["pcc_python"])
def test_graph_lock_recursive_depth_maps_to_one_no_park_lease(
    tmp_path: Path,
    kind: str,
) -> None:
    executable = _compile_runtime_probe(
        tmp_path,
        kind=kind,
        threaded=True,
        stem="graph_lock_no_park_lease",
        source_text=(
            "#define PCC_PROBE_STRICT "
            + ("1\n")
            + r'''
            #include "py_internal.h"
            #include <stdint.h>

            extern int64_t pcc_thread_no_park_depth(void);
#if PCC_PROBE_STRICT
            extern void pcc_py_gc_minor_graph_lock(void);
            extern void pcc_py_gc_minor_graph_unlock(void);
#define PROBE_LOCK() pcc_py_gc_minor_graph_lock()
#define PROBE_UNLOCK() pcc_py_gc_minor_graph_unlock()
#else
#define PROBE_LOCK() pcc_gc_root_slot_lock()
#define PROBE_UNLOCK() pcc_gc_root_slot_unlock()
#endif

            int main(void) {
                if (pcc_threads_enabled() != 1) return 2;
                if (pcc_current_thread_id() <= 0) return 3;
                if (pcc_thread_no_park_depth() != 0) return 4;
                PROBE_LOCK();
                if (pcc_thread_no_park_depth() != 1) return 5;
                PROBE_LOCK();
                if (pcc_thread_no_park_depth() != 1) return 6;
                PROBE_UNLOCK();
                if (pcc_thread_no_park_depth() != 1) return 7;
                PROBE_UNLOCK();
                if (pcc_thread_no_park_depth() != 0) return 8;
                return 0;
            }
        '''),
    )
    run = subprocess.run(
        [str(executable)], capture_output=True, text=True, timeout=30
    )
    assert run.returncode == 0, (
        f"{kind} graph-lock/no-park probe returned {run.returncode}: "
        + run.stdout
        + run.stderr
    )


# ---------------------------------------------------------------------------
# Backend-4 fresh-allocation admission.
#
# PY_FLAG_GC_FRESH_ALLOC is the only thing that keeps a half-built object out
# of the relocation set: pcc_gc_relocation_set_add refuses it, and the zpage
# candidate snapshot refuses a fresh owner outright.  So any tag that
# pcc_gc_colored_relocate_copy_supported_tag accepts must also be admitted at
# pcc_gc_alloc, or a mid-construction object of that tag can be copied with
# uninitialized pointer slots.  Admission alone is not enough either: a tag
# admitted whose constructor never publishes would stay fresh forever and
# could never relocate, which is why each test below pairs the two halves.
#
# These three tests previously asserted the OPPOSITE -- that FUNC/ITER,
# GEN/COROUTINE/CONTINUATION/TASK and STATICMETHOD stay out of the admission
# set.  That was the static contract for two [DENIED] verdicts in
# docs/investigations/gc-backend4-relocation-mutator-quiescence.md, whose
# reason was an implementation blocker ("the first ordinary allocation fail[s]
# through the same recursive MemoryError path"), not an argument against
# admission.  The blocker is gone: see that investigation's 2026-09-08 update
# for the strict-GC4 execution evidence that overturned both verdicts.
# ---------------------------------------------------------------------------


def _backend4_fresh_admission_sources() -> str:
    """The admission condition of pcc_gc_alloc."""

    py_obj = PY_OBJ_PORT.read_text(encoding="utf-8")
    return py_obj.split("def pcc_gc_alloc(", 1)[1].split(
        '@c_abi_export("pcc_gc_publish_initialized")', 1
    )[0]


def _publishes(*relative_paths: str) -> None:
    for relative in relative_paths:
        source = (RUNTIME_DIR / relative).read_text(encoding="utf-8")
        assert "pcc_gc_publish_initialized(" in source, relative


def test_capi_unicode_bytes_raw_accessors_pin_without_polluting_internal_utf8():
    header = (
        REPO_ROOT / "pcc/include/python/Python.h"
    ).read_text(encoding="utf-8")
    for macro in (
        "PyUnicode_1BYTE_DATA", "PyUnicode_2BYTE_DATA",
        "PyUnicode_4BYTE_DATA", "PyUnicode_DATA",
    ):
        line = next(line for line in header.splitlines() if line.startswith(f"#define {macro}"))
        assert "pcc_capi_str_utf8_pinned" in line


    strict_utf8 = (
        RUNTIME_DIR / "py" / "py_str_accessors.py"
    ).read_text(encoding="utf-8")
    strict_internal = strict_utf8.split("def py_str_utf8(s):", 1)[1].split(
        '@c_abi_export("pcc_capi_str_utf8_pinned")', 1
    )[0]
    assert "pcc_gc_pin" not in strict_internal
    strict_unicode = (
        RUNTIME_DIR / "py" / "py_capi_unicode_runtime.py"
    ).read_text(encoding="utf-8")
    # Both accessors take the bytes from the one helper that pins them.
    assert strict_unicode.count("pcc_capi_str_utf8_pinned(text)") == 1
    assert strict_unicode.count(" _utf8(obj)\n") == 2
