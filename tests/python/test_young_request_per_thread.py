"""A young collection request belongs to the thread that made it.

``_gc_maybe_auto_collect`` sets the young request, calls ``pcc_gc_collect``
and clears it; ``pcc_gc_tracked_materialize``, under that thread's stop,
builds a young view when the request is set and a view of every tracked
object otherwise. The request was one process-wide word: a thread that had
finished its young collection cleared it while another thread, which had
set it as well, still waited for its own stop. That collection then built a
full view of every tracked object in one stop. Eight threads allocating
1.6 million objects spent most of their time in about fifteen such stops,
the last ones near 0.4 seconds each, while a single thread never raced and
never paused longer than a few milliseconds.

The request is now thread-local in the module that reads it, and other
objects reach it through ``pcc_gc_young_request_set`` and
``pcc_gc_young_requested`` (a direct reference to another object's
thread-local symbol is not portable).
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
from pathlib import Path

import pytest


RUNTIME = Path(__file__).resolve().parents[2] / "pcc" / "runtime" / "py"
TRACKING = RUNTIME / "freestanding_gc_tracking.py"
STATE = RUNTIME / "freestanding_gc_state.py"
PY_OBJ = RUNTIME / "py_obj.py"
NAME = "pcc_gc_backend0_young_request"


def _module_calls(path: Path, function: str | None = None) -> list[ast.Call]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    scope = tree
    if function is not None:
        matches = [node for node in tree.body
                   if isinstance(node, ast.FunctionDef) and node.name == function]
        assert len(matches) == 1, function
        scope = matches[0]
    return [node for node in ast.walk(scope) if isinstance(node, ast.Call)]


def _names_word(call: ast.Call) -> bool:
    return any(isinstance(arg, ast.Constant) and arg.value == NAME for arg in ast.walk(call))


def _constant_args(call: ast.Call) -> list:
    return [arg.value if isinstance(arg, ast.Constant) else None for arg in call.args]


def test_request_is_thread_local_in_the_reading_module():
    definitions = [
        call.func.id for call in _module_calls(TRACKING)
        if isinstance(call.func, ast.Name) and call.func.id.startswith("define_")
        and call.args and isinstance(call.args[0], ast.Constant) and call.args[0].value == NAME
    ]
    assert definitions == ["define_thread_local_i32"]
    assert not any(_names_word(call) for call in _module_calls(STATE))
    exports = {
        node.name: [dec.args[0].value for dec in node.decorator_list
                    if isinstance(dec, ast.Call) and dec.args]
        for node in ast.parse(TRACKING.read_text(encoding="utf-8")).body
        if isinstance(node, ast.FunctionDef)
    }
    assert exports["pcc_gc_young_request_set"] == ["pcc_gc_young_request_set"]
    assert exports["pcc_gc_young_requested"] == ["pcc_gc_young_requested"]


def test_other_objects_reach_the_request_through_the_exports():
    # py_obj.py is another object: it never names the thread-local symbol.
    assert not any(_names_word(call) for call in _module_calls(PY_OBJ))
    calls = [
        (call.func.id, _constant_args(call))
        for call in sorted(_module_calls(PY_OBJ, "_gc_maybe_auto_collect"), key=lambda call: call.lineno)
        if isinstance(call.func, ast.Name)
        and call.func.id in ("pcc_gc_young_request_set", "pcc_gc_collect")
    ]
    # Without generations a full collection; the verdict of a full one, the
    # middle and the young generation, each asked for before its collection
    # with the generation that it counts for (None where a function tells);
    # one more for each further piece of a full one; then no request is left.
    assert calls == [
        ("pcc_gc_collect", [2]),
        ("pcc_gc_young_request_set", [3]), ("pcc_gc_collect", [None]),
        ("pcc_gc_young_request_set", [2]), ("pcc_gc_collect", [1]),
        ("pcc_gc_young_request_set", [1]), ("pcc_gc_collect", [0]),
        ("pcc_gc_collect", [None]),
        ("pcc_gc_young_request_set", [0]),
    ]
    assert any(
        isinstance(call.func, ast.Name) and call.func.id == "pcc_gc_young_requested"
        for call in _module_calls(PY_OBJ, "pcc_gc_collect")
    )


NATIVE_SOURCE = r'''
#include "py_runtime.h"
#include <stdint.h>
#include <stdio.h>

extern int64_t pcc_thread_start(void **, void *(*)(void *), void *);
extern int64_t pcc_thread_join(void *, void **);
extern void pcc_gc_young_request_set(int64_t);
extern int64_t pcc_gc_young_requested(void);
extern int64_t py_gc_collect(void);

enum { THREADS = 4, ROUNDS = 2000 };
static int64_t failure, requested, finished;

static void fail(int64_t code) {
    int64_t none = 0;
    __atomic_compare_exchange_n(&failure, &none, code, 0, __ATOMIC_ACQ_REL, __ATOMIC_ACQUIRE);
}

/* Each thread sets and clears its own request as the automatic collection
 * does, with collections in between, while the main thread's stays set. */
static void *requester(void *raw) {
    (void)raw;
    if (pcc_gc_young_requested() != 0) { fail(10); return 0; }
    __atomic_add_fetch(&requested, 1, __ATOMIC_ACQ_REL);
    for (int round = 0; round < ROUNDS; round++) {
        pcc_gc_young_request_set(1);
        if (pcc_gc_young_requested() != 1) { fail(11); return 0; }
        if (round % 500 == 0 && py_gc_collect() < 0) { fail(12); return 0; }
        pcc_gc_young_request_set(0);
        if (pcc_gc_young_requested() != 0) { fail(13); return 0; }
        pcc_thread_safepoint();
    }
    __atomic_add_fetch(&finished, 1, __ATOMIC_ACQ_REL);
    return 0;
}

int main(void) {
    if (pcc_threads_enabled() != 1) return 1;
    pcc_current_thread_id();
    if (pcc_gc_young_requested() != 0) return 2;
    pcc_gc_young_request_set(1);
    void *handles[THREADS];
    for (int i = 0; i < THREADS; i++) {
        if (pcc_thread_start(&handles[i], requester, 0) != 0) return 3;
    }
    for (int i = 0; i < THREADS; i++) {
        void *result = 0;
        if (pcc_thread_join(handles[i], &result) != 0 || result) return 4;
    }
    if (__atomic_load_n(&failure, __ATOMIC_ACQUIRE)) return (int)failure;
    if (requested != THREADS || finished != THREADS) return 5;
    /* Every other thread cleared its own request: this one is still set. */
    if (pcc_gc_young_requested() != 1) return 6;
    pcc_gc_young_request_set(0);
    if (pcc_gc_young_requested() != 0) return 7;
    printf("YOUNG_REQUEST_OK threads=%d\n", THREADS);
    return 0;
}
'''


@pytest.mark.integration
def test_native_threads_own_their_young_requests(tmp_path, threaded_pcc_runtime_archive):
    from tests.owned_c_execution import compile_owned_c_with_runtime
    from tests.python.process_timeout import run_process_group_timeout

    source = tmp_path / "young_request.c"
    source.write_text(NATIVE_SOURCE)
    binary = tmp_path / "young_request"
    compile_owned_c_with_runtime(source, binary, runtime_archive=threaded_pcc_runtime_archive)
    result = run_process_group_timeout(
        [str(binary)], timeout=60,
        env=dict(os.environ, PCC_THREADS="1", PCC_REFCOUNT_KIND="atomic"),
    )
    receipt = {
        "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        "returncode": result.returncode, "stdout": result.stdout, "stderr": result.stderr,
    }
    (tmp_path / "young-request.json").write_text(json.dumps(receipt, indent=2) + "\n")
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "YOUNG_REQUEST_OK threads=4\n", "",
    )
