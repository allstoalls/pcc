"""Cross-check the real scan body and type division against the certificate."""
import ast
from itertools import product
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_gc_scan_boundary as extract
from pcc.proof import extract_gc_private_scan
from pcc.proof.gc_scan_boundary_source import route, opaque_fallback
from pcc.proof.gc_instance_dict_alias_source import after_lock,visits_alias,stripe_alias,release_alias,requests_alias
from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS


def test_source_current():
    assert extract.translate() == Path("pcc/proof/gc_scan_boundary_source.py").read_text()
    assert extract_gc_private_scan.translate() == Path("pcc/proof/gc_private_scan_source.py").read_text()
    assert extract.graph_lease() == Path("pcc/proof/graph_lease_source.py").read_text()
    assert extract.overlap() == Path("pcc/proof/collection_overlap_source.py").read_text()


def test_real_scan_order_and_all_declared_tag_routes():
    # This executes the actual caller, predicate and extension-tag body;
    # the host doubles model successful/failed real holds and visitor results,
    # not native locks or the physical memory walk.
    tags = sorted(set(extract.ROSTER.values()) | {105, 499, 65535, 65537, 65538})
    for tag, frame, present, concurrent, held, handled, marking, exposure in product(
            tags, (False, True), (False, True), (False, True), (0, 1, 2),
            (False, True), (0, 1, 2), (0, 1, 2)):
        # Registration has published exactly two extension tags.
        cext = 65536 <= tag < 65538
        expected = after_lock(route(tag, frame, cext, concurrent, present, held),tag,exposure!=0)
        obj = {8: tag, 12: (4194304 if frame else 0) | (536870912 if exposure==1 else 0)}
        node = {0: obj if present else None}
        state = object()
        events = []
        labels = ("subtract", "mark", "group")
        expected_visitor = "pcc_gc_cycle_full_" + labels[marking]
        def hold(n, o):
            assert n is node and o is obj
            events.append("hold")
            return held
        def visit(o, cursor, budget, visitor, ctx, out):
            assert o is obj and cursor == 17 and budget == 128
            assert visitor == expected_visitor + "_slot"
            assert ctx is (state if concurrent else None)
            events.append("visit")
            out[0] = 33
            return int(handled)
        def opaque(o, visitor, ctx):
            assert o is obj and visitor == expected_visitor + "_value" and ctx is None
            events.append("opaque")
        def lock(o):
            events.append("lock")
            if exposure==2: o[12] |= 536870912
        ns = {
            "i64": int, "c_abi_export": lambda _: lambda fn: fn,
            "c_abi_typed_export": lambda *_: lambda fn: fn,
            "abi_constant": ABI_CONSTANTS.__getitem__,
            "atomic_load_i64": lambda o, offset, order: o[offset],
            "atomic_load_i32": lambda o, offset, order: 2 if o == "cext_count" else o[offset],
            "global_addr": lambda name: "cext_count",
            "int_to_ptr": lambda o: o, "ptr_is_null": lambda p: int(p is None),
            "load_i32": lambda o, offset: o[offset], "load_i64": lambda o, offset: o[offset],
            "null": lambda: None, "function_addr": lambda name: name,
            "stack_alloc": lambda _: {},
            "_NODE_OBJECT": 0, "_SLOT_DONE": -1, "_SLOT_NEEDS_STOP": -2,
            "_SLOT_SLICE_BYTES": 16, "_SLOT_BATCH": 128, "_SLOT_SLICE_CURSOR": 0,
            "PY_TYPE_CEXT_TAG_BASE": 65536,
            "PY_FLAG_INSTANCE_DICT_EXPOSED":536870912,
            "_hold": hold, "_release": lambda _: events.append("release"),
            "pcc_container_lock": lock,
            "pcc_container_unlock": lambda _: events.append("unlock"),
            "pcc_gc_visit_object_slots_slice": visit,
            "pcc_capi_visit_cext_object_edges": opaque,
        }
        # Compile once per test, not per case; globals remain case-local.
        exec(REGISTRY, ns)
        exec(SCAN, ns)
        assert bool(ns["pcc_capi_is_cext_type_tag"](tag)) == cext
        result = ns["_scan"](state, node, 17, marking, int(concurrent))
        want = []
        if present and concurrent:
            want.append("hold")
        if stripe_alias(expected):
            want.append("lock")
        if visits_alias(expected):
            want.append("visit")
        if opaque_fallback(expected, handled):
            want.append("opaque")
        if stripe_alias(expected):
            want.append("unlock")
        if release_alias(expected, held):
            want.append("release")
        assert events == want, (tag, frame, present, concurrent, held, events, want)
        assert result == (-2 if requests_alias(expected) else 33 if visits_alias(expected) and handled else -1)


def code(path, names):
    tree = ast.parse(path.read_text())
    return compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef)
                                    and n.name in names],type_ignores=[]),str(path),"exec")


SCAN = code(extract.ROOT/"freestanding_gc_cycle_incremental.py", {"_scan","_scan_requires_stop"})
REGISTRY = code(extract.ROOT/"py_capi_type_runtime.py", {"pcc_capi_is_cext_type_tag"})


@pytest.mark.parametrize("file,before,after", [
    ("freestanding_gc_cycle_incremental.py", "held = _hold(node, obj)", "held = 1"),
    ("freestanding_gc_cycle_incremental.py", "pcc_container_unlock(obj)", "pass"),
    ("freestanding_gc_cycle_incremental.py", "or tag == abi_constant(\"object.type.memoryview\")", ""),
    ("freestanding_gc_cycle_incremental.py", "elif concurrent == 0:", "else:"),
    ("freestanding_gc_cycle_incremental.py", "pcc_py_gc_minor_graph_lock()\n    outcome", "pass\n    outcome"),
    ("freestanding_gc_cycle_incremental.py", "result = _advance(start + budget, 0)", "result = _advance(start + budget, 1)"),
    ("freestanding_gc_object_slots.py", 'if tag == abi_constant("object.type.described_layout"):', "if False:"),
    ("py_capi_type_runtime.py", "offset < count", "offset <= count"),
    ("freestanding_thread_kernel_pthread.py", "state - 9007199254740992 - 1", "state - 9007199254740992"),
    ("freestanding_gc_cycle_incremental.py", "def _subtract(state, deadline: i64, concurrent: i64) -> i64:", "def extra_scan():\n    return _scan(None,None,0,0,1)\n\ndef _subtract(state, deadline: i64, concurrent: i64) -> i64:"),
    ("py_abi_constants.py", "PY_TYPE_MANAGED_BUFFER = 36", "PY_TYPE_MANAGED_BUFFER = 36\nPY_TYPE_NEW = 37"),
])
def test_boundary_drift_rejected(tmp_path,file,before,after):
    root = tmp_path/"py"
    root.mkdir()
    for name in (*extract.PINS, "py_abi_constants.py"):
        shutil.copyfile(extract.ROOT/name, root/name)
    (tmp_path/"include").mkdir()
    shutil.copyfile(extract.ROOT.parent/"include"/"py_runtime.h", tmp_path/"include"/"py_runtime.h")
    path = root/file
    source = path.read_text()
    assert before in source
    if before == "state - 9007199254740992 - 1":
        # Mutate the actual inline unlock, not the independent pair helper.
        assert source.count(before) == 2
        a,b = source.rsplit(before,1)
        path.write_text(a+after+b)
    else:
        path.write_text(source.replace(before,after,1))
    with pytest.raises(ValueError):
        extract.translate(root)

def test_real_entry_leases_and_exact_owner_exclusion():
    code_entry = code(extract.ROOT/"freestanding_gc_cycle_incremental.py", {"_stop", "_concurrent_batch"})
    for phase, collecting, materialized, verdict_pending in product(
            (0, 2, 8), (False, True), (False, True), (False, True)):
        events = []
        globals_ = {"pcc_gc_full_phase":phase, "py_gc_collecting":int(collecting),
                    "pcc_gc_tracking_materialized":int(materialized), "pcc_gc_full_slice_us":100}
        def advance(deadline, concurrent):
            assert deadline == 200
            assert events[-1] == ("graph+" if concurrent else "table+")
            events.append("advance")
            return 3 if concurrent else 1
        ns = {
            "i64":int, "c_abi_export":lambda _:lambda fn:fn,
            "atomic_load_i32":lambda name,offset,order:globals_[name],
            "atomic_load_i64":lambda name,offset,order:globals_[name],
            "global_addr":lambda n:n, "global_load_ptr":lambda _:object(),
            "_PHASE_DEMOTE":8, "_awaits_verdict":lambda _:int(verdict_pending),
            "pcc_py_gc_minor_graph_lock":lambda:events.append("graph+"),
            "pcc_py_gc_minor_graph_unlock":lambda:events.append("graph-"),
            "pcc_stop_the_world":lambda:events.append("world+") or 0,
            "pcc_resume_world":lambda:events.append("world-"),
            "pcc_gc_default_table_lock":lambda:events.append("table+"),
            "pcc_gc_default_table_unlock":lambda:events.append("table-"),
            "pcc_gc_record_collection_stw_pause":lambda *_:None,
            "pcc_gc_note_generation":lambda *_:None,
            "pcc_platform_monotonic_us":lambda:100,
            "atomic_rmw_i64":lambda *_:None, "_advance":advance,
        }
        exec(code_entry,ns)
        eligible = phase != 0 and not collecting and not materialized
        concurrent_ok = eligible and not (phase == 8 and verdict_pending)
        assert ns["_concurrent_batch"]() == (3 if concurrent_ok else 0)
        assert events == ["graph+"] + (["advance"] if concurrent_ok else []) + ["graph-"]
        events.clear()
        ns["_stop"](0)
        assert events == (["world+", "world-"] if collecting or materialized else
                          ["world+", "table+"] + (["advance"] if eligible else []) + ["table-", "world-"])


def test_independent(tmp_path):
    certificate = tmp_path / "scan.cert"
    subprocess.run([sys.executable, "-m", "pcc.proof", "export", str(certificate),
                    "pcc/proof/gc_scan_boundary.py"], check=True)
    subprocess.run([sys.executable, "-m", "pcc.proof.recheck", str(certificate)], check=True)
