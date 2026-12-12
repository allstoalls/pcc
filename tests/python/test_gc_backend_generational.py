from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from pathlib import Path
from unittest import mock

import pytest

from tests.runtime_build_cache import (
    cached_pcc_python_runtime,
    cached_threaded_pcc_python_runtime,
)

REPO_ROOT = Path(__file__).absolute().parents[2]
RUNTIME_DIR = REPO_ROOT / "pcc" / "runtime"
STRICT_OBJECT_SLOTS = RUNTIME_DIR / "py" / "freestanding_gc_object_slots.py"
STRICT_COMMON_MARK_CYCLE = (
    RUNTIME_DIR / "py" / "freestanding_gc_common_mark_cycle.py"
)
STRICT_GENERATIONAL_PROMOTION = (
    RUNTIME_DIR / "py" / "freestanding_gc_generational_promotion.py"
)
STRICT_GENERATIONAL_SCHEDULER = (
    RUNTIME_DIR / "py" / "freestanding_gc_generational_scheduler.py"
)
STRICT_RELOCATION_REMAP = (
    RUNTIME_DIR / "py" / "freestanding_gc_relocation_remap.py"
)
STRICT_FORWARDING_RETIREMENT = (
    RUNTIME_DIR / "py" / "freestanding_gc_forwarding_retirement.py"
)
STRICT_RELOCATION_PAYLOAD = (
    RUNTIME_DIR / "py" / "freestanding_gc_relocation_payload.py"
)
STRICT_SWEEP_SLOTS = RUNTIME_DIR / "py" / "freestanding_gc_sweep_slots.py"

_PCC_PY_RUNTIME_BUILD_CACHE: Path | None = None


def _compile_probe(
    tmp_path,
    source: str,
    *,
    runtime_cc: str | None = None,
    runtime_high: str | None = None,
    backend: str | None = None,
    ir_scaffold_mode: str | None = "on",
):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "probe.py"
    exe = tmp_path / "probe.out"
    src.write_text(textwrap.dedent(source).lstrip(), encoding="utf-8")
    env = {}
    if runtime_cc is not None:
        env["PCC_RUNTIME_CC"] = runtime_cc
    if runtime_high is not None:
        env["PCC_RUNTIME_HIGH"] = runtime_high
    with mock.patch.dict(os.environ, env, clear=False):
        compile_python(
            str(src),
            str(exe),
            ir_scaffold_mode=ir_scaffold_mode,
            backend=backend,
        )
    return exe


def _cc() -> str:
    return os.environ.get("CC", "cc")


def _build_runtime(tmp_path: Path) -> Path:
    del tmp_path
    return cached_pcc_python_runtime()


def _build_threaded_runtime(tmp_path: Path) -> Path:
    del tmp_path
    return cached_threaded_pcc_python_runtime()


def _build_pcc_runtime(tmp_path: Path) -> Path:
    global _PCC_PY_RUNTIME_BUILD_CACHE
    if (
        _PCC_PY_RUNTIME_BUILD_CACHE is not None
        and (_PCC_PY_RUNTIME_BUILD_CACHE / "libpy_runtime_pcc_py.a").is_file()
    ):
        return _PCC_PY_RUNTIME_BUILD_CACHE
    _PCC_PY_RUNTIME_BUILD_CACHE = cached_threaded_pcc_python_runtime()
    return _PCC_PY_RUNTIME_BUILD_CACHE


def _run_backend_three(exe):
    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_BACKEND": "3",
            "PCC_GC_MINOR_HEAP_SIZE": "1024",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    return subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )


def test_gc_frame_index_accepts_raw_slot_pointer_keys(tmp_path):
    work_runtime = _build_runtime(tmp_path)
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
    build = subprocess.run(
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


def _assert_generational_budgeted_young_worklist_advances_without_rescan(
    tmp_path,
    runtime_archive: Path,
):
    src = tmp_path / "generational_young_worklist_probe.c"
    exe = tmp_path / "generational_young_worklist_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include <stdio.h>

            int main(void) {
                const int count = 65536;
                if (pcc_gc_set_backend(
                        PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                for (int i = 0; i < count; i++) {
                    PyObject *value = py_list_new(0);
                    if (value == NULL) return 3;
                }

                int steps = 0;
                while (steps <= count && pcc_gc_step(1) != 0) {
                    steps++;
                }
                printf("%d\\n", steps);
                printf("%lld\\n", (long long)pcc_gc_step(1));
                return steps == count ? 0 : 4;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    # The current threaded runtime owns its startup and platform thread
    # entry glue. A host-cc link injects a second crt _start on Linux and
    # omits PCC's thread assembly, so it cannot qualify this collector.
    # Keep the original probe and ten-second bound; use the public owned
    # C path with a source/codegen/configuration-verified runtime instead.
    # Keep the original 30-second compile deadline too. The child is host
    # PCC's owned frontend/linker; its helper rejects external build tools
    # and runtime provisioning, rather than delegating the C input to cc.
    build = subprocess.run(
        [
            sys.executable, "-c",
            "import sys; from pathlib import Path; "
            "from tests.owned_c_execution import compile_owned_c_with_runtime; "
            "compile_owned_c_with_runtime(Path(sys.argv[1]), Path(sys.argv[2]), "
            "runtime_archive=Path(sys.argv[3]))",
            str(src), str(exe), str(runtime_archive),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["65536", "0"]


def _assert_pcc_python_covered_slot_dispatch(py_src: str) -> None:
    covered_body = py_src.split("def _py_obj_visit_covered_slots(", 1)[1].split(
        "def _subtract_known_child_ref(",
        1,
    )[0]
    assert "pcc_gc_visit_object_slots(" in covered_body
    for callback in (
        "_py_obj_visit_update_slot",
        "_py_obj_visit_subtract_slot",
    ):
        assert callback in covered_body
    relocation_payload = STRICT_RELOCATION_PAYLOAD.read_text(encoding="utf-8")
    assert "pcc_gc_visit_object_slots(from_obj, _relocate_count_slot" in (
        relocation_payload
    )
    assert "pcc_gc_visit_object_slots(from_obj, _relocate_from_slot" in (
        relocation_payload
    )
    assert "pcc_gc_visit_object_slots(to_obj, _relocate_to_slot" in (
        relocation_payload
    )


def _strict_trace_body() -> str:
    source = STRICT_COMMON_MARK_CYCLE.read_text(encoding="utf-8")
    return source.split("def pcc_gc_trace_referents(obj)", 1)[1].split(
        "\n@c_abi_export", 1
    )[0]


def _strict_promotion_body() -> str:
    source = STRICT_GENERATIONAL_PROMOTION.read_text(encoding="utf-8")
    return source.split(
        "def pcc_gc_trace_referents_for_promotion_mode", 1
    )[1].split(
        '@c_abi_export("pcc_gc_trace_referents_for_promotion")', 1
    )[0]


def _strict_promotion_drain_body() -> str:
    source = STRICT_GENERATIONAL_PROMOTION.read_text(encoding="utf-8")
    return source.split(
        'def pcc_gc_backend3_drain_promotion_worklist', 1
    )[1].split("\n@c_abi_export", 1)[0]


def _strict_remap_body() -> str:
    source = STRICT_RELOCATION_REMAP.read_text(encoding="utf-8")
    return source.split("def pcc_gc_backend4_remap_referents(obj)", 1)[1].split(
        "\n@c_abi_export", 1
    )[0]


def _assert_backend_three_minor_refill_promotes_tls_exception_root(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_tls_exc_root_probe.c"
    exe = tmp_path / f"{archive_name}_minor_tls_exc_root_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdio.h>

            static int force_refill(PyObject **held, int n) {
                for (int i = 0; i < n; i++) {
                    held[i] = py_str_new("x", 1);
                    if (held[i] == 0) return 0;
                }
                return 1;
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                PyObject *exc = py_exc_new(PY_EXC_RUNTIMEERROR, "tls");
                if (exc == 0) return 3;
                py_tls_exc_set(exc);

                PyObject *held[64] = {0};
                if (!force_refill(held, 64)) return 4;

                PyObject *cur = (PyObject *)py_tls_exc_get();
                if (cur == 0) return 5;
                printf("%d\\n", (py_header(cur)->flags & PY_FLAG_GC_OLD) != 0);
                printf("%d\\n", (py_header(cur)->flags & PY_FLAG_GC_YOUNG) != 0);
                py_incref(cur);
                py_decref(cur);

                py_tls_exc_set(0);
                py_decref(cur);
                for (int i = 0; i < 64; i++) {
                    if (held[i] != 0) py_decref(held[i]);
                }
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link_cmd = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link_cmd.extend(extra_link_args)
    link_cmd.extend(["-o", str(exe)])
    build = subprocess.run(
        link_cmd,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "0"]


def _assert_backend_three_tls_foreign_owner_moves_to_oldified_target(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_tls_cleanup_release_probe.c"
    exe = tmp_path / f"{archive_name}_tls_cleanup_release_probe.out"
    src.write_text(
        textwrap.dedent(r'''
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>

            static PccThreadHandle *contender;
            static PyObject *anchor;
            static int64_t worker_ready;
            static int64_t worker_go;
            static int64_t worker_acquired;
            static int64_t release_calls;
            static int64_t release_joined;

            static void *lock_contender(void *arg) {
                (void)arg;
                __atomic_store_n(&worker_ready, 1, __ATOMIC_RELEASE);
                while (__atomic_load_n(&worker_go, __ATOMIC_ACQUIRE) == 0) {}
                if (pcc_gc_object_is_known(anchor) != 1) {
                    return (void *)(uintptr_t)2;
                }
                __atomic_store_n(&worker_acquired, 1, __ATOMIC_RELEASE);
                return 0;
            }

            static void joining_release(void *foreign_ref) {
                if (foreign_ref != (void *)(uintptr_t)0x1234) return;
                __atomic_add_fetch(&release_calls, 1, __ATOMIC_ACQ_REL);
                __atomic_store_n(&worker_go, 1, __ATOMIC_RELEASE);
                void *result = 0;
                if (
                    pcc_thread_join(contender, &result) == 0
                    && result == 0
                    && __atomic_load_n(
                        &worker_acquired, __ATOMIC_ACQUIRE
                    ) == 1
                ) {
                    __atomic_store_n(
                        &release_joined, 1, __ATOMIC_RELEASE
                    );
                }
            }

            int main(void) {
                if (
                    pcc_refcount_strategy() != PCC_REFCOUNT_STRATEGY_ATOMIC
                ) return 1;
                if (pcc_gc_set_backend(
                        PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                anchor = py_list_new(0);
                if (anchor == 0) return 3;
                if (pcc_thread_start(&contender, lock_contender, 0) != 0) {
                    return 4;
                }
                while (
                    __atomic_load_n(&worker_ready, __ATOMIC_ACQUIRE) == 0
                ) {}

                py_cpy_handle_set_release_fn(joining_release);
                PyObject *handle = py_cpy_handle_new(
                    (void *)(uintptr_t)0x1234
                );
                if (handle == 0) return 5;
                py_tls_exc_set(handle);

                (void)pcc_gc_step(1024);
                PyObject *current = (PyObject *)py_tls_exc_get();
                if (current == 0 || current == handle) return 6;
                if ((py_header(current)->flags & PY_FLAG_GC_OLD) == 0) return 7;
                if (py_cpy_handle_get(current) != (
                        void *)(uintptr_t)0x1234) return 8;
                if (
                    __atomic_load_n(&release_calls, __ATOMIC_ACQUIRE) != 0
                    || __atomic_load_n(&worker_acquired, __ATOMIC_ACQUIRE) != 0
                ) return 9;
                py_tls_exc_set(0);
                py_decref(current);
                if (
                    __atomic_load_n(&release_calls, __ATOMIC_ACQUIRE) != 1
                    || __atomic_load_n(&worker_acquired, __ATOMIC_ACQUIRE) != 1
                    || __atomic_load_n(&release_joined, __ATOMIC_ACQUIRE) != 1
                ) return 10;
                return 0;
            }
            ''').lstrip(),
        encoding="utf-8",
    )
    link_cmd = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link_cmd.extend(extra_link_args)
    link_cmd.extend(["-o", str(exe)])
    build = subprocess.run(
        link_cmd,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr
    result = _run_backend_three(exe)
    assert result.returncode == 0, (
        f"rc={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def _assert_backend_three_extension_traverse_runs_after_graph_unlock(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
    trace_backend: bool = False,
):
    src = tmp_path / f"{archive_name}_extension_traverse_unlock_probe.c"
    exe = tmp_path / f"{archive_name}_extension_traverse_unlock_probe.out"
    source_text = textwrap.dedent(r'''
            #include <Python.h>
            #include <stdint.h>

            typedef struct PccThreadHandle PccThreadHandle;
            int64_t pcc_thread_start(
                PccThreadHandle **out,
                void *(*entry)(void *),
                void *arg
            );
            int64_t pcc_thread_join(PccThreadHandle *thread, void **result);
            int64_t pcc_gc_object_is_known(PyObject *obj);

            typedef struct {
                PyObject *root;
            } ProbeState;

            static PccThreadHandle *contender;
            static PyObject *anchor;
            static int64_t worker_ready;
            static int64_t worker_go;
            static int64_t worker_acquired;
            static int64_t traverse_joined;

            static void *lock_contender(void *arg) {
                (void)arg;
                __atomic_store_n(&worker_ready, 1, __ATOMIC_RELEASE);
                while (__atomic_load_n(&worker_go, __ATOMIC_ACQUIRE) == 0) {
                    /* Poll a safepoint, exactly as pcc-compiled code does.
                     * pcc_stop_the_world() waits for every other live
                     * thread to park and has no timeout, so a bare spin
                     * loop deadlocks the collector before this probe can
                     * observe anything: a tracing cycle's seed step
                     * (pcc_gc_complete_mark_cycle_seed) stops the world,
                     * and the extension traverse under test only runs on
                     * the following step, after the world resumes. */
                    pcc_thread_safepoint();
                }
                if (pcc_gc_object_is_known(anchor) != 1) {
                    return (void *)(uintptr_t)2;
                }
                __atomic_store_n(&worker_acquired, 1, __ATOMIC_RELEASE);
                return 0;
            }

            static void join_contender_once(void) {
                if (
                    __atomic_load_n(&worker_ready, __ATOMIC_ACQUIRE) != 1
                    || __atomic_load_n(
                        &traverse_joined, __ATOMIC_ACQUIRE
                    ) != 0
                ) return;
                __atomic_store_n(&worker_go, 1, __ATOMIC_RELEASE);
                void *result = 0;
                if (
                    pcc_thread_join(contender, &result) == 0
                    && result == 0
                    && __atomic_load_n(
                        &worker_acquired, __ATOMIC_ACQUIRE
                    ) == 1
                ) {
                    __atomic_store_n(
                        &traverse_joined, 1, __ATOMIC_RELEASE
                    );
                }
            }

            static int probe_traverse(
                PyObject *module,
                visitproc visit,
                void *arg
            ) {
                ProbeState *state = (ProbeState *)PyModule_GetState(module);
                join_contender_once();
                if (state == 0) return 0;
                Py_VISIT(state->root);
                return 0;
            }

            static PyModuleDef ProbeModule = {
                PyModuleDef_HEAD_INIT,
                "gc3_extension_unlock_probe",
                0,
                sizeof(ProbeState),
                0,
                0,
                probe_traverse,
                0,
                0,
            };

            int main(void) {
                if (
                    pcc_refcount_strategy() != PCC_REFCOUNT_STRATEGY_ATOMIC
                ) return 1;
                if (pcc_gc_set_backend(
                        PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                anchor = py_list_new(0);
                if (anchor == 0) return 3;
                PyObject *module = PyModule_Create(&ProbeModule);
                if (module == 0) return 4;
                ProbeState *state = (ProbeState *)PyModule_GetState(module);
                if (state == 0) return 5;
                state->root = py_str_new("extension-root", 14);
                if (state->root == 0) return 6;
                if (pcc_thread_start(&contender, lock_contender, 0) != 0) {
                    return 7;
                }
                while (
                    __atomic_load_n(&worker_ready, __ATOMIC_ACQUIRE) == 0
                ) {}

                (void)pcc_gc_step(1024);
                if (
                    __atomic_load_n(&traverse_joined, __ATOMIC_ACQUIRE) != 1
                    || __atomic_load_n(
                        &worker_acquired, __ATOMIC_ACQUIRE
                    ) != 1
                ) return 8;
                return 0;
            }
            ''').lstrip()
    if trace_backend:
        source_text = source_text.replace(
            "PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR",
            "PCC_GC_KIND_INCREMENTAL_TRICOLOR",
        )
    src.write_text(source_text, encoding="utf-8")
    link_cmd = [
        _cc(),
        "-std=c11",
        f"-I{REPO_ROOT / 'utils' / 'fake_libc_include'}",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link_cmd.extend(extra_link_args)
    link_cmd.extend(["-o", str(exe)])
    build = subprocess.run(
        link_cmd,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr
    result = _run_backend_three(exe)
    assert result.returncode == 0, (
        f"rc={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def _assert_final_trace_extension_traverse_runs_after_graph_unlock(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
) -> None:
    """The final-cut extension traverse runs outside the graph lock.

    It runs with the world stopped by the collector -- extension module
    state is raw C memory with no write barrier, so the final scan must not
    race mutators -- but with the graph lock released: the traverse sees a
    zero lock depth and can take and release the lock itself.  (A traverse
    that waited for another runtime thread could never finish there: that
    thread is parked at a safepoint until the world resumes.)
    """
    src = tmp_path / f"{archive_name}_final_extension_unlock_probe.c"
    exe = tmp_path / f"{archive_name}_final_extension_unlock_probe.out"
    src.write_text(
        textwrap.dedent(r"""
            #include "Python.h"
            #include <stdint.h>

            int64_t pcc_py_gc_minor_graph_lock_depth(void);
            void pcc_py_gc_minor_graph_lock(void);
            void pcc_py_gc_minor_graph_unlock(void);
            int64_t pcc_thread_owns_stopped_world(void);

            typedef struct {
                PyObject *root;
            } ProbeState;

            static int64_t traverse_calls;
            static int64_t final_depth = -1;
            static int64_t final_owns_world = -1;
            static int64_t final_relocked;

            static int probe_traverse(
                PyObject *module,
                visitproc visit,
                void *arg
            ) {
                int64_t call = __atomic_add_fetch(
                    &traverse_calls, 1, __ATOMIC_ACQ_REL
                );
                if (call == 2) {
                    final_depth = pcc_py_gc_minor_graph_lock_depth();
                    final_owns_world = pcc_thread_owns_stopped_world();
                    pcc_py_gc_minor_graph_lock();
                    final_relocked = pcc_py_gc_minor_graph_lock_depth();
                    pcc_py_gc_minor_graph_unlock();
                }
                ProbeState *state = (ProbeState *)PyModule_GetState(module);
                if (state == 0) return 0;
                Py_VISIT(state->root);
                return 0;
            }

            static PyModuleDef ProbeModule = {
                PyModuleDef_HEAD_INIT,
                "trace_final_extension_unlock_probe",
                0,
                sizeof(ProbeState),
                0,
                0,
                probe_traverse,
                0,
                0,
            };

            int main(void) {
                if (
                    pcc_refcount_strategy() != PCC_REFCOUNT_STRATEGY_ATOMIC
                ) return 1;
                if (pcc_gc_set_backend(
                        PCC_GC_KIND_INCREMENTAL_TRICOLOR
                    ) != 0) return 2;
                PyObject *module = PyModule_Create(&ProbeModule);
                if (module == 0) return 3;
                ProbeState *state = (ProbeState *)PyModule_GetState(module);
                if (state == 0) return 4;
                state->root = py_str_new("final-extension-root", 20);
                if (state->root == 0) return 5;
                for (int i = 0; i < 8 && traverse_calls < 2; i++) {
                    (void)pcc_gc_step(1024);
                }
                if (traverse_calls < 2) return 6;
                if (final_depth != 0) return 7;
                if (final_owns_world != 1) return 8;
                if (final_relocked != 1) return 9;
                if (pcc_py_gc_minor_graph_lock_depth() != 0) return 10;
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    build = subprocess.run(
        [
            _cc(),
            "-std=c11",
            "-iquote",
            str(REPO_ROOT / "utils" / "fake_libc_include"),
            f"-I{work_runtime / 'include'}",
            f"-I{work_runtime / 'src'}",
            str(src),
            str(work_runtime / archive_name),
            "-pthread",
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    result = subprocess.run(
        [str(exe)], capture_output=True, text=True, timeout=20
    )
    assert result.returncode == 0, (
        f"rc={result.returncode}\nstdout:\n{result.stdout}\nstderr:\n{result.stderr}"
    )


def _assert_backend_three_non_list_slots_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_non_list_slot_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_minor_non_list_slot_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>
            #include <string.h>

            /* Count-free collectors pin what raw stack words name: each
             * probe keeps the child's old address only masked, so the
             * owner's slot is its sole reference while the refill may copy
             * it. */
            #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)

            static void force_refill(void) {
                for (int i = 0; i < 4; i++) {
                    PyObject *filler = py_str_new("filler", 6);
                    if (filler == 0) exit(20 + i);
                    pcc_gc_release(filler);
                }
            }

            static int forwarded_slot_matches(PyObject *child, PyObject *slot) {
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                return forwarded != 0
                    && forwarded != child
                    && slot == forwarded
                    && slot != child
                    && ((((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA) == 0);
            }

            static int check_tuple_slot(void) {
                PyObject *owner = py_tuple_new(1);
                if (owner == 0) return 0;
                (void)pcc_gc_step(1);

                PyObject *child = py_str_new("tuple-child", 11);
                if (child == 0) return 0;
                py_tuple_set_item(owner, 0, child);
                uintptr_t masked = (uintptr_t)child ^ PROBE_MASK;
                child = 0;
                force_refill();
                child = (PyObject *)(masked ^ PROBE_MASK);

                return forwarded_slot_matches(
                    child, ((PyTupleObject *)owner)->items[0]
                );
            }

            static int check_dict_value_slot(void) {
                PyObject *owner = py_dict_new();
                if (owner == 0) return 0;
                (void)pcc_gc_step(1);

                PyObject *child = py_str_new("dict-child", 10);
                if (child == 0) return 0;
                py_dict_set(owner, py_tag_int(7), child);
                uintptr_t masked = (uintptr_t)child ^ PROBE_MASK;
                child = 0;
                force_refill();
                child = (PyObject *)(masked ^ PROBE_MASK);

                PyDictObject *d = (PyDictObject *)owner;
                PyObject *slot = 0;
                for (int64_t i = 0; i < d->entries_used; i++) {
                    if (d->entries[i].key != 0) {
                        slot = d->entries[i].value;
                        break;
                    }
                }
                return forwarded_slot_matches(child, slot);
            }

            static int check_set_key_slot(void) {
                PyObject *owner = py_set_new();
                if (owner == 0) return 0;
                (void)pcc_gc_step(1);

                PyObject *child = py_str_new("set-child", 9);
                if (child == 0) return 0;
                py_set_add(owner, child);
                uintptr_t masked = (uintptr_t)child ^ PROBE_MASK;
                child = 0;
                force_refill();
                child = (PyObject *)(masked ^ PROBE_MASK);

                PySetObject *s = (PySetObject *)owner;
                PyObject *slot = 0;
                for (int64_t i = 0; i < s->capacity; i++) {
                    PyObject *key = s->entries[i].key;
                    if (key != 0 && key != py_set_dummy) {
                        slot = key;
                        break;
                    }
                }
                return forwarded_slot_matches(child, slot);
            }

            static int check_instance_field_slot(void) {
                PyClassObject *cls = (PyClassObject *)pcc_gc_alloc(
                    sizeof(PyClassObject), PY_TYPE_CLASS, 0
                );
                if (cls == 0) return 0;
                memset((char *)cls + sizeof(PyObjectHeader), 0,
                       sizeof(PyClassObject) - sizeof(PyObjectHeader));
                cls->n_fields = 1;

                PyInstanceObject *owner = (PyInstanceObject *)pcc_gc_alloc(
                    sizeof(PyInstanceObject) + 2 * sizeof(PyObject *),
                    PY_TYPE_INSTANCE,
                    0
                );
                if (owner == 0) return 0;
                owner->cls = cls;
                owner->fields[0] = 0;
                owner->fields[1] = 0;
                (void)pcc_gc_step(1);

                PyObject *child = py_str_new("field-child", 11);
                if (child == 0) return 0;
                pcc_gc_store_ptr((PyObject *)owner, &owner->fields[0], child);
                uintptr_t masked = (uintptr_t)child ^ PROBE_MASK;
                child = 0;
                force_refill();
                child = (PyObject *)(masked ^ PROBE_MASK);

                return forwarded_slot_matches(child, owner->fields[0]);
            }

            static int check_valuebox_field_slot(void) {
                PyClassObject *cls = (PyClassObject *)pcc_gc_alloc(
                    sizeof(PyClassObject), PY_TYPE_CLASS, 0
                );
                if (cls == 0) return 0;
                memset((char *)cls + sizeof(PyObjectHeader), 0,
                       sizeof(PyClassObject) - sizeof(PyObjectHeader));
                cls->n_fields = 1;

                PyValueBoxObject *owner = (PyValueBoxObject *)pcc_gc_alloc(
                    sizeof(PyValueBoxObject) + 2 * sizeof(PyObject *),
                    PY_TYPE_VALUEBOX,
                    0
                );
                if (owner == 0) return 0;
                owner->cls = cls;
                owner->fields[0] = 0;
                owner->fields[1] = 0;
                (void)pcc_gc_step(1);

                PyObject *child = py_str_new("valuebox-child", 14);
                if (child == 0) return 0;
                pcc_gc_store_ptr((PyObject *)owner, &owner->fields[0], child);
                uintptr_t masked = (uintptr_t)child ^ PROBE_MASK;
                child = 0;
                force_refill();
                child = (PyObject *)(masked ^ PROBE_MASK);

                return forwarded_slot_matches(child, owner->fields[0]);
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                printf("%d\\n", check_tuple_slot());
                printf("%d\\n", check_dict_value_slot());
                printf("%d\\n", check_set_key_slot());
                printf("%d\\n", check_instance_field_slot());
                printf("%d\\n", check_valuebox_field_slot());
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "1", "1"]


def _assert_backend_three_frame_root_slot_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_frame_root_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_minor_frame_root_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)

            static void force_refill(void) {
                for (int i = 0; i < 6; i++) {
                    PyObject *filler = pcc_gc_alloc(96, PY_TYPE_FLOAT, 0);
                    if (filler == 0) exit(30 + i);
                    pcc_gc_release(filler);
                }
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                int32_t frame_map[1] = {1};
                /* Count-free collectors pin what raw stack words name, a
                 * stack-resident frame included. Keep this registered frame
                 * off the stack (as generator frames are) and the old
                 * address only masked: the frame slot is the child's sole
                 * root while the refill may copy it. */
                PyObject **slots = calloc(1, sizeof(PyObject *));
                if (slots == 0) return 4;
                pcc_gc_store_root(&slots[0], py_str_new("root-child", 10));
                if (slots[0] == 0) return 3;
                uintptr_t masked = (uintptr_t)slots[0] ^ PROBE_MASK;
                pcc_gc_frame_enter(frame_map, slots);
                force_refill();

                PyObject *child = (PyObject *)(masked ^ PROBE_MASK);
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                printf("%d\\n", forwarded != 0 && forwarded != child ? 1 : 0);
                printf("%d\\n", slots[0] == forwarded ? 1 : 0);
                printf("%d\\n", slots[0] != child ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA ? 1 : 0);

                pcc_gc_frame_leave(slots);
                free(slots);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "0"]


def _assert_backend_three_borrowed_frame_root_rewrite_preserves_source_ref(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_borrowed_frame_root_probe.c"
    exe = tmp_path / f"{archive_name}_minor_borrowed_frame_root_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            typedef struct {
                PyObjectHeader h;
                int64_t length;
                int64_t capacity;
                PyObject **items;
            } ProbeListObject;

            #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)

            int main(void) {
                static const int32_t borrowed_frame_map[1] = {-1};
                /* Count-free collectors pin what raw stack words name, a
                 * stack-resident frame included. Keep this registered frame
                 * off the stack (as generator frames are) and the old
                 * address only masked, so the step may copy the child. */
                PyObject **slots = calloc(1, sizeof(PyObject *));
                if (slots == 0) return 4;

                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                slots[0] = py_str_new("borrowed-root", 13);
                if (slots[0] == 0) return 3;
                uintptr_t masked = (uintptr_t)slots[0] ^ PROBE_MASK;
                pcc_gc_frame_enter(borrowed_frame_map, slots);

                (void)pcc_gc_step(1024);

                PyObject *child = (PyObject *)(masked ^ PROBE_MASK);
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                printf("%d\\n", forwarded != 0 && forwarded != child ? 1 : 0);
                printf("%d\\n", slots[0] == forwarded ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)child)->refcount == 1 ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA ? 1 : 0);

                pcc_gc_frame_leave(slots);
                pcc_gc_release(child);
                free(slots);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "0"]


def _assert_backend_three_suspended_generator_frame_slot_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_gen_frame_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_minor_gen_frame_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            static PyObject *dummy_resume(PyObject *gen, PyObject *frame) {
                (void)gen;
                (void)frame;
                py_incref(py_None);
                return py_None;
            }

            static void force_refill(void) {
                for (int i = 0; i < 6; i++) {
                    PyObject *filler = pcc_gc_alloc(96, PY_TYPE_FLOAT, 0);
                    if (filler == 0) exit(30 + i);
                    pcc_gc_release(filler);
                }
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                PyObject *frame = py_list_new(1);
                if (frame == 0) return 3;
                py_list_append(frame, py_None);

                PyObject *gen = py_gen_new((void *)dummy_resume, frame);
                if (gen == 0) return 4;

                PyListObject *frame_list = (PyListObject *)frame;
                PyGenObject *gen_obj = (PyGenObject *)gen;
                pcc_gc_release(frame);

                (void)pcc_gc_step(8);
                printf("%d\\n", gen_obj->frame == (PyObject *)frame_list ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)frame_list)->flags & PY_FLAG_GC_OLD ? 1 : 0);

                /* Count-free collectors pin what raw stack words name: the
                 * old address stays only masked, so the frame's slot is the
                 * child's sole reference while the refill may copy it. */
                py_list_set((PyObject *)frame_list, 0, py_str_new("suspended-child", 15));
                if (frame_list->items[0] == 0 || frame_list->items[0] == py_None) return 5;
                #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)
                uintptr_t masked = (uintptr_t)frame_list->items[0] ^ PROBE_MASK;
                force_refill();

                PyObject *child = (PyObject *)(masked ^ PROBE_MASK);
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                printf("%d\\n", forwarded != 0 && forwarded != child ? 1 : 0);
                printf("%d\\n", frame_list->items[0] == forwarded ? 1 : 0);
                printf("%d\\n", frame_list->items[0] != child ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA ? 1 : 0);

                py_list_set((PyObject *)frame_list, 0, py_None);
                pcc_gc_release(child);
                pcc_gc_release(gen);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "1", "1", "0"]


def _assert_backend_three_continuation_stack_slot_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_continuation_slot_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_minor_continuation_slot_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            static void resume_marker(void) {}

            static void force_refill(void) {
                for (int i = 0; i < 6; i++) {
                    PyObject *filler = pcc_gc_alloc(96, PY_TYPE_FLOAT, 0);
                    if (filler == 0) exit(30 + i);
                    pcc_gc_release(filler);
                }
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                int32_t frame_map[1] = {1};
                PyObject *initial = py_str_new("initial-cont-child", 18);
                if (initial == 0) return 3;
                PyObject *slots[1] = {initial};
                PyObject *cont = py_continuation_new(frame_map, slots, (void *)&resume_marker);
                if (cont == 0) return 4;
                if (py_continuation_mount(cont, 0) != 0) return 5;

                PyContinuationObject *cont_obj = (PyContinuationObject *)cont;
                PyContinuationStackChunk *chunk = cont_obj->stack_chunk;
                if (chunk == 0 || chunk->slots == 0 || chunk->slot_count != 1) return 6;
                pcc_gc_release(initial);

                (void)pcc_gc_step(8);
                printf("%d\\n", ((PyObjectHeader *)cont)->flags & PY_FLAG_GC_OLD ? 1 : 0);

                /* Count-free collectors pin what raw stack words name: the
                 * old address stays only masked, so the heap chunk's slot is
                 * the child's sole reference while the refill may copy it. */
                if (py_continuation_set_slot(cont, 0, py_str_new("continuation-child", 18)) != 0) {
                    return 8;
                }
                if (chunk->slots[0] == 0) return 7;
                #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)
                uintptr_t masked = (uintptr_t)chunk->slots[0] ^ PROBE_MASK;
                force_refill();

                PyObject *child = (PyObject *)(masked ^ PROBE_MASK);
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                printf("%d\\n", forwarded != 0 && forwarded != child ? 1 : 0);
                printf("%d\\n", chunk->slots[0] == forwarded ? 1 : 0);
                printf("%d\\n", chunk->slots[0] != child ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA ? 1 : 0);

                py_continuation_set_slot(cont, 0, py_None);
                pcc_gc_release(child);
                pcc_gc_release(cont);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "1", "0"]


def _assert_backend_three_generator_coroutine_state_slot_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_gen_coro_state_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_minor_gen_coro_state_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            typedef struct {
                PyObjectHeader h;
                const char *name;
                PyNativeFuncEntry entry;
                PyObject *captures;
                PyObject *args;
                PyObject *result;
                int32_t closed;
                int32_t done;
            } ProbeCoroutineObject;

            static void force_refill(void) {
                for (int i = 0; i < 6; i++) {
                    PyObject *filler = pcc_gc_alloc(96, PY_TYPE_FLOAT, 0);
                    if (filler == 0) exit(30 + i);
                    pcc_gc_release(filler);
                }
            }

            static PyObject *dummy_gen_resume(PyObject *gen, PyObject *frame) {
                (void)gen;
                (void)frame;
                py_incref(py_None);
                return py_None;
            }

            static PyObject *coro_entry(PyObject *captures, PyObject *args) {
                (void)captures;
                (void)args;
                return py_str_new("coro-result", 11);
            }

            static int forwarded_slot_matches(PyObject *child, PyObject *slot) {
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                return forwarded != 0
                    && forwarded != child
                    && slot == forwarded
                    && slot != child
                    && ((((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA) == 0);
            }

            /* Count-free collectors pin what raw stack words name: each
             * probe keeps the child's old address only masked, so the
             * object's slot is its sole reference while the refill may
             * copy it. */
            #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)

            static int check_generator_send_slot(void) {
                PyObject *frame = py_list_new(0);
                if (frame == 0) return 0;
                PyObject *gen = py_gen_new((void *)dummy_gen_resume, frame);
                if (gen == 0) return 0;
                pcc_gc_release(frame);

                (void)pcc_gc_step(8);
                if ((((PyObjectHeader *)gen)->flags & PY_FLAG_GC_OLD) == 0) {
                    return 0;
                }

                PyObject *child = py_str_new("gen-send", 8);
                if (child == 0) return 0;
                py_gen_set_state(gen, 1);
                PyObject *result = py_gen_send(gen, child);
                if (result == 0) return 0;
                pcc_gc_release(result);
                uintptr_t masked = (uintptr_t)child ^ PROBE_MASK;
                child = 0;
                result = 0;
                force_refill();

                child = (PyObject *)(masked ^ PROBE_MASK);
                PyGenObject *g = (PyGenObject *)gen;
                int ok = forwarded_slot_matches(child, g->send_value);
                pcc_gc_release(child);
                pcc_gc_release(gen);
                return ok;
            }

            static int check_coroutine_result_slot(void) {
                PyObject *coro = py_coroutine_new_native(
                    "probe", (void *)coro_entry, 0, 0
                );
                if (coro == 0) return 0;

                (void)pcc_gc_step(8);
                if ((((PyObjectHeader *)coro)->flags & PY_FLAG_GC_OLD) == 0) {
                    return 0;
                }

                PyObject *result = py_coroutine_run(coro);
                if (result == 0) return 0;
                PyObject *child = result;
                py_incref(child);
                pcc_gc_release(result);
                uintptr_t masked = (uintptr_t)child ^ PROBE_MASK;
                child = 0;
                result = 0;
                force_refill();

                child = (PyObject *)(masked ^ PROBE_MASK);
                ProbeCoroutineObject *c = (ProbeCoroutineObject *)coro;
                int ok = forwarded_slot_matches(child, c->result);
                pcc_gc_release(child);
                pcc_gc_release(coro);
                return ok;
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                printf("%d\\n", check_generator_send_slot());
                printf("%d\\n", check_coroutine_result_slot());
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1"]


def _assert_backend_three_task_state_slot_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_task_state_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_minor_task_state_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            static void force_refill(void) {
                for (int i = 0; i < 6; i++) {
                    PyObject *filler = pcc_gc_alloc(96, PY_TYPE_FLOAT, 0);
                    if (filler == 0) exit(30 + i);
                    pcc_gc_release(filler);
                }
            }

            static int forwarded_slot_matches(PyObject *child, PyObject *slot) {
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                return forwarded != 0
                    && forwarded != child
                    && slot == forwarded
                    && slot != child
                    && ((((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA) == 0);
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                PyObject *coro = py_coroutine_new_native("task-coro", 0, 0, 0);
                if (coro == 0) return 3;
                PyObject *task = py_task_new(coro);
                if (task == 0) return 4;
                pcc_gc_release(coro);

                (void)pcc_gc_step(8);
                if ((((PyObjectHeader *)task)->flags & PY_FLAG_GC_OLD) == 0) {
                    return 5;
                }

                /* Count-free collectors pin what raw stack words name: the
                 * old addresses stay only masked, so the task's slots are the
                 * children's sole references while the refill may copy them. */
                #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)
                PyTaskObject *t = (PyTaskObject *)task;
                py_task_set_result(task, py_str_new("task-result", 11));
                py_task_set_waiter(task, py_str_new("task-waiter", 11));
                if (t->result == 0 || t->waiter == 0) return 6;
                if (
                    ((((PyObjectHeader *)t->result)->flags & PY_FLAG_GC_YOUNG) == 0)
                    || ((((PyObjectHeader *)t->waiter)->flags & PY_FLAG_GC_YOUNG) == 0)
                ) {
                    return 7;
                }
                uintptr_t result_masked = (uintptr_t)t->result ^ PROBE_MASK;
                uintptr_t waiter_masked = (uintptr_t)t->waiter ^ PROBE_MASK;
                if ((((PyObjectHeader *)task)->flags & PY_FLAG_GC_REMEMBERED) == 0) {
                    return 8;
                }

                force_refill();

                PyObject *result = (PyObject *)(result_masked ^ PROBE_MASK);
                PyObject *waiter = (PyObject *)(waiter_masked ^ PROBE_MASK);
                printf("%d\\n", forwarded_slot_matches(result, t->result));
                printf("%d\\n", forwarded_slot_matches(waiter, t->waiter));

                py_task_set_result(task, py_None);
                py_task_set_waiter(task, 0);
                pcc_gc_release(result);
                pcc_gc_release(waiter);
                pcc_gc_release(task);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "512",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1"]


def _assert_backend_three_scheduler_root_slot_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_scheduler_root_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_minor_scheduler_root_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            static void force_refill(void) {
                for (int i = 0; i < 6; i++) {
                    PyObject *filler = pcc_gc_alloc(96, PY_TYPE_FLOAT, 0);
                    if (filler == 0) exit(30 + i);
                    pcc_gc_release(filler);
                }
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                /* Count-free collectors pin what raw stack words name, a
                 * stack-resident root slot included. Keep the registered
                 * slot off the stack and the old address only masked, so
                 * the refill may copy the child. */
                PyObject **slot = calloc(1, sizeof(PyObject *));
                if (slot == 0) return 4;
                pcc_gc_scheduler_root_register(slot);

                pcc_gc_store_root(slot, py_str_new("scheduler-root", 14));
                if (*slot == 0) return 3;
                #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)
                uintptr_t masked = (uintptr_t)*slot ^ PROBE_MASK;
                force_refill();

                PyObject *child = (PyObject *)(masked ^ PROBE_MASK);
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                printf("%d\\n", forwarded != 0 && forwarded != child ? 1 : 0);
                printf("%d\\n", *slot == forwarded ? 1 : 0);
                printf("%d\\n", *slot != child ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA ? 1 : 0);

                pcc_gc_scheduler_root_unregister(slot);
                pcc_gc_store_root(slot, 0);
                pcc_gc_release(child);
                free(slot);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "0"]


def _assert_backend_three_scheduler_queue_entry_slot_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_scheduler_queue_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_minor_scheduler_queue_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            static void force_refill(void) {
                for (int i = 0; i < 6; i++) {
                    PyObject *filler = pcc_gc_alloc(96, PY_TYPE_FLOAT, 0);
                    if (filler == 0) exit(30 + i);
                    pcc_gc_release(filler);
                }
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                PccGcSchedulerQueue *queue = pcc_gc_scheduler_queue_new();
                if (queue == 0) return 3;

                /* Count-free collectors pin what raw stack words name: the
                 * old address stays only masked, so the queue entry is the
                 * child's sole reference while the refill may copy it. */
                #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)
                uintptr_t masked = 0;
                {
                    PyObject *queued = py_str_new("queued-task", 11);
                    if (queued == 0) return 4;
                    masked = (uintptr_t)queued ^ PROBE_MASK;
                    if (pcc_gc_scheduler_queue_push(queue, queued) != 0) return 5;
                    queued = 0;
                }
                printf("%d\\n", pcc_gc_scheduler_queue_len(queue) == 1 ? 1 : 0);

                force_refill();

                PyObject *child = (PyObject *)(masked ^ PROBE_MASK);
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                printf("%d\\n", forwarded != 0 && forwarded != child ? 1 : 0);

                PyObject *out = 0;
                pcc_gc_scheduler_root_register(&out);
                printf("%d\\n", pcc_gc_scheduler_queue_pop_into(queue, &out) == 1 ? 1 : 0);
                printf("%d\\n", out == forwarded ? 1 : 0);
                printf("%d\\n", pcc_gc_scheduler_queue_len(queue) == 0 ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA ? 0 : 1);

                pcc_gc_scheduler_root_unregister(&out);
                pcc_gc_store_root(&out, 0);
                pcc_gc_scheduler_queue_free(queue);
                pcc_gc_release(child);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "1", "1", "1"]


def _assert_backend_three_class_metadata_slots_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_class_metadata_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_minor_class_metadata_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            static void force_refill(void) {
                for (int i = 0; i < 6; i++) {
                    PyObject *filler = pcc_gc_alloc(96, PY_TYPE_FLOAT, 0);
                    if (filler == 0) exit(30 + i);
                    pcc_gc_release(filler);
                }
            }

            static int forwarded_slot_matches(PyObject *child, PyObject *slot) {
                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                return forwarded != 0
                    && forwarded != child
                    && slot == forwarded
                    && slot != child
                    && ((((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA) == 0);
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                PyClassObject *cls = py_class_new("C", 0, 0, 0, 0);
                if (cls == 0) return 3;
                (void)pcc_gc_step(1);

                /* Count-free collectors pin what raw stack words name: the
                 * old addresses stay only masked, so the class's slots are
                 * the children's sole references while the refill may copy
                 * them. */
                #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)
                PyObject *method_child = py_str_new("method-child", 12);
                PyObject *del_child = py_str_new("del-child", 9);
                if (method_child == 0 || del_child == 0) return 4;

                py_class_add_method(cls, "m", method_child);
                py_class_add_method(cls, "__del__", del_child);
                PyObject *cached_before = py_class_lookup(cls, "m");
                if (cached_before != method_child) return 5;
                uintptr_t method_masked = (uintptr_t)method_child ^ PROBE_MASK;
                uintptr_t del_masked = (uintptr_t)del_child ^ PROBE_MASK;
                method_child = 0;
                del_child = 0;
                cached_before = 0;
                force_refill();
                method_child = (PyObject *)(method_masked ^ PROBE_MASK);
                del_child = (PyObject *)(del_masked ^ PROBE_MASK);
                PyObject *cached_after = py_class_lookup(cls, "m");

                printf("%d\\n", cls->n_methods == 2 ? 1 : 0);
                printf("%d\\n", forwarded_slot_matches(method_child, cls->methods[0].func));
                printf("%d\\n", forwarded_slot_matches(del_child, cls->methods[1].func));
                printf("%d\\n", forwarded_slot_matches(del_child, cls->del_method));
                printf("%d\\n", forwarded_slot_matches(method_child, cached_after));
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "1", "1"]


def _assert_backend_three_forwarded_minor_source_cleanup(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_forwarded_minor_cleanup_probe.c"
    exe = tmp_path / f"{archive_name}_forwarded_minor_cleanup_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            typedef struct {
                PyObjectHeader h;
                int64_t length;
                int64_t capacity;
                PyObject **items;
            } ProbeListObject;

            static void force_refill(void) {
                for (int i = 0; i < 4; i++) {
                    PyObject *filler = pcc_gc_alloc(64, PY_TYPE_INT, 0);
                    if (filler == 0) exit(20 + i);
                    pcc_gc_release(filler);
                }
            }

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                ProbeListObject *owner = (ProbeListObject *)pcc_gc_alloc(
                    40, PY_TYPE_LIST, 0
                );
                if (owner == 0) return 3;
                owner->length = 1;
                owner->capacity = 1;
                owner->items = (PyObject **)calloc(1, sizeof(PyObject *));
                if (owner->items == 0) return 4;
                pcc_gc_pin((PyObject *)owner);

                (void)pcc_gc_step(1);
                PyObject *child = pcc_gc_alloc(64, PY_TYPE_INT, 0);
                if (child == 0) return 5;
                pcc_gc_store_ptr((PyObject *)owner, &owner->items[0], child);
                /* Count-free collectors pin what raw stack words name: the
                 * old address stays only masked, so the owner's slot is the
                 * child's sole reference while the refill may copy it. */
                #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)
                uintptr_t masked = (uintptr_t)child ^ PROBE_MASK;
                child = 0;

                force_refill();
                child = (PyObject *)(masked ^ PROBE_MASK);

                PyObject *forwarded = pcc_gc_note_relocation_read(child);
                printf("%d\\n", forwarded != 0 && forwarded != child ? 1 : 0);
                printf("%d\\n", owner->items[0] == forwarded ? 1 : 0);

                PyObject *replacement = pcc_gc_alloc(256, PY_TYPE_INT, 0);
                if (replacement == 0) return 6;
                int64_t replace_rc = pcc_gc_install_forwarding(child, replacement);
                printf("%d\\n", replace_rc != 0 ? 1 : 0);
                printf("%d\\n", pcc_gc_note_relocation_read(child) == forwarded ? 1 : 0);
                printf(
                    "%d\\n",
                    pcc_gc_load_ptr((PyObject *)owner, &owner->items[0]) == forwarded
                        ? 1
                        : 0
                );

                pcc_gc_store_ptr((PyObject *)owner, &owner->items[0], 0);
                pcc_gc_unpin((PyObject *)owner);
                pcc_gc_release(child);
                pcc_gc_release(replacement);
                pcc_gc_release((PyObject *)owner);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "1", "1"]


def _assert_backend_three_cross_domain_remembered_slot_rewrite(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_cross_domain_remembered_probe.c"
    exe = tmp_path / f"{archive_name}_cross_domain_remembered_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            typedef struct {
                PyObjectHeader h;
                int64_t length;
                int64_t capacity;
                PyObject **items;
            } ProbeListObject;

            typedef struct {
                PyObject *child;
                int64_t tid;
            } WorkerResult;

            static void force_refill(void) {
                for (int i = 0; i < 4; i++) {
                    PyObject *filler = pcc_gc_alloc(64, PY_TYPE_INT, 0);
                    if (filler == 0) exit(20 + i);
                    pcc_gc_release(filler);
                }
            }

            static void *alloc_child_in_worker(void *arg) {
                WorkerResult *result = (WorkerResult *)arg;
                result->tid = pcc_current_thread_id();
                result->child = pcc_gc_alloc(64, PY_TYPE_INT, 0);
                return result->child == 0 ? (void *)(uintptr_t)1 : 0;
            }

            int main(void) {
                if (pcc_threads_enabled() != 1) return 2;
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 3;
                }
                int64_t main_tid = pcc_current_thread_id();
                pcc_gc_telemetry_reset();

                ProbeListObject *owner = (ProbeListObject *)pcc_gc_alloc(
                    40, PY_TYPE_LIST, 0
                );
                if (owner == 0) return 4;
                owner->length = 1;
                owner->capacity = 1;
                owner->items = (PyObject **)calloc(1, sizeof(PyObject *));
                if (owner->items == 0) return 5;
                pcc_gc_pin((PyObject *)owner);
                (void)pcc_gc_step(1);

                WorkerResult worker = {0, 0};
                PccThreadHandle *thread = 0;
                void *thread_result = 0;
                if (pcc_thread_start(&thread, alloc_child_in_worker, &worker) != 0) {
                    return 6;
                }
                if (pcc_thread_join(thread, &thread_result) != 0) return 7;
                if (thread_result != 0 || worker.child == 0) return 8;
                printf("%d\\n", worker.tid != main_tid ? 1 : 0);

                int32_t child_flags = py_header(worker.child)->flags;
                printf(
                    "%d\\n",
                    (child_flags & PY_FLAG_GC_YOUNG) != 0
                        && (child_flags & PY_FLAG_GC_MINOR_ARENA) != 0
                        ? 1
                        : 0
                );

                pcc_gc_store_ptr((PyObject *)owner, &owner->items[0], worker.child);
                printf(
                    "%d\\n",
                    (py_header((PyObject *)owner)->flags & PY_FLAG_GC_REMEMBERED) != 0
                        ? 1
                        : 0
                );

                printf("%d\\n", pcc_gc_step(64) > 0 ? 1 : 0);
                force_refill();

                PyObject *forwarded = pcc_gc_note_relocation_read(worker.child);
                printf("%d\\n", forwarded != 0 && forwarded != worker.child ? 1 : 0);
                printf("%d\\n", owner->items[0] == forwarded ? 1 : 0);
                printf(
                    "%d\\n",
                    (
                        (py_header(forwarded)->flags & PY_FLAG_GC_OLD) != 0
                        && (py_header(forwarded)->flags & PY_FLAG_GC_MINOR_ARENA) == 0
                    ) ? 1 : 0
                );

                PyObject *replacement = pcc_gc_alloc(256, PY_TYPE_INT, 0);
                if (replacement == 0) return 9;
                printf(
                    "%d\\n",
                    pcc_gc_install_forwarding(worker.child, replacement) != 0 ? 1 : 0
                );
                printf(
                    "%d\\n",
                    pcc_gc_load_ptr((PyObject *)owner, &owner->items[0]) == forwarded
                        ? 1
                        : 0
                );

                pcc_gc_store_ptr((PyObject *)owner, &owner->items[0], 0);
                pcc_gc_unpin((PyObject *)owner);
                pcc_gc_release(worker.child);
                pcc_gc_release(replacement);
                pcc_gc_release((PyObject *)owner);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link.extend(extra_link_args)
    link.extend(["-pthread", "-o", str(exe)])
    build = subprocess.run(
        link,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == [
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
        "1",
    ]


def _assert_backend_three_young_owner_promotion_rewrites_list_referent(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_young_owner_slot_rewrite_probe.c"
    exe = tmp_path / f"{archive_name}_young_owner_slot_rewrite_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)

            int main(void) {
                static const int32_t frame_map[1] = {1};
                /* Count-free collectors pin what raw stack words name, a
                 * stack-resident frame included. Keep this registered frame
                 * off the stack (as generator frames are) and the child's
                 * old address only masked, so the step may copy it. */
                PyObject **roots = calloc(1, sizeof(PyObject *));
                if (roots == 0) return 5;

                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                PyObject *owner = py_list_new(1);
                if (owner == 0) return 3;
                pcc_gc_store_root(&roots[0], py_str_new("args", 4));
                if (roots[0] == 0) return 4;
                uintptr_t masked = (uintptr_t)roots[0] ^ PROBE_MASK;

                py_list_append(owner, roots[0]);
                pcc_gc_frame_enter(frame_map, roots);

                (void)pcc_gc_step(1024);

                PyObject *child = (PyObject *)(masked ^ PROBE_MASK);
                PyListObject *list = (PyListObject *)owner;
                PyObject *forwarded = pcc_gc_note_relocation_read(child);

                printf("%d\\n", forwarded != 0 && forwarded != child ? 1 : 0);
                printf("%d\\n", roots[0] == forwarded ? 1 : 0);
                printf("%d\\n", list->items[0] == forwarded ? 1 : 0);
                printf("%d\\n", pcc_gc_load_ptr(owner, &list->items[0]) == forwarded ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_OLD ? 1 : 0);
                printf("%d\\n", ((PyObjectHeader *)forwarded)->flags & PY_FLAG_GC_MINOR_ARENA ? 1 : 0);

                pcc_gc_frame_leave(roots);
                pcc_gc_store_root(&roots[0], 0);
                pcc_gc_release(child);
                pcc_gc_release(owner);
                free(roots);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link_cmd = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link_cmd.extend(extra_link_args)
    link_cmd.extend(["-o", str(exe)])
    build = subprocess.run(
        link_cmd,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "1", "1", "0"]


def _assert_backend_three_forwarded_source_release_consumes_source_ref(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / "forwarded_source_release_probe.c"
    exe = tmp_path / "forwarded_source_release_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>

            int main(void) {
                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                PyObject *source = py_str_new("x", 1);
                if (source == 0) return 3;

                (void)pcc_gc_step(1024);
                PyObject *target = pcc_gc_note_relocation_read(source);
                if (target == 0 || target == source) return 4;

                py_incref(target);
                printf("%lld\\n", (long long)pcc_gc_backend4_forwarding_entries());
                pcc_gc_release(source);
                printf("%lld\\n", (long long)pcc_gc_backend4_forwarding_entries());
                printf("%lld\\n", (long long)((PyObjectHeader *)target)->refcount);
                pcc_gc_release(target);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    build = subprocess.run(
        [
            _cc(),
            "-std=c11",
            f"-I{work_runtime / 'include'}",
            f"-I{work_runtime / 'src'}",
            str(src),
            str(work_runtime / archive_name),
        ]
        + list(extra_link_args or [])
        + [
            "-o",
            str(exe),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    result = _run_backend_three(exe)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "0", "1"]


def _assert_backend_three_oldified_tuple_retains_old_child(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_oldified_tuple_child_ref_probe.c"
    exe = tmp_path / f"{archive_name}_oldified_tuple_child_ref_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>
            #include <stdlib.h>

            #define PROBE_MASK ((uintptr_t)0x5a5a5a5a5a5a5a5aULL)

            int main(void) {
                static const int32_t frame_map[1] = {1};
                /* Count-free collectors pin what raw stack words name, a
                 * stack-resident frame included. Keep this registered frame
                 * off the stack (as generator frames are) and the child's
                 * old address only masked, so the step may copy it. */
                PyObject **roots = calloc(1, sizeof(PyObject *));
                if (roots == 0) return 6;

                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                pcc_gc_store_root(&roots[0], py_str_new("x", 1));
                if (roots[0] == 0) return 3;
                uintptr_t masked = (uintptr_t)roots[0] ^ PROBE_MASK;
                pcc_gc_frame_enter(frame_map, roots);
                (void)pcc_gc_step(1024);

                PyObject *child_old = roots[0];
                if (child_old == 0 || (uintptr_t)child_old == (masked ^ PROBE_MASK)) return 4;

                PyObject *owner = py_tuple_new(1);
                if (owner == 0) return 5;
                py_tuple_set_item(owner, 0, child_old);

                pcc_gc_frame_leave(roots);
                pcc_gc_store_root(&roots[0], 0);
                pcc_gc_store_root(&roots[0], owner);
                pcc_gc_release(owner);
                pcc_gc_frame_enter(frame_map, roots);
                (void)pcc_gc_step(1024);

                PyObject *owner_old = roots[0];
                PyObject *slot = ((PyTupleObject *)owner_old)->items[0];
                int64_t known = pcc_gc_object_is_known(slot);
                printf("%lld\\n", (long long)known);
                if (known == 0) return 0;

                PyObject *item = py_tuple_get(owner_old, 0);
                printf("%d\\n", item == slot ? 1 : 0);
                printf("%d\\n", py_header(item)->type_tag == PY_TYPE_STR ? 1 : 0);
                printf("%lld\\n", (long long)py_str_byte_len(item));
                pcc_gc_release(item);

                pcc_gc_frame_leave(roots);
                pcc_gc_store_root(&roots[0], 0);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link_cmd = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link_cmd.extend(extra_link_args)
    link_cmd.extend(["-o", str(exe)])
    build = subprocess.run(
        link_cmd,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "1", "1", "1"]


def _assert_backend_three_minor_arena_tuple_cycle_promotes_in_place(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_minor_tuple_cycle_promotion_probe.c"
    exe = tmp_path / f"{archive_name}_minor_tuple_cycle_promotion_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>

            int main(void) {
                static const int32_t frame_map[1] = {1};
                PyObject *roots[1] = {0};

                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                PyObject *a = py_tuple_new(1);
                PyObject *b = py_tuple_new(1);
                if (a == 0 || b == 0) return 3;
                py_tuple_set_item(a, 0, b);
                py_tuple_set_item(b, 0, a);

                pcc_gc_store_root(&roots[0], a);
                pcc_gc_release(a);
                pcc_gc_release(b);
                pcc_gc_frame_enter(frame_map, roots);

                (void)pcc_gc_step(1024);

                PyObject *root = pcc_gc_load_ptr(0, &roots[0]);
                PyObject *child = ((PyTupleObject *)root)->items[0];
                printf("%d\\n", (py_header(root)->flags & PY_FLAG_GC_OLD) != 0);
                printf("%d\\n", (py_header(root)->flags & PY_FLAG_GC_YOUNG) != 0);
                printf("%d\\n", (py_header(child)->flags & PY_FLAG_GC_OLD) != 0);
                printf("%d\\n", (py_header(child)->flags & PY_FLAG_GC_YOUNG) != 0);
                printf("%d\\n", ((PyTupleObject *)child)->items[0] == root);

                pcc_gc_frame_leave(roots);
                pcc_gc_store_root(&roots[0], 0);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link_cmd = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link_cmd.extend(extra_link_args)
    link_cmd.extend(["-o", str(exe)])
    build = subprocess.run(
        link_cmd,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "256",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["1", "0", "1", "0", "1"]


def _assert_backend_three_string_loop_owned_root_cleanup(
    tmp_path: Path,
    work_runtime: Path,
    archive_name: str,
    *,
    extra_link_args: list[str] | None = None,
):
    src = tmp_path / f"{archive_name}_string_loop_owned_root_cleanup_probe.c"
    exe = tmp_path / f"{archive_name}_string_loop_owned_root_cleanup_probe.out"
    src.write_text(
        textwrap.dedent("""
            #include "py_runtime.h"
            #include "py_internal.h"
            #include <stdint.h>
            #include <stdio.h>

            int main(void) {
                static const int32_t frame_map[1] = {1};
                PyObject *raw_slot = 0;
                int raw_owned = 0;

                if (pcc_gc_set_backend(PCC_GC_KIND_GENERATIONAL_MINOR_MAJOR) != 0) {
                    return 2;
                }
                pcc_gc_telemetry_reset();

                PyObject *parts = py_tuple_new(32);
                PyObject *cooked = py_list_new(0);
                if (parts == 0 || cooked == 0) return 3;

                for (int64_t i = 0; i < 32; i++) {
                    PyObject *pair = py_tuple_new(2);
                    PyObject *text = py_str_new("piece", 5);
                    if (pair == 0 || text == 0) return 4;
                    py_tuple_set_item(pair, 0, text);
                    py_tuple_set_item(pair, 1, py_True);
                    py_tuple_set_item(parts, i, pair);
                    pcc_gc_release(text);
                    pcc_gc_release(pair);
                }

                pcc_gc_frame_enter(frame_map, &raw_slot);
                for (int64_t i = 0; i < 32; i++) {
                    PyObject *pair = py_tuple_get(parts, i);
                    PyObject *raw_new = py_tuple_get(pair, 0);
                    pcc_gc_release(pair);

                    if (raw_owned) {
                        PyObject *current = pcc_gc_load_ptr(0, &raw_slot);
                        pcc_gc_release(current);
                    }
                    raw_slot = raw_new;
                    raw_owned = 1;

                    (void)pcc_gc_step(1024);
                    PyObject *item = pcc_gc_load_ptr(0, &raw_slot);
                    py_list_append(cooked, item);
                }

                if (raw_owned) {
                    PyObject *current = pcc_gc_load_ptr(0, &raw_slot);
                    pcc_gc_release(current);
                    raw_slot = 0;
                    raw_owned = 0;
                }
                pcc_gc_frame_leave(&raw_slot);

                printf("%lld\\n", (long long)py_list_len(cooked));
                pcc_gc_release(cooked);
                pcc_gc_release(parts);
                return 0;
            }
            """).lstrip(),
        encoding="utf-8",
    )
    link_cmd = [
        _cc(),
        "-std=c11",
        f"-I{work_runtime / 'include'}",
        f"-I{work_runtime / 'src'}",
        str(src),
        str(work_runtime / archive_name),
    ]
    if extra_link_args:
        link_cmd.extend(extra_link_args)
    link_cmd.extend(["-o", str(exe)])
    build = subprocess.run(
        link_cmd,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert build.returncode == 0, build.stderr

    env = os.environ.copy()
    env.update(
        {
            "PCC_GC_MINOR_HEAP_SIZE": "512",
            "PCC_GC_MINOR_ALLOC_MAX": "128",
        }
    )
    result = subprocess.run(
        [str(exe)],
        capture_output=True,
        text=True,
        timeout=20,
        env=env,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip().splitlines() == ["32"]
