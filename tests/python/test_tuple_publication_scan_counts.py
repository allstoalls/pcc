"""Tuple initialization preserves ownership and never scans the completed prefix."""
from pathlib import Path
import subprocess

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import load_functions

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime"


@pytest.mark.parametrize("initialized", [False, True])
def test_out_of_order_null_and_alias_stores_keep_counted_owners(initialized):
    length = 4
    owner, child, none = 4096, 8192, 12288
    words = {owner + abi.PYTUPLEOBJECT_LEN_OFFSET: length, child: 1, none: 1,
             child + abi.PYOBJECTHEADER_TYPE_TAG_OFFSET: abi.PY_TYPE_LIST,
             none + abi.PYOBJECTHEADER_TYPE_TAG_OFFSET: abi.PY_TYPE_NONE}
    reads, tracks = [], []
    ready = {"pcc_gc_config_initialized": int(initialized), "pcc_gc_backend_selected": 0}

    def retain(item):
        if item:
            words[item] += 1

    def release(item):
        if item:
            words[item] -= 1

    def store(owner, slot, item):
        old = words.get(slot, 0)
        ready["pcc_gc_config_initialized"] = 1
        retain(item)
        words[slot] = item
        release(old)

    def track(obj):
        tracks.append(obj)
        words[obj + abi.PYOBJECTHEADER_FLAGS_OFFSET] = abi.PY_FLAG_GC_TRACKED

    def read32(base, offset):
        if isinstance(base, str):
            return ready[base]
        return words.get(base + offset, 0)

    def load_slot(obj, slot):
        reads.append((obj, slot))
        return words.get(slot, 0)

    ns = dict(load_i32=read32, load_i64=lambda p, o: words.get(p + o, 0),
              global_addr=lambda name: name, ptr_is_null=lambda p: int(not p),
              ptr_add=lambda p, o: p + o, is_tagged_int=lambda p: p & 1,
              _ptr_can_have_header=lambda p: p in (child, none),
              store_ptr=lambda p, o, v: words.__setitem__(p + o, v),
              null=lambda: 0, load_ptr=lambda p,o: load_slot(owner,p+o),
              pcc_gc_store_ptr=store, pcc_gc_load_ptr=load_slot, py_incref=retain, py_decref=release,
              py_gc_track=track, pcc_gc_backend=lambda: 0)
    load_functions(RUNTIME / "py/py_tuple.py", {"py_tuple_set_item"}, ns)
    put = ns["py_tuple_set_item"]
    put(0, 0, child)
    put(owner, -1, child)
    put(owner, length, child)
    assert words[child] == 1 and not tracks
    put(owner, 1, 0)
    put(owner, 1, none)
    assert not tracks and words[none] == 2
    for index in (3, 0, 2):
        put(owner, index, child)
    assert tracks == [owner] and words[child] == 4
    assert [words[owner + abi.PYTUPLEOBJECT_ITEMS_OFFSET + i*8] for i in range(length)] == [child, none, child, child]
    assert reads == [(owner, owner+abi.PYTUPLEOBJECT_ITEMS_OFFSET+i*8)
                     for i in ((1,1,3,0,2) if initialized else (1,3,0,2))]
    # Replacing with itself conserves the slot count; clearing drops its owner.
    put(owner,3,child)
    assert words[child]==4
    put(owner,3,0)
    assert words[child]==3


_C_DRIVER = r"""
#include "py_internal.h"
#include <stdio.h>
#include <stdlib.h>

int main(void) {
    PyObject *empty = py_tuple_new(0);
    PyObject *watched = py_tuple_new(4);
    PyObject *child = py_list_new(0);
    if (!empty || !watched || !child) return 4;
    int64_t refcount_before = py_header(child)->refcount;
    /* Invalid stores keep ownership and publication state unchanged. */
    py_tuple_set_item(NULL, 0, child);
    py_tuple_set_item(empty, 0, child);
    py_tuple_set_item(watched, -1, child);
    py_tuple_set_item(watched, 4, child);
    if (py_header(child)->refcount != refcount_before) return 7;
    int indexes[5] = {2, 0, 1, 3, 1};
    for (int step = 0; step < 5; step++) {
        py_tuple_set_item(watched, indexes[step], step == 2 ? NULL : child);
        if (!(py_header(watched)->flags & PY_FLAG_GC_TRACKED)) return 20 + step;
    }
    if (py_header(child)->refcount != refcount_before + 4) return 40;
    for (int index = 0; index < 4; index++) {
        if (((PyTupleObject *)watched)->items[index] != child) return 41;
    }
    py_decref(watched);
    py_decref(child);
    py_decref(empty);
    puts("ownership-publication-ok");
    return 0;
}
"""


@pytest.fixture(scope="module")
def tuple_publication_probe(tmp_path_factory, pcc_runtime_archive):
    tmp_path = tmp_path_factory.mktemp("tuple_publication_probe")
    driver = tmp_path / "driver.c"
    driver.write_text(_C_DRIVER, encoding="utf-8")
    executable = tmp_path / "tuple_publication_probe"
    from tests.owned_runtime_c_fixture import link_c_harness_bounded

    linked = link_c_harness_bounded(driver, executable, runtime_archive=pcc_runtime_archive,
                                    extra_include_dirs=(RUNTIME / "src",))
    assert linked.returncode == 0, linked.stdout + linked.stderr
    return executable


def test_tuple_completion_keeps_child_ownership_and_tracks_cycles(tuple_publication_probe):
    result = subprocess.run(
        [str(tuple_publication_probe)],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout == "ownership-publication-ok\n"
