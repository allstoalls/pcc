"""Check the real rollback branch and both managed table failure cuts."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_raw_alloc_rollback as extract
from tests.proof.test_managed_pointer_insert import Table
from tests.python.runtime_body_model import load_functions


def test_projection():
    assert extract.translate() == Path(extract.__file__).with_name("raw_alloc_rollback_source.py").read_text()


@pytest.mark.parametrize("old,new", [
    ("free(obj)\n            return null()", "return null()"),
    ("free(obj)\n            return null()", "free(obj)\n            free(obj)\n            return null()"),
    ("if published == 0:", "if published <= 0:"),
    ("if pcc_gc_pointer_register(obj) < 0:", "if pcc_gc_pointer_register(obj) <= 0:"),
])
def test_changed_rollback_rejected(tmp_path, old, new):
    for file, _ in extract.PINS:
        shutil.copyfile(extract.ROOT / file, tmp_path / file)
    file = tmp_path / "py_obj.py"
    source = file.read_text()
    assert old in source
    file.write_text(source.replace(old, new, 1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


@pytest.mark.parametrize("initial", [True, False])
def test_real_control_flow_preserves_index_and_releases_private_block(initial):
    table = Table()
    if not initial:
        assert table.env["_managed_pointer_rehash"](8) == 0
        for key in (8,16,24,32):
            assert table.run(key) == 1
    before = (table.slots,table.cap,table.count,{k:v[:] for k,v in table.tables.items()})
    table.fail = True
    events = []
    private = 104
    globals_ = {"pcc_gc_backend_frozen":1,"pcc_debug_runtime_enabled_cache":1}
    env = dict(
        PY_TYPE_DESCRIBED_LAYOUT=35,
        PYOBJECTHEADER_REFCOUNT_OFFSET=0,
        PYOBJECTHEADER_TYPE_TAG_OFFSET=8,
        PYOBJECTHEADER_FLAGS_OFFSET=12,
        pcc_gc_counts_alone=lambda:0,
        pcc_thread_safepoint=lambda:None,
        pcc_gc_note_alloc=lambda size:None,
        global_addr=lambda name:name,
        global_load_ptr=lambda name:0,
        load_i32=lambda name,off:globals_.get(name,0),
        atomic_load_i32=lambda name,off,order:globals_.get(name,0),
        ptr_is_null=lambda ptr:int(ptr==0),
        null=lambda:0, is_tagged_int=lambda ptr:ptr&1,
        pcc_allocator_alloc_object=lambda size: events.append("allocate") or private,
        memset=lambda *args:events.append("clear"),
        store_i64=lambda *args:events.append("header"),
        store_i32=lambda *args:events.append("header"),
        pcc_allocator_object_publish_fresh=lambda ptr: events.append("noncell") or 0,
        pcc_gc_granule_object_publish=lambda ptr:0,
        pcc_py_gc_minor_graph_lock_for=lambda n:events.append("lock"),
        _object_graph_unlock=lambda:events.append("unlock"),
        pcc_gc_managed_pointer_index_insert=lambda ptr:table.run(ptr),
        pcc_gc_reclaim_retired_index_tables_if_alone=lambda:None,
        free=lambda ptr:events.append(("free",ptr)),
        pcc_debug_note_alloc_size=lambda *args:events.append("diagnostic"),
    )
    load_functions(extract.ROOT / "py_gc_backend.py", {"pcc_gc_pointer_register"}, env)
    load_functions(extract.ROOT / "py_obj.py", {"pcc_gc_alloc"}, env)
    assert env["pcc_gc_alloc"](32768,3,0)==0
    assert events == ["allocate","clear","header","header","header","noncell","lock","unlock",("free",private)]
    assert (table.slots,table.cap,table.count,table.tables)==before
    assert table.events == [("allocate",256 if initial else 16)]


def test_independent_certificate(tmp_path):
    proof = Path(extract.__file__).with_name("raw_alloc_rollback.py")
    cert = tmp_path / "rollback.cert"
    for args in (["-m","pcc.proof","export",str(cert),str(proof)],
                 ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*args],capture_output=True,text=True,timeout=180)
        assert result.returncode==0,(result.stdout,result.stderr)
