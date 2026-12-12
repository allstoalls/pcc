"""Generator frame takes transfer one counted owner before resume or cleanup."""

import ast
import os
from pathlib import Path
import sys

import pytest

from tests.owned_runtime_c_fixture import link_c_harness
from tests.python.process_timeout import run_process_group_timeout


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime"


def _function(module, name):
    source = (RUNTIME / "py" / module).read_text()
    node = next(node for node in ast.parse(source).body
                if isinstance(node, ast.FunctionDef) and node.name == name)
    return node, ast.get_source_segment(source, node)


def test_inline_take_moves_its_slot_without_a_poll_and_does_not_enlarge_getters():
    _, take = _function("py_gen.py", "py_gen_frame_take")
    assert take.index("value = load_ptr(slot, 0)") < take.index("store_ptr(slot, 0, null())")
    assert "@pcc_gc" not in take and "pcc_thread_safepoint(" not in take

    getter, text = _function("py_list.py", "_list_get_owned_rooted")
    assert [arg.arg for arg in getter.args.args] == ["lst", "i", "raising"]
    assert "stack_alloc(128)" not in text
    setter, text = _function("py_list.py", "_list_set_item_transaction")
    assert [arg.arg for arg in setter.args.args] == ["lst", "i", "item"]
    assert text.count("stack_alloc(128)") == 1


SHAPES = r'''
#include "py_internal.h"
#include <stdio.h>
extern char *pcc_platform_getenv(const char *);
extern int32_t pcc_log_init_state;
extern int32_t pcc_diagnostics_runtime_log_fast_state;
extern int32_t pcc_gc_refcount_provenance_probe;
static int foreign_token;
static void foreign_release(void *value) { (void)value; }
int main(void) {
    PyObject *roots[4] = {NULL, NULL, NULL, NULL};
    int32_t map[1] = {4};
    pcc_gc_frame_enter(map, roots);
    roots[0] = py_gen_frame_new(4);
    roots[1] = py_list_new(0);
    if (!roots[0] || !roots[1]) return 1;
    py_gen_frame_set(roots[0], 0, NULL);
    if (py_gen_frame_take(roots[0], 0) != NULL) return 2;
    roots[2] = py_int_from_i64(42);
    py_gen_frame_set(roots[0], 0, roots[2]);
    pcc_gc_store_root(&roots[2], NULL);
    roots[2] = py_gen_frame_take(roots[0], 0);
    int overflow = 0;
    if (py_int_to_i64(roots[2], &overflow) != 42 || overflow) return 3;
    pcc_gc_store_root(&roots[2], NULL);
    if (py_gen_frame_get(roots[0], 0) != NULL) return 4;
    py_gen_frame_set(roots[0], 0, roots[1]);
    roots[2] = py_gen_frame_take(roots[0], 0);
    if (roots[2] != roots[1] || py_gen_frame_get(roots[0], 0) != NULL) return 5;
    if (py_header(roots[2])->flags & PY_FLAG_GC_PINNED) return 6;
    pcc_gc_store_root(&roots[2], NULL);
    pcc_gc_pin(roots[1]);
    int prior_pin = py_header(roots[1])->flags & PY_FLAG_GC_PINNED;
    py_gen_frame_set(roots[0], 0, roots[1]);
    roots[2] = py_gen_frame_take(roots[0], 0);
    if (roots[2] != roots[1] || (py_header(roots[2])->flags & PY_FLAG_GC_PINNED) != prior_pin) return 7;
    pcc_gc_unpin(roots[2]);
    pcc_gc_store_root(&roots[2], NULL);
    py_gen_frame_set(roots[0], 3, roots[1]);
    if (py_gen_frame_take(roots[0], 4) != NULL) return 8;
    roots[2] = py_gen_frame_take(roots[0], -1);
    if (roots[2] != roots[1]) return 9;
    pcc_gc_store_root(&roots[2], NULL);
    roots[2] = py_gen_frame_get(roots[0], 3);
    /* The existing nonmoving negative-index path copies but does not clear. */
    if (roots[2] != roots[1]) return 10;
    pcc_gc_store_root(&roots[2], NULL);
    py_cpy_handle_set_release_fn(foreign_release);
    roots[3] = py_cpy_handle_new(&foreign_token);
    if (!roots[3]) return 11;
    py_gen_frame_set(roots[0], 1, roots[3]);
    roots[2] = py_gen_frame_take(roots[0], 1);
    if (roots[2] != roots[3] || py_cpy_handle_get(roots[2]) != &foreign_token) return 12;
    if (py_gen_frame_get(roots[0], 1) != NULL) return 13;
    for (int i = 0; i < 4; i++) pcc_gc_store_root(&roots[i], NULL);
    pcc_gc_frame_leave(roots);
    py_gc_collect();
    puts("FRAME_TAKE_SHAPES_OK");
    return 0;
}
'''


def _native(tmp_path, archive, name, source):
    path = tmp_path / (name + ".c")
    path.write_text(source)
    executable = tmp_path / name
    link_c_harness(path, executable, runtime_archive=archive,
                   extra_include_dirs=(str(RUNTIME / "src"),))
    return executable


def _run(executable, **extra):
    env = dict(os.environ, PCC_LOG="",
               PCC_GC_REFCOUNT_PROVENANCE_PROBE="0")
    env.update(extra)
    return run_process_group_timeout(
        [str(executable)], timeout=20, env=env,
    )


@pytest.mark.integration
def test_native_take_shapes_and_diagnostic_fallbacks(tmp_path, pcc_runtime_archive):
    executable = _native(tmp_path, pcc_runtime_archive, "frame_shapes", SHAPES)
    for options in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "1"},
                    {"PCC_LOG": "gc", "PCC_LOG_FILE": str(tmp_path / "take.log")}):
        ran = _run(executable, **options)
        assert (ran.returncode, ran.stdout) == (0, "FRAME_TAKE_SHAPES_OK\n"), ran.stderr


FINALIZERS = '''import gc
import weakref
events = []
rescued = []
class Token:
    def __init__(self, label, rescue):
        self.label = label
        self.rescue = rescue
    def __del__(self):
        events.append(self.label)
        if self.rescue:
            rescued.append(self)
        gc.collect()
def callback_a(ref):
    events.append("weak-a")
    gc.collect()
def callback_b(ref):
    events.append("weak-b")
    gc.collect()
def values():
    a = Token("a", False)
    b = Token("b", True)
    yield weakref.ref(a, callback_a), weakref.ref(b, callback_b)
    a = None
    gc.collect()
    yield None
    b = None
    gc.collect()
    yield None
def exercise():
    g = values()
    watches = next(g)
    gc.collect()
    assert events == []
    next(g)
    for i in range(4):
        gc.collect()
    assert sorted(events) == ["a", "weak-a"]
    assert watches[0]() is None and watches[1]() is not None
    next(g)
    for i in range(4):
        gc.collect()
    assert sorted(events) == ["a", "b", "weak-a"]
    assert len(rescued) == 1 and watches[1]() is rescued[0]
    rescued.clear()
    g.close()
    for i in range(4):
        gc.collect()
    assert watches[1]() is None
    assert sorted(events) == ["a", "b", "weak-a", "weak-b"]
exercise()
print("FRAME_TAKE_FINALIZERS_OK")
'''


@pytest.mark.integration
def test_resumed_take_preserves_finalizers_weakrefs_and_resurrection(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    path = tmp_path / "frame_finalizers.py"
    path.write_text(FINALIZERS)
    reference = run_process_group_timeout([sys.executable, str(path)], timeout=20)
    assert (reference.returncode, reference.stdout, reference.stderr) == (0, "FRAME_TAKE_FINALIZERS_OK\n", "")
    # Explicit list frames make GC0/1/2 useful controls for the same program.
    monkeypatch.setenv("PCC_INLINE_GENERATOR_FRAMES", "0")
    executable = tmp_path / "frame_finalizers"
    compile_python(str(path), str(executable), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    ran = _run(executable)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, reference.stdout, "")
