from __future__ import annotations

import os
import pytest
import subprocess
import textwrap
from pathlib import Path

from tests.python._gc_substrate_common import _runtime_variant

REPO_ROOT = Path(__file__).absolute().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
_TSAN_UNAVAILABLE_BY_CC: dict[str, str | None] = {}


def _require_thread_sanitizer_runtime(tmp_path: Path, cc: str) -> None:
    if cc in _TSAN_UNAVAILABLE_BY_CC:
        reason = _TSAN_UNAVAILABLE_BY_CC[cc]
        if reason is not None:
            pytest.fail(reason)
        return
    probe = tmp_path / "tsan_availability.c"
    exe = tmp_path / "tsan_availability.out"
    probe.write_text(
        textwrap.dedent(
            r"""
            #include <pthread.h>

            static void *worker(void *arg) {
                (void)arg;
                return 0;
            }

            int main(void) {
                pthread_t thread;
                if (pthread_create(&thread, 0, worker, 0) != 0) return 1;
                return pthread_join(thread, 0) == 0 ? 0 : 2;
            }
            """
        ).lstrip(),
        encoding="utf-8",
    )
    build = subprocess.run(
        [
            cc,
            "-std=c11",
            "-pthread",
            "-fsanitize=thread",
            str(probe),
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if build.returncode != 0:
        stderr = build.stderr.lower()
        if "sanitize" in stderr or "tsan" in stderr:
            reason = "ThreadSanitizer runtime is not available for this compiler"
            _TSAN_UNAVAILABLE_BY_CC[cc] = reason
            pytest.fail(reason)
        assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=30)
    if run.returncode != 0:
        reason = (
            "ThreadSanitizer runtime crashes before pcc code runs "
            f"(exit {run.returncode})"
        )
        _TSAN_UNAVAILABLE_BY_CC[cc] = reason
        pytest.fail(reason)
    _TSAN_UNAVAILABLE_BY_CC[cc] = None


def _tsan_environment() -> dict[str, str]:
    """The environment of a sanitized program that links the pcc runtime.

    The sanitizer stops at its start unless ``puts`` in the process is its
    own. The runtime archive has a ``puts`` for programs without a host C
    library, so that check is off here;
    test_threadsanitizer_reports_a_race_on_a_pcc_thread shows that races are
    still found without it.
    """
    options = "halt_on_error=1:abort_on_error=0:exitcode=66:verify_interceptors=0"
    return dict(os.environ, TSAN_OPTIONS=options)


def _build_threaded_runtime(
    tmp_path: Path,
    *,
    cc: str,
    tsan: bool = False,
    pcc_python: bool = False,
) -> tuple[Path, Path]:
    """Return current headers and the verified threaded pcc-Python archive.

    pcc-emitted runtime code carries no ThreadSanitizer instrumentation, so
    the ``tsan`` probes instrument only their C harness; they still drive the
    runtime's concurrent paths and check results.
    """
    del tmp_path, cc, tsan, pcc_python
    return _runtime_variant("pcc_python", threaded=True)


# The sanitizer runtime needs the host C library, which only a macOS runtime shares.
@pytest.mark.pcc_gate(platforms=("darwin",), probe="tsan")
def test_pthread_stw_threadsanitizer_smoke_or_skip(tmp_path):
    cc = os.environ.get("CC", "clang")
    _require_thread_sanitizer_runtime(tmp_path, cc)
    work_runtime, runtime_archive = _build_threaded_runtime(tmp_path, cc=cc, tsan=True)

    src = tmp_path / "tsan_smoke.c"
    exe = tmp_path / "tsan_smoke.out"
    src.write_text(textwrap.dedent(r"""
        #include "py_internal.h"
        #include <stdint.h>

        static int64_t done = 0;

        static void *worker(void *arg) {
            (void)arg;
            while (__atomic_load_n(&done, __ATOMIC_RELAXED) == 0) {
                pcc_thread_safepoint();
            }
            return 0;
        }

        int main(void) {
            PccThreadHandle *t = 0;
            if (pcc_thread_start(&t, worker, 0) != 0) return 1;
            for (int i = 0; i < 8; i++) {
                if (pcc_stop_the_world() != 0) return 2;
                if (pcc_resume_world() != 0) return 3;
            }
            __atomic_store_n(&done, 1, __ATOMIC_RELAXED);
            return pcc_thread_join(t, 0) == 0 ? 0 : 4;
        }
        """).lstrip(), encoding="utf-8")
    cmd = [
        cc, "-DPCC_WITH_THREADS=1", "-std=c11", "-pthread", "-fsanitize=thread",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src), str(runtime_archive), "-lm", "-o", str(exe),
    ]
    build = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if build.returncode != 0:
        # Some CI images lack TSan-capable clang runtimes.
        assert "sanitize" in build.stderr.lower() or "tsan" in build.stderr.lower()
        return
    run = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=30, env=_tsan_environment(),
    )
    assert run.returncode == 0, run.stderr
    assert "data race" not in (run.stdout + run.stderr).lower()


@pytest.mark.pcc_gate(platforms=("darwin",), probe="tsan")
def test_threadsanitizer_reports_a_race_on_a_pcc_thread(tmp_path):
    """The programs beside this one can fail: a race in one is reported."""
    cc = os.environ.get("CC", "clang")
    _require_thread_sanitizer_runtime(tmp_path, cc)
    work_runtime, runtime_archive = _build_threaded_runtime(tmp_path, cc=cc, tsan=True)
    src = tmp_path / "tsan_race.c"
    exe = tmp_path / "tsan_race.out"
    src.write_text(textwrap.dedent(r"""
        #include "py_internal.h"
        #include <stdint.h>

        static int64_t shared = 0;
        /* Relaxed: they make the two loops overlap and order nothing. */
        static int started = 0, done = 0;

        static void *worker(void *arg) {
            (void)arg;
            __atomic_store_n(&started, 1, __ATOMIC_RELAXED);
            while (!__atomic_load_n(&done, __ATOMIC_RELAXED)) shared++;
            return 0;
        }

        int main(void) {
            PccThreadHandle *t = 0;
            if (pcc_thread_start(&t, worker, 0) != 0) return 1;
            while (!__atomic_load_n(&started, __ATOMIC_RELAXED)) {}
            for (int i = 0; i < 1000; i++) shared++;
            __atomic_store_n(&done, 1, __ATOMIC_RELAXED);
            return pcc_thread_join(t, 0) == 0 ? 0 : 4;
        }
        """).lstrip(), encoding="utf-8")
    build = subprocess.run(
        [
            cc, "-DPCC_WITH_THREADS=1", "-std=c11", "-pthread", "-fsanitize=thread",
            f"-I{work_runtime / 'include'}",
            f"-I{work_runtime / 'src'}",
            str(src), str(runtime_archive), "-lm", "-o", str(exe),
        ],
        capture_output=True, text=True, timeout=30,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=30, env=_tsan_environment(),
    )
    assert run.returncode == 66, (run.returncode, run.stderr)
    assert "data race" in run.stderr.lower()


# The sanitizer runtime needs the host C library, which only a macOS runtime shares.
@pytest.mark.pcc_gate(platforms=("darwin",), probe="tsan")
def test_generational_scheduler_root_registry_threadsanitizer_or_skip(tmp_path):
    cc = os.environ.get("CC", "clang")
    _require_thread_sanitizer_runtime(tmp_path, cc)
    work_runtime, runtime_archive = _build_threaded_runtime(tmp_path, cc=cc, tsan=True)

    src = tmp_path / "gen_scheduler_roots_tsan_probe.c"
    exe = tmp_path / "gen_scheduler_roots_tsan_probe.out"
    src.write_text(textwrap.dedent(r"""
        #include "py_runtime.h"
        #include "py_internal.h"
        #include <stdint.h>
        #include <unistd.h>

        enum {
            REGISTRAR_THREADS = 4,
            REGISTRY_ROUNDS = 1200
        };

        static PyObject *scheduler_slots[REGISTRAR_THREADS];
        static int64_t done_count = 0;

        static void *registrar(void *arg) {
            intptr_t idx = (intptr_t)arg;
            PyObject **slot = &scheduler_slots[idx];
            for (int round = 0; round < REGISTRY_ROUNDS; round++) {
                pcc_gc_scheduler_root_register(slot);
                if ((round % 4) == 0) {
                    pcc_thread_safepoint();
                    usleep(5);
                }
                pcc_gc_scheduler_root_unregister(slot);
            }
            __atomic_add_fetch(&done_count, 1, __ATOMIC_RELEASE);
            return 0;
        }

        static void *collector(void *arg) {
            (void)arg;
            while (
                __atomic_load_n(&done_count, __ATOMIC_ACQUIRE)
                < REGISTRAR_THREADS
            ) {
                (void)py_gc_collect();
                pcc_thread_safepoint();
                usleep(5);
            }
            return 0;
        }

        int main(void) {
            if (pcc_threads_enabled() != 1) return 2;

            PccThreadHandle *collector_thread = 0;
            PccThreadHandle *registrars[REGISTRAR_THREADS];
            if (pcc_thread_start(&collector_thread, collector, 0) != 0) {
                return 4;
            }
            for (intptr_t i = 0; i < REGISTRAR_THREADS; i++) {
                registrars[i] = 0;
                if (
                    pcc_thread_start(&registrars[i], registrar, (void *)i)
                    != 0
                ) {
                    return 5;
                }
            }
            for (int i = 0; i < REGISTRAR_THREADS; i++) {
                if (pcc_thread_join(registrars[i], 0) != 0) return 6;
            }
            if (pcc_thread_join(collector_thread, 0) != 0) return 7;
            return 0;
        }
        """).lstrip(), encoding="utf-8")
    build_probe = subprocess.run(
        [
            cc,
            "-O1",
            "-g",
            "-std=c11",
            "-pthread",
            "-fsanitize=thread",
            f"-I{work_runtime / 'include'}",
            f"-I{work_runtime / 'src'}",
            str(src),
            str(runtime_archive),
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if build_probe.returncode != 0:
        stderr = build_probe.stderr.lower()
        assert "sanitize" in stderr or "tsan" in stderr
        return

    env = _tsan_environment()
    run = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=60,
        env=env,
    )
    combined = run.stdout + run.stderr
    assert run.returncode == 0, combined
    assert "data race" not in combined.lower()


# The sanitizer runtime needs the host C library, which only a macOS runtime shares.
@pytest.mark.pcc_gate(platforms=("darwin",), probe="tsan")
def test_pcc_python_runtime_object_graph_threadsanitizer_or_skip(tmp_path):
    cc = os.environ.get("CC", "clang")
    _require_thread_sanitizer_runtime(tmp_path, cc)
    work_runtime, runtime_archive = _build_threaded_runtime(
        tmp_path,
        cc=cc,
        tsan=True,
        pcc_python=True,
    )

    src = tmp_path / "pcc_py_object_graph_tsan_probe.c"
    exe = tmp_path / "pcc_py_object_graph_tsan_probe.out"
    src.write_text(textwrap.dedent(r"""
        #include "py_runtime.h"
        #include "py_internal.h"
        #include <stdint.h>
        #include <stdio.h>
        #include <unistd.h>

        enum {
            THREADS = 2,
            ROUNDS = 32,
            OBJECTS_PER_ROUND = 4
        };

        static int64_t done_count = 0;

        static void *mutator(void *arg) {
            (void)arg;
            for (int round = 0; round < ROUNDS; round++) {
                PyObject *objects[OBJECTS_PER_ROUND];
                for (int i = 0; i < OBJECTS_PER_ROUND; i++) {
                    objects[i] = pcc_gc_alloc(64, PY_TYPE_NONE, 0);
                    if (objects[i] == 0) return (void *)(uintptr_t)1;
                }
                for (int i = 0; i < OBJECTS_PER_ROUND; i++) {
                    pcc_gc_release(objects[i]);
                }
                if ((round % 8) == 0) {
                    pcc_thread_safepoint();
                    usleep(50);
                }
            }
            __atomic_add_fetch(&done_count, 1, __ATOMIC_RELEASE);
            return 0;
        }

        int main(void) {
            if (pcc_threads_enabled() != 1) return 2;

            int64_t before = pcc_gc_telemetry(PCC_GC_COUNTER_ALLOCATIONS);
            PccThreadHandle *threads[THREADS] = {0, 0};
            for (int i = 0; i < THREADS; i++) {
                if (pcc_thread_start(&threads[i], mutator, 0) != 0) return 4 + i;
            }
            while (__atomic_load_n(&done_count, __ATOMIC_ACQUIRE) < THREADS) {
                pcc_thread_safepoint();
                usleep(1000);
            }
            for (int i = 0; i < THREADS; i++) {
                void *result = 0;
                if (pcc_thread_join(threads[i], &result) != 0) return 8 + i;
                if (result != 0) return 12 + i;
            }

            printf("%lld\n", (long long)(pcc_gc_telemetry(PCC_GC_COUNTER_ALLOCATIONS) - before));
            return 0;
        }
        """).lstrip(), encoding="utf-8")
    build_probe = subprocess.run(
        [
            cc,
            "-O1",
            "-g",
            "-std=c11",
            "-pthread",
            "-fsanitize=thread",
            f"-I{work_runtime / 'include'}",
            f"-I{work_runtime / 'src'}",
            str(src),
            str(runtime_archive),
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if build_probe.returncode != 0:
        stderr = build_probe.stderr.lower()
        assert "sanitize" in stderr or "tsan" in stderr
        return

    env = _tsan_environment()
    run = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=90,
        env=env,
    )
    combined = run.stdout + run.stderr
    assert run.returncode == 0, combined
    assert "data race" not in combined.lower()
    # Two threads made 32 rounds of 4 objects, and no count of one was lost.
    assert int(run.stdout) == 2 * 32 * 4
