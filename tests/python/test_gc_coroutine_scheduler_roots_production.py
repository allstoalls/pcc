from __future__ import annotations

import os
import subprocess
import textwrap
from pathlib import Path

from tests.owned_c_execution import run_c_build
from tests.runtime_build_cache import cached_pcc_python_runtime, cached_threaded_pcc_python_runtime

REPO_ROOT = Path(__file__).absolute().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"


def _cc() -> str:
    return os.environ.get("CC", "cc")


def _build_runtime(tmp_path: Path, *, with_threads: bool = False) -> Path:
    del tmp_path
    if with_threads:
        return cached_threaded_pcc_python_runtime()
    return cached_pcc_python_runtime()


def _compile_and_run(tmp_path: Path, source: str, *, with_threads: bool = False):
    work_runtime = _build_runtime(tmp_path, with_threads=with_threads)
    src = tmp_path / "coroutine_scheduler_roots_probe.c"
    exe = tmp_path / "coroutine_scheduler_roots_probe.out"
    src.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
    thread_flags = ["-DPCC_WITH_THREADS=1", "-pthread"] if with_threads else []
    build = run_c_build(
        [
            _cc(),
            *thread_flags,
            "-std=c11",
            f"-I{work_runtime / 'include'}",
            f"-I{work_runtime / 'src'}",
            str(src),
            str(work_runtime / "libpy_runtime_pcc_py.a"),
            "-lm",
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    return subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)


def test_scheduler_root_handle_unregister_keeps_legacy_api_observable(tmp_path):
    proc = _compile_and_run(
        tmp_path,
        """
        #include "py_runtime.h"
        #include "py_internal.h"
        #include <stdio.h>

        static int check_backend(int64_t backend) {

            PyObject *handle_root = 0;
            void *handle = pcc_gc_scheduler_root_register_handle(&handle_root);
            if (handle == 0) return 0;
            if (pcc_gc_scheduler_root_count() != 1) return 0;
            if (pcc_gc_slot_is_runtime_root(&handle_root) != 1) return 0;

            PyObject *legacy_root = 0;
            pcc_gc_scheduler_root_register(&legacy_root);
            if (pcc_gc_scheduler_root_count() != 2) return 0;

            pcc_gc_scheduler_root_unregister_handle(handle);
            if (pcc_gc_scheduler_root_count() != 1) return 0;
            if (pcc_gc_slot_is_runtime_root(&handle_root) != 0) return 0;
            if (pcc_gc_slot_is_runtime_root(&legacy_root) != 1) return 0;

            pcc_gc_scheduler_root_unregister(&legacy_root);
            return pcc_gc_scheduler_root_count() == 0;
        }

        int main(void) {
            for (int64_t backend = 0; backend <= 0; backend++) {
                int ok = check_backend(backend);
                printf("%lld:%d\\n", (long long)backend, ok);
                if (!ok) return (int)(20 + backend);
            }
            return 0;
        }
        """,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip().splitlines() == [
        "0:1",
    ]


def test_virtual_thread_bounded_carrier_pool_drains_ready_queue(tmp_path):
    proc = _compile_and_run(
        tmp_path,
        """
        #include "py_runtime.h"
        #include <stdio.h>

        static int resume_calls = 0;
        static int max_seen_carriers = 0;

        static void resume_step(void) {
            int64_t carriers = py_virtual_thread_carrier_count();
            int old = __atomic_load_n(&max_seen_carriers, __ATOMIC_ACQUIRE);
            while (
                carriers > old
                && !__atomic_compare_exchange_n(
                    &max_seen_carriers,
                    &old,
                    (int)carriers,
                    0,
                    __ATOMIC_ACQ_REL,
                    __ATOMIC_ACQUIRE
                )
            ) {}
            __atomic_add_fetch(&resume_calls, 1, __ATOMIC_ACQ_REL);
        }

        static PyObject *make_vthread(void) {
            int32_t frame_map[1] = {0};
            PyObject *cont = py_continuation_new(frame_map, 0, (void *)&resume_step);
            if (cont == 0) return 0;
            PyObject *vt = py_virtual_thread_new(cont);
            pcc_gc_release(cont);
            return vt;
        }

        int main(void) {
            if (!pcc_threads_enabled()) return 2;

            PyObject *threads[8];
            for (int i = 0; i < 8; i++) {
                threads[i] = make_vthread();
                if (threads[i] == 0) return 4;
                if (py_virtual_thread_start(threads[i]) != 0) return 5;
            }
            if (py_virtual_thread_ready_count() != 8) return 6;

            int64_t ran = py_virtual_thread_run_carrier_pool(3, 8);
            if (ran != 8) return 7;
            if (__atomic_load_n(&resume_calls, __ATOMIC_ACQUIRE) != 8) return 8;
            if (__atomic_load_n(&max_seen_carriers, __ATOMIC_ACQUIRE) < 2) return 9;
            if (py_virtual_thread_ready_count() != 0) return 10;
            if (py_virtual_thread_carrier_count() != 1) return 11;

            for (int i = 0; i < 8; i++) {
                if (py_virtual_thread_state(threads[i]) != 4) return 12;
                pcc_gc_release(threads[i]);
            }

            printf("virtual-thread-carrier-pool-ok\\n");
            return 0;
        }
        """,
        with_threads=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "virtual-thread-carrier-pool-ok"


def test_virtual_thread_typed_resume_and_persistent_pool_pin_blocking(tmp_path):
    proc = _compile_and_run(
        tmp_path,
        """
        #include "py_runtime.h"
        #include <unistd.h>
        #include <stdio.h>

        static PyObject *global_lock = 0;

        static int64_t resume_typed(PyObject *vthread, PyObject *cont) {
            PyObject *current = py_virtual_thread_current();
            if (current != vthread) return -2;
            py_decref(current);

            if (py_continuation_resume_abi(cont) != 1) return -3;
            PyObject *saved = py_continuation_get_slot(cont, 0);
            int overflow = 0;
            int64_t raw = py_int_to_i64(saved, &overflow);
            py_decref(saved);
            if (overflow || raw != 41) return -4;

            /* Only a wait blocks the carrier: a free lock is taken without a
               pin, and waiting for a held one pins. */
            int64_t pin_before = py_virtual_thread_pin_event_count();
            if (py_threading_lock_acquire(global_lock) != 0) return -5;
            if (py_virtual_thread_pin_event_count() != pin_before) return -6;
            PyObject *timeout = py_float_from_f64(0.01);
            int64_t waited = py_threading_lock_acquire_args(global_lock, 0, timeout);
            py_decref(timeout);
            if (waited != 1) return -7;
            if (py_virtual_thread_pin_event_count() <= pin_before) return -8;
            if (py_threading_lock_release(global_lock) != 0) return -9;

            PyObject *result = py_int_from_i64(raw + 1);
            int64_t rc = py_virtual_thread_complete(vthread, result);
            py_decref(result);
            return rc;
        }

        int main(void) {
            global_lock = py_threading_lock_new();
            if (global_lock == 0) return 2;

            int32_t frame_map[1] = {1};
            PyObject *slots[1] = {py_int_from_i64(41)};
            PyObject *cont = py_continuation_new_typed(frame_map, slots, (void *)&resume_typed);
            py_decref(slots[0]);
            if (cont == 0) return 3;
            if (py_continuation_resume_abi(cont) != 1) return 4;

            PyObject *vt = py_virtual_thread_new(cont);
            py_decref(cont);
            if (vt == 0) return 5;
            if (py_virtual_thread_carrier_pool_start(2) != 2) return 6;
            for (int i = 0; i < 200 && py_virtual_thread_carrier_count() < 2; i++) {
                (void)usleep(1000);
            }
            if (py_virtual_thread_carrier_count() < 2) return 7;
            if (py_virtual_thread_start(vt) != 0) return 8;
            for (int i = 0; i < 200 && py_virtual_thread_state(vt) != 4; i++) {
                (void)usleep(1000);
            }
            if (py_virtual_thread_state(vt) != 4) return 9;
            if (py_virtual_thread_carrier_pool_stop() != 2) return 10;
            if (py_virtual_thread_carrier_count() != 1) return 11;

            PyObject *result = py_virtual_thread_result(vt);
            int overflow = 0;
            int64_t raw = py_int_to_i64(result, &overflow);
            py_decref(result);
            if (overflow || raw != 42) return 12;

            py_decref(global_lock);
            py_decref(vt);
            printf("virtual-thread-typed-resume-persistent-pool-ok\\n");
            return 0;
        }
        """,
        with_threads=True,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.strip() == "virtual-thread-typed-resume-persistent-pool-ok"
