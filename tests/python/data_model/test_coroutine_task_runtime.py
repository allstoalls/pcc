from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

from tests.runtime_build_cache import runtime_source_root
from tests.owned_c_execution import run_c_build


def test_coroutine_and_task_done_result_runtime(tmp_path, pcc_runtime_archive):
    src = tmp_path / "coro_task_probe.c"
    exe = tmp_path / "coro_task_probe"
    src.write_text(
        textwrap.dedent(
            """
            #include "py_runtime.h"
            #include <stdio.h>

            static PyObject *entry(PyObject *captures, PyObject *args) {
                (void)captures; (void)args;
                return py_int_from_i64(42);
            }

            static PyObject *silent_entry(PyObject *captures, PyObject *args) {
                (void)captures; (void)args;
                return NULL;
            }

            int main(void) {
                PyObject *coro = py_coroutine_new_native("coro", (void *)entry, NULL, NULL);
                if (py_coroutine_is_done(coro) != 0) return 1;
                PyObject *result = py_await(coro);
                if (py_int_to_i64(result, NULL) != 42) return 2;
                if (py_coroutine_is_done(coro) != 1) return 3;
                PyObject *cached = py_coroutine_get_result(coro);
                if (py_int_to_i64(cached, NULL) != 42) return 4;

                PyObject *coro2 = py_coroutine_new_native("task-coro", (void *)entry, NULL, NULL);
                PyObject *task = py_task_new(coro2);
                if (py_task_is_done(task) != 0) return 5;
                PyObject *task_result = py_task_step(task);
                if (py_int_to_i64(task_result, NULL) != 42) return 6;
                if (py_task_is_done(task) != 1) return 7;
                PyObject *silent = py_coroutine_new_native(
                    "silent-coro", (void *)silent_entry, NULL, NULL
                );
                if (py_coroutine_run(silent) != NULL) return 8;
                if (!py_err_occurred()) return 9;
                py_clear_exception();
                if (py_await(NULL) != NULL || !py_err_occurred()) return 10;
                py_clear_exception();
                printf("coro-task-ok\\n");
                return 0;
            }
            """
        ),
        encoding="utf-8",
    )
    run_c_build(
        [
            os.environ.get("CC", "cc"),
            "-I", str(runtime_source_root(pcc_runtime_archive) / "include"),
            str(src), str(pcc_runtime_archive),
            "-lm", "-o", str(exe),
        ],
        check=True,
    )
    proc = subprocess.run([str(exe)], check=True, text=True, capture_output=True)
    assert proc.stdout.strip() == "coro-task-ok"


def test_coroutine_pointer_results_guard_silent_null_before_cleanup():
    py_source = Path("pcc/runtime/py/py_coroutine.py").read_text(
        encoding="utf-8"
    )
    messages = (
        "coroutine construction could not allocate coroutine state",
        "coroutine construction could not allocate captures tuple",
        "coroutine construction could not allocate arguments tuple",
        "coroutine entry returned NULL without setting an exception",
        "py_await received NULL awaitable",
        "__await__ returned NULL without setting an exception",
    )
    for source in (py_source,):
        assert "coroutine_require_result" in source
        for message in messages:
            assert message in source

    # Both callers use the same guarded, type-based slot. The named
    # dispatcher now owns the argument lifetime. No bound method or tuple
    # should have to be released before a silent NULL is diagnosed here.
    run = py_source.split("def py_await(awaitable):", 1)[1].split("def py_await_iterator(", 1)[0]
    assert run.index("iterator = py_await_iterator(awaitable)") < run.index("py_decref(iterator)")
    adapter = py_source.split("def py_await_iterator(awaitable):", 1)[1].split("def _awaits_as_coroutine", 1)[0]
    call = adapter.index("iterator = py_user_special_dispatch(")
    guard = adapter.index("_coroutine_require_result(", call)
    assert call < guard < adapter.index("py_decref(iterator)")
    assert "py_tuple_new(" not in adapter and "py_obj_getattr(" not in adapter
