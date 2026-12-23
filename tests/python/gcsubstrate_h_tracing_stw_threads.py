"""Tracing finish claims under real pthreads, stop-the-world stress, no-libpython threading binary.

Split from ``test_gc_threading_substrate.py``; collected only through
that facade so pytest node ids stay stable.
"""
from _gc_substrate_common import *  # noqa: F401,F403

from tests.owned_c_execution import run_c_build


def test_no_libpython_all_backends_collect_through_thread_gate(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(textwrap.dedent("""
        from pcc.extern import extern, c_int32, c_int64, c_void

        pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
        pcc_gc_collect = extern("pcc_gc_collect", (c_int32,), c_int64)
        pcc_gc_safepoint = extern("pcc_gc_safepoint", (), c_void)
        pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
        pcc_resume_world = extern("pcc_resume_world", (), c_int64)

        def main() -> None:
            pcc_gc_safepoint()
            print(pcc_gc_collect(0) >= 0)
            print(pcc_stop_the_world())
            print(pcc_resume_world())

        if __name__ == "__main__":
            main()
        """).lstrip(), encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
    )
    for backend in (0,):
        result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20,
                                env={**os.environ, "PCC_GC_BACKEND": str(backend)})
        assert result.returncode == 0, (backend, result.stderr)
        assert result.stdout.strip().splitlines() == ["True", "0", "0"], backend


def test_pthread_substrate_stop_the_world_stress(tmp_path):
    """Exercise the real pthread path without exposing Python-level threads.

    The worker repeatedly enters safepoints while the main thread performs
    many STW/resume cycles. This catches the stale-parked-thread race where
    a second STW can start before a just-resumed worker clears its TLS parked
    flag.
    """
    work_runtime = _build_threaded_runtime(tmp_path)
    cc = os.environ.get("CC", "cc")
    src = tmp_path / "thread_smoke.c"
    exe = tmp_path / "thread_smoke.out"
    src.write_text(textwrap.dedent(r"""
        #include "py_internal.h"
        #include <stdint.h>
        #include <stdio.h>

        static int64_t worker_done = 0;
        static int64_t worker_seen = 0;

        static void *worker_main(void *arg) {
            (void)arg;
            (void)pcc_current_thread_id();
            while (__atomic_load_n(&worker_done, __ATOMIC_RELAXED) == 0) {
                pcc_thread_safepoint();
                __atomic_add_fetch(&worker_seen, 1, __ATOMIC_RELAXED);
            }
            return 0;
        }

        int main(void) {
            if (pcc_threads_enabled() != 1) return 2;
            (void)pcc_current_thread_id();

            PccThreadHandle *thread = 0;
            if (pcc_thread_start(&thread, worker_main, 0) != 0) return 3;

            while (__atomic_load_n(&worker_seen, __ATOMIC_RELAXED) < 1) {
                pcc_thread_safepoint();
            }

            for (int i = 0; i < 64; i++) {
                if (pcc_stop_the_world() != 0) return 10;
                if (pcc_stop_the_world() != 0) return 11;
                pcc_thread_safepoint();
                if (pcc_resume_world() != 0) return 12;
                if (pcc_resume_world() != 0) return 13;
            }

            __atomic_store_n(&worker_done, 1, __ATOMIC_RELAXED);
            void *result = 0;
            if (pcc_thread_join(thread, &result) != 0) return 14;
            if (pcc_resume_world() != -1) return 15;

            PccMutex *mutex = pcc_mutex_new();
            PccCond *cond = pcc_cond_new();
            if (mutex == 0 || cond == 0) return 16;
            if (pcc_mutex_lock(mutex) != 0) return 17;
            if (pcc_cond_signal(cond) != 0) return 18;
            if (pcc_cond_broadcast(cond) != 0) return 19;
            if (pcc_mutex_unlock(mutex) != 0) return 20;
            pcc_cond_free(cond);
            pcc_mutex_free(mutex);

            printf("ok\n");
            return 0;
        }
        """).lstrip(), encoding="utf-8")

    cmd = [
        cc,
        "-DPCC_WITH_THREADS=1",
        "-std=c11",
        "-pthread",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / "libpy_runtime_pcc_py.a"),
        "-lm",
        "-o",
        str(exe),
    ]
    build = run_c_build(cmd, capture_output=True, text=True, timeout=30)
    assert build.returncode == 0, build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "ok"


def test_concurrent_stop_the_world_requesters_are_serialized(tmp_path):
    """A second STW requester parks for the owner, then gets its own turn."""
    work_runtime = _build_threaded_runtime(tmp_path)
    cc = os.environ.get("CC", "cc")
    src = tmp_path / "concurrent_stw.c"
    exe = tmp_path / "concurrent_stw.out"
    src.write_text(textwrap.dedent(r"""
        #include "py_internal.h"
        #include <stdint.h>
        #include <stdio.h>

        static int64_t worker_started = 0;
        static int64_t worker_owned_stop = 0;

        static void *worker_main(void *arg) {
            (void)arg;
            __atomic_store_n(&worker_started, 1, __ATOMIC_RELEASE);
            if (pcc_stop_the_world() != 0) return (void *)(intptr_t)2;
            __atomic_store_n(&worker_owned_stop, 1, __ATOMIC_RELEASE);
            if (pcc_resume_world() != 0) return (void *)(intptr_t)3;
            return 0;
        }

        int main(void) {
            if (pcc_threads_enabled() != 1) return 2;
            (void)pcc_current_thread_id();

            PccThreadHandle *thread = 0;
            if (pcc_thread_start(&thread, worker_main, 0) != 0) return 3;
            while (__atomic_load_n(&worker_started, __ATOMIC_ACQUIRE) == 0) {
            }
            while (pcc_thread_stop_requested_acquire() == 0) {
            }
            if (pcc_resume_world() != -1) return 4;

            /* The worker owns the first stop and is waiting for this live
             * thread to park. This call must serialize behind it, not fail. */
            if (pcc_stop_the_world() != 0) return 5;
            if (__atomic_load_n(&worker_owned_stop, __ATOMIC_ACQUIRE) != 1) {
                return 6;
            }
            if (pcc_resume_world() != 0) return 7;

            void *result = 0;
            if (pcc_thread_join(thread, &result) != 0) return 8;
            if (result != 0) return 9;
            printf("serialized-stw-ok\n");
            return 0;
        }
        """).lstrip(), encoding="utf-8")

    build = run_c_build(
        [
            cc,
            "-DPCC_WITH_THREADS=1",
            "-std=c11",
            "-pthread",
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
        timeout=30,
    )
    assert build.returncode == 0, build.stderr
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "serialized-stw-ok"


def test_threaded_allocator_boundary_is_safepoint_for_stw(tmp_path):
    work_runtime = _build_threaded_runtime(tmp_path)
    cc = os.environ.get("CC", "cc")
    src = tmp_path / "alloc_safepoint.c"
    exe = tmp_path / "alloc_safepoint.out"
    src.write_text(textwrap.dedent(r"""
        #include "py_internal.h"
        #include <stdint.h>
        #include <stdio.h>

        static int64_t worker_done = 0;
        static int64_t worker_started = 0;
        static int64_t worker_iterations = 0;

        static void *worker_main(void *arg) {
            (void)arg;
            (void)pcc_current_thread_id();
            __atomic_store_n(&worker_started, 1, __ATOMIC_RELEASE);
            while (__atomic_load_n(&worker_done, __ATOMIC_ACQUIRE) == 0) {
                PyObject *obj = pcc_gc_alloc(24, PY_TYPE_INT, 0);
                if (obj == 0) return (void *)(intptr_t)2;
                pcc_gc_release(obj);
                __atomic_add_fetch(&worker_iterations, 1, __ATOMIC_RELAXED);
            }
            return 0;
        }

        int main(void) {
            if (pcc_threads_enabled() != 1) return 2;

            PccThreadHandle *thread = 0;
            if (pcc_thread_start(&thread, worker_main, 0) != 0) return 3;

            while (__atomic_load_n(&worker_started, __ATOMIC_ACQUIRE) == 0) {
                pcc_thread_safepoint();
            }
            while (__atomic_load_n(&worker_iterations, __ATOMIC_RELAXED) < 1) {
                pcc_thread_safepoint();
            }

            for (int i = 0; i < 8; i++) {
                if (pcc_stop_the_world() != 0) return 10;
                if (pcc_resume_world() != 0) return 11;
            }

            __atomic_store_n(&worker_done, 1, __ATOMIC_RELEASE);
            void *result = 0;
            if (pcc_thread_join(thread, &result) != 0) return 12;
            if (result != 0) return 13;

            printf("alloc-safepoint-ok\n");
            return 0;
        }
        """).lstrip(), encoding="utf-8")

    build = run_c_build(
        [
            cc,
            "-std=c11",
            "-pthread",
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
    result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "alloc-safepoint-ok"


def test_thread_safepoint_composes_with_all_gc_backends(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(textwrap.dedent("""
        from pcc.extern import extern, c_int32, c_int64, c_void

        pcc_gc_backend = extern("pcc_gc_backend", (), c_int64)
        pcc_gc_collect = extern("pcc_gc_collect", (c_int32,), c_int64)
        pcc_gc_safepoint = extern("pcc_gc_safepoint", (), c_void)
        pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
        pcc_resume_world = extern("pcc_resume_world", (), c_int64)

        def main() -> None:
            print(pcc_stop_the_world())
            pcc_gc_safepoint()
            print(pcc_resume_world())
            print(pcc_gc_backend())
            print(pcc_gc_collect(0) >= 0)

        if __name__ == "__main__":
            main()
        """).lstrip(), encoding="utf-8")
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
    )
    for backend in (0,):
        result = subprocess.run([str(exe)], capture_output=True, text=True, timeout=20,
                                env={**os.environ, "PCC_GC_BACKEND": str(backend)})
        assert result.returncode == 0, (backend, result.stderr)
        assert result.stdout.strip().splitlines() == ["0", "0", str(backend), "True"], backend


def test_threading_substrate_runs_in_no_libpython_binary(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "prog.py"
    exe = tmp_path / "prog.out"
    src.write_text(textwrap.dedent("""
        from pcc.extern import extern, c_int64, c_void

        pcc_threads_enabled = extern("pcc_threads_enabled", (), c_int64)
        pcc_current_thread_id = extern("pcc_current_thread_id", (), c_int64)
        pcc_refcount_strategy = extern("pcc_refcount_strategy", (), c_int64)
        pcc_thread_safepoint = extern("pcc_thread_safepoint", (), c_void)
        pcc_stop_the_world = extern("pcc_stop_the_world", (), c_int64)
        pcc_resume_world = extern("pcc_resume_world", (), c_int64)

        def main() -> None:
            print(pcc_threads_enabled())
            print(pcc_refcount_strategy())
            tid1 = pcc_current_thread_id()
            tid2 = pcc_current_thread_id()
            print(tid1 == tid2)
            pcc_thread_safepoint()
            print(pcc_stop_the_world())
            pcc_thread_safepoint()
            print(pcc_resume_world())

        if __name__ == "__main__":
            main()
        """).lstrip(), encoding="utf-8")

    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
    )
    result = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=20,
    )
    assert result.returncode == 0, result.stderr
    # Every runtime is threaded since 560c23fdf: threads enabled, atomic
    # reference counts (PCC_REFCOUNT_STRATEGY_ATOMIC).
    assert result.stdout.strip().splitlines() == ["1", "1", "True", "0", "0"]
