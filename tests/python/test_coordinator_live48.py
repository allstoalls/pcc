"""Cold header snapshot distinguishes physical cell populations, not reachability."""
from pathlib import Path
import ast

import pytest
from tests.python.runtime_body_model import load_functions
from tests.python.test_coordinator_managed_sizes import Snapshot

ROOT = Path(__file__).resolve().parents[2]
ALLOCATOR = ROOT / "pcc/runtime/py/freestanding_allocator.py"
GC = ROOT / "pcc/runtime/py/py_obj_gc.py"
BYTES = 2432


class HeaderSnapshot(Snapshot):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.out = self.stack(BYTES)
        self.ns["load_i32"] = self.load
        self.ns["memset"] = self.memset
        load_functions(ALLOCATOR, {"pcc_allocator_live_object_requested_stopped"},
                       self.ns, local_helpers=False)
        load_functions(GC, {"_live48_header_add", "_live48_header_walk",
                            "pcc_gc_live_48_header_snapshot"},
                       self.ns, local_helpers=False)

    def memset(self, base, value, size):
        assert value == 0
        for offset in range(0, size, 8):
            self.store(base, offset, 0)

    def cell(self, requested, tag, flags=0, rc=1, **kwargs):
        obj = self.object(requested, **kwargs)
        self.store(obj, 0, rc)
        self.store(obj, 8, tag)
        self.store(obj, 12, flags)
        return obj

    def sample48(self, address=None, size=BYTES):
        if address is None:
            address = self.out
        return self.ns["pcc_gc_live_48_header_snapshot"](address, size)

    def row(self, tag):
        return tuple(self.load(self.out, tag*64+field*8) for field in range(8))


def test_live48_header_matrix_both_prefixes_and_unknown_conserve():
    m = HeaderSnapshot()
    m.cell(41, 4, marker=-3)
    m.cell(43, 4, rc=0)
    m.cell(48, 4, flags=524288, rc=0, marker=-3)
    m.cell(47, 4, flags=524288, rc=1)
    m.cell(46, 4, flags=1, rc=10000000)
    m.cell(40, 7, flags=2)
    m.cell(40, 100, flags=2)
    m.cell(40, 65536, flags=524288, rc=0)
    m.cell(40, -999, flags=524288, rc=0)
    m.cell(32, 4)
    m.cell(49, 4)
    assert m.sample48() == 0
    assert m.row(4) == (5,225,0,2,2,1,1,1)
    assert m.row(7) == (1,40,1,0,0,0,0,1)
    assert m.row(36) == (1,40,1,0,0,0,0,1)
    assert m.row(37) == (2,80,0,0,0,0,0,0)
    assert sum(m.row(i)[0] for i in range(38)) == 9
    assert (m.starts,m.resumes,m.owns) == (1,1,False)


def test_live48_multiple_batches_conserve():
    m = HeaderSnapshot()
    for i in range(600):
        m.cell(40, 4, marker=-3 if i%2 else -1)
    assert m.sample48() == 0 and m.row(4) == (600,24000,0,0,0,0,0,600)
    assert (m.starts,m.resumes,m.walks) == (1,1,3)


@pytest.mark.parametrize("kw", [{"marker":0}, {"state":0}, {"usable":64}])
def test_live48_bad_prefix_always_resumes(kw):
    m = HeaderSnapshot()
    m.cell(40, 4, **kw)
    assert m.sample48() == -1 and (m.starts,m.resumes,m.owns) == (1,1,False)


@pytest.mark.parametrize("address,size", [(0,BYTES),(1,BYTES),(1048576,BYTES-8)])
def test_live48_invalid_output_does_not_stop(address,size):
    m = HeaderSnapshot()
    assert m.sample48(address,size) == -1 and (m.starts,m.resumes,m.walks) == (0,0,0)


def test_live48_explicit_owned_stop_and_failed_admission():
    m = HeaderSnapshot(owns=True); m.cell(48,4)
    assert m.sample48() == 0 and (m.starts,m.resumes,m.owns) == (0,0,True)
    m = HeaderSnapshot(stop_failure=True)
    assert m.sample48() == -1 and (m.starts,m.resumes,m.walks) == (1,0,0)


def test_live48_overflow_is_not_partial_success():
    m = HeaderSnapshot()
    m.cell(40, 4)
    # Existing model injects into legacy row*32; choose row 8 (i.e. live48 row4).
    m.inject_overflow = (8,0,(1<<63)-1)
    assert m.sample48() == -1 and (m.starts,m.resumes,m.owns) == (1,1,False)


def test_live48_phase_gate_precedes_any_new_call():
    p=ROOT/"pcc/frontends/python/pipeline_memory.py"
    tree=ast.parse(p.read_text())
    fn=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=="coordinator_memory_phase")
    text=ast.unparse(fn)
    assert text.index("PCC_PROFILE_COORDINATOR_MEMORY") < text.index("PCC_PROFILE_COORDINATOR_LIVE48_PHASE")
    assert "if live48_phase == phase or live48_phase == 'all':" in text
    assert "_coordinator_live48_header_profile(phase)" in text


def test_live48_opt_in_gate_has_no_default_snapshot():
    import io
    from types import SimpleNamespace
    calls = []
    stderr = io.StringIO()
    env = {"PCC_PROFILE_COORDINATOR_MEMORY":"1"}
    ns = {"os":SimpleNamespace(environ=env), "sys":SimpleNamespace(stderr=stderr),
          "_live_requested":lambda:1, "_live_usable":lambda:2,
          "_mapped":lambda:3, "_reclaimable_raw":lambda:0,
          "_coordinator_live48_header_profile":calls.append}
    load_functions(ROOT/"pcc/frontends/python/pipeline_memory.py",
                   {"coordinator_memory_phase"}, ns, local_helpers=False)
    observe=ns["coordinator_memory_phase"]
    observe("closure-before")
    assert calls==[]
    env["PCC_PROFILE_COORDINATOR_LIVE48_PHASE"]="closure-single-returned"
    observe("closure-before")
    observe("closure-single-returned")
    assert calls==["closure-single-returned"]
    env["PCC_PROFILE_COORDINATOR_LIVE48_PHASE"]="all"
    observe("closure-multi-returned")
    observe("private-path-secret")
    env["PCC_PROFILE_COORDINATOR_MEMORY"]="0"
    observe("closure-before")
    assert calls==["closure-single-returned","closure-multi-returned"]
    assert "private-path-secret" not in stderr.getvalue()


def test_live48_unknown_header_does_not_read_flags_or_rc():
    m=HeaderSnapshot()
    obj=m.cell(40,-9,flags=524288,rc=0)
    load=m.load
    def guarded32(base,offset):
        assert (base,offset)!=(obj,12)
        return load(base,offset)
    def guarded64(base,offset,order):
        assert (base,offset)!=(obj,0)
        return load(base,offset)
    m.ns["load_i32"]=guarded32
    m.ns["atomic_load_i64"]=guarded64
    assert m.sample48()==0 and m.row(37)==(1,40,0,0,0,0,0,0)


@pytest.mark.integration
def test_native_direct_path_churn_live48(tmp_path, threaded_pcc_runtime_archive):
    """Actual C ABI direct path call, not a CPython or ntpath model."""
    import os, sys, subprocess
    from tests.owned_c_execution import compile_owned_c_with_runtime
    src=ROOT/"tests/fixtures/native/windows_path_live48.c"
    exe=tmp_path/("windows_path_live48.exe" if sys.platform=="win32" else "windows_path_live48")
    compile_owned_c_with_runtime(src,exe,runtime_archive=threaded_pcc_runtime_archive)
    expected="root\\pcc\\driver" if sys.platform=="win32" else "root/pcc/driver"
    for probe in ("0","2"):
        run=subprocess.run([str(exe),expected],capture_output=True,text=True,timeout=30,
                           env=dict(os.environ,PATH="/nonexistent",PCC_GC_REFCOUNT_PROVENANCE_PROBE=probe))
        assert run.returncode==0 and run.stdout.endswith("LIVE48_PATH_CHURN_OK\n"),run



@pytest.mark.integration
def test_native_generated_path_churn_live48(tmp_path, threaded_pcc_runtime_archive):
    """Ordinary generated Python path namespace; same workload as C control."""
    import os, sys, subprocess
    from pcc.frontends.python.pipeline import compile_python
    expected="root\\pcc\\driver" if sys.platform=="win32" else "root/pcc/driver"
    source = tmp_path/"generated_path_live48.py"
    source.write_text(
        "from os import path\n"
        "from pcc.extern import extern,c_int64\n"
        "from pcc.unsafe import stack_alloc,load_i64\n"
        "snapshot=extern('pcc_gc_live_48_header_snapshot',(c_int64,c_int64),c_int64)\n"
        "def churn(n: int):\n"
        "    for i in range(n):\n"
        "        result=path.join('root','pcc','driver')\n"
        "        if result != "+repr(expected)+":\n"
        "            raise RuntimeError('path differs')\n"
        "def main():\n"
        "    before=stack_alloc(2432)\n"
        "    middle=stack_alloc(2432)\n"
        "    after=stack_alloc(2432)\n"
        "    churn(64)\n"
        "    if snapshot(before,2432)!=0: raise RuntimeError('before snapshot')\n"
        "    churn(1024)\n"
        "    if snapshot(middle,2432)!=0: raise RuntimeError('middle snapshot')\n"
        "    churn(4096)\n"
        "    if snapshot(after,2432)!=0: raise RuntimeError('after snapshot')\n"
        "    for i in range(304):\n"
        "        a=load_i64(before,i*8)\n"
        "        b=load_i64(middle,i*8)\n"
        "        c=load_i64(after,i*8)\n"
        "        if a!=b or b!=c:\n"
        "            print('LIVE48_DELTA',i,a,b,c)\n"
        "            raise RuntimeError('path churn retained LIVE48 cells')\n"
        "    print('LIVE48_GENERATED_CHURN_OK')\n"
        "main()\n"
    )
    exe=tmp_path/("generated_path_live48.exe" if sys.platform=="win32" else "generated_path_live48")
    compile_python(str(source),str(exe),backend="self",ir_scaffold_mode="on",
                   runtime_archive=str(threaded_pcc_runtime_archive))
    env=dict(os.environ,PATH="/nonexistent",PCC_PROFILE_COORDINATOR_MEMORY="0")
    run=subprocess.run([str(exe)],capture_output=True,text=True,timeout=30,env=env)
    assert (run.returncode,run.stdout)==(0,"LIVE48_GENERATED_CHURN_OK\n"),run
