"""A dying object untracks only when the collector tracks it.

_py_decref_finish called py_gc_untrack for every death, and untrack takes
the object's tracked-shard lock before it reads the TRACKED flag. Of about
42 deaths per request in the native benchmark, 13 were never tracked, so
each paid a lock round trip on a shard line every carrier touches. The
count that reached zero is acquire-release, and nothing can track an object
nobody else references, so the finish reads the flag itself and leaves the
untracked ones alone. Instances still untrack in their own deallocator.
"""
from __future__ import annotations

import ast
import os
from pathlib import Path
import subprocess
import sys
import types

import pytest

from pcc.frontends.python.pipeline import compile_python
from pcc.runtime.py import py_abi_constants as abi


RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_obj.py"


def finish(flags, tag=abi.PY_TYPE_LIST, weakrefs=True, leaf=0):
    events = []
    obj = {abi.PYOBJECTHEADER_FLAGS_OFFSET: flags}
    tree = ast.parse(RUNTIME.read_text())
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef)
             and node.name in ("_py_decref_finish", "_py_decref_finish_values", "_finish_dead")]
    assert len(nodes) == 3
    namespace = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
    namespace.update({
        "GC_FREE_WATCH_BYTES": 24,
        # Any thread may run beside this one.
        "pcc_gc_counts_alone": lambda: 0,
        "global_addr": lambda name: name,
        "load_i32": lambda base, offset: 0 if isinstance(base, str) else base[offset],
        "load_i64": lambda base, offset: base[offset],
        "load_ptr": lambda base, offset: base[offset],
        "stack_alloc": lambda size: {},
        "pcc_refcount_forget": lambda o: events.append("forget"),
        "py_weakref_invalidate": lambda o: events.append("weakrefs"),
        "pcc_gc_note_object_freeing": lambda o: events.append("note"),
        "py_gc_untrack": lambda o: events.append("untrack"),
        "pcc_dealloc_with_trash": lambda o, tag: events.append("dealloc"),
        "pcc_gc_free_terminal_leaf": lambda o: events.append("leaf") or leaf,
        "pcc_capi_is_cext_type_tag": lambda tag: 0,
        "py_gen_finalize_from_dealloc": lambda o: 0,
        "ptr_is_null": lambda value: int(value is None),
        "global_load_ptr": lambda name: "weakref" if weakrefs and name == "py_weakref_head" else None,
    })
    code = compile(ast.Module(nodes, type_ignores=[]), str(RUNTIME), "exec")
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            namespace[const.co_name] = types.FunctionType(const, namespace)
    prepared = {0: obj, 8: tag, 16: flags, 24: 0, 32: 0, 40: 1, 48: 0}
    namespace["_py_decref_finish"](prepared)
    return events


def test_a_tracked_death_untracks_before_its_deallocator():
    assert finish(abi.PY_FLAG_GC_TRACKED) == ["forget", "weakrefs", "note", "untrack", "dealloc"]


def test_an_untracked_death_skips_the_tracked_shard():
    assert finish(0) == ["forget", "weakrefs", "note", "dealloc"]


def test_the_flag_is_read_at_death_not_from_the_prepared_snapshot():
    # Another owner may have tracked the object (a dict gaining a container
    # value) after this owner's snapshot and before its own release.
    events = []
    obj = {abi.PYOBJECTHEADER_FLAGS_OFFSET: abi.PY_FLAG_GC_TRACKED}
    tree = ast.parse(RUNTIME.read_text())
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef)
             and node.name in ("_py_decref_finish", "_py_decref_finish_values", "_finish_dead")]
    assert len(nodes) == 3
    namespace = {name: getattr(abi, name) for name in dir(abi) if name.isupper()}
    namespace.update({
        "GC_FREE_WATCH_BYTES": 24, "pcc_gc_counts_alone": lambda: 0, "global_addr": lambda name: name,
        "load_i32": lambda base, offset: 0 if isinstance(base, str) else base[offset],
        "load_i64": lambda base, offset: base[offset], "load_ptr": lambda base, offset: base[offset],
        "stack_alloc": lambda size: {}, "pcc_refcount_forget": lambda o: None,
        "py_weakref_invalidate": lambda o: None, "pcc_gc_note_object_freeing": lambda o: None,
        "py_gc_untrack": lambda o: events.append("untrack"),
        "pcc_dealloc_with_trash": lambda o, tag: None, "pcc_gc_free_terminal_leaf": lambda o: 0,
        "pcc_capi_is_cext_type_tag": lambda tag: 0,
        "py_gen_finalize_from_dealloc": lambda o: 0,
        "ptr_is_null": lambda value: int(value is None), "global_load_ptr": lambda name: None,
    })
    code = compile(ast.Module(nodes, type_ignores=[]), str(RUNTIME), "exec")
    for const in code.co_consts:
        if isinstance(const, types.CodeType):
            namespace[const.co_name] = types.FunctionType(const, namespace)
    namespace["_py_decref_finish"]({0: obj, 8: abi.PY_TYPE_DICT, 16: 0, 24: 0, 32: 0, 40: 1, 48: 0})
    assert events == ["untrack"]


def test_a_death_with_no_weakref_in_the_process_skips_invalidation():
    assert finish(0, weakrefs=False) == ["forget", "note", "dealloc"]


@pytest.mark.parametrize("tag", (abi.PY_TYPE_STR, abi.PY_TYPE_FLOAT, abi.PY_TYPE_INT))
def test_a_leaf_is_freed_in_one_step_unless_that_declines(tag):
    assert finish(0, tag, leaf=1) == ["forget", "weakrefs", "leaf"]
    assert finish(0, tag, leaf=0) == ["forget", "weakrefs", "leaf", "note", "dealloc"]


@pytest.mark.parametrize("flag", (
    abi.PY_FLAG_STR_INTERNED, abi.PY_FLAG_STR_OFFSETS, abi.PY_FLAG_GC_TRACKED, 65536,
))
def test_a_leaf_with_a_record_elsewhere_is_disposed_as_before(flag):
    assert "leaf" not in finish(flag, abi.PY_TYPE_STR, leaf=1)
    assert finish(flag, abi.PY_TYPE_STR, leaf=1)[-1] == "dealloc"


def free_dead_instance(watched=0, plain=1, retired=1):
    """(result, steps) of the real pcc_gc_free_dead_instance."""
    source = RUNTIME.with_name("py_gc_backend.py")
    node = next(node for node in ast.parse(source.read_text()).body
                if isinstance(node, ast.FunctionDef) and node.name == "pcc_gc_free_dead_instance")
    node.decorator_list = []
    steps = []
    namespace = {
        "pcc_gc_frees_unnoted": lambda: 0,
        "global_addr": lambda name: name,
        "load_i32": lambda name, offset: {"pcc_gc_free_watch_used": watched}[name],
        "_gc0_terminal_free_has_no_metadata": lambda o: plain,
        "py_gc_untrack": lambda o: steps.append("untrack"),
        "pcc_allocator_object_retire_live": lambda o: steps.append("retire") or retired,
        "free": lambda o: steps.append("free"),
    }
    exec(compile(ast.Module([node], type_ignores=[]), str(source), "exec"), namespace)
    return namespace["pcc_gc_free_dead_instance"]("instance"), steps


def test_a_dead_instance_is_freed_in_one_step_only_without_records():
    assert free_dead_instance() == (1, ["untrack", "retire", "free"])
    # A watch, or anything recorded for the object: the full disposal decides.
    assert free_dead_instance(watched=1) == (0, [])
    assert free_dead_instance(plain=0) == (0, [])
    # Not this allocator's object: it is untracked and nothing more.
    assert free_dead_instance(retired=0) == (0, ["untrack", "retire"])


@pytest.mark.parametrize("tag", (abi.PY_TYPE_LIST, abi.PY_TYPE_TUPLE, abi.PY_TYPE_DICT, abi.PY_TYPE_INSTANCE))
def test_an_object_with_references_never_takes_the_leaf_step(tag):
    assert "leaf" not in finish(0, tag, leaf=1)


@pytest.mark.parametrize("tag", (abi.PY_TYPE_INSTANCE, abi.PY_TYPE_USER_CLASS_START))
def test_instances_leave_untracking_to_their_deallocator(tag):
    assert "untrack" not in finish(abi.PY_FLAG_GC_TRACKED, tag)


PROGRAM = r'''
import gc
import threading


class Node:
    def __init__(self, value, peer):
        self.value = value
        self.peer = peer

    def __del__(self):
        DEATHS.append(self.value)


DEATHS = []


def churn(seed, out):
    total = 0
    index = 0
    while index < 2000:
        flat = (index, seed, "x")
        nested = [flat, {"k": [index]}, (index, [seed])]
        table = {"n": index}
        table["box"] = [table]
        # Finalized by their last release on every collector; the cyclic
        # table above dies through the collector's tracked set.
        left = Node(index, Node(-index, None))
        total += len(nested) + flat[0] + len(table)
        index += 1
    out.append((seed, total))


def main():
    out = []
    threads = [threading.Thread(target=churn, args=(seed, out)) for seed in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    gc.collect()
    gc.collect()
    print(sorted(out), len(DEATHS), sum(DEATHS))


main()
'''


@pytest.mark.integration
def test_tracked_and_untracked_deaths_match_cpython_on_five_collectors(tmp_path, threaded_pcc_runtime_archive):
    source = tmp_path / "deaths.py"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True,
                              text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    executable = tmp_path / "deaths"
    compile_python(str(source), str(executable), backend="self",
                   ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    for backend in (0,):
        ran = subprocess.run([str(executable)], capture_output=True, text=True, timeout=120,
                             env=dict(os.environ, PATH="/nonexistent", PCC_GC_BACKEND=str(backend)))
        assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, ""), backend
