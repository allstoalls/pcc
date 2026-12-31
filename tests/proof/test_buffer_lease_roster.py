"""Source-bound checks for the lease roster, release transfer and seed scan."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest
from pcc.proof import extract,extract_buffer_lease_roster as source


PROOF=Path(source.__file__).parent

def test_source_current():
    assert source.translate()==(PROOF/"buffer_lease_roster_source.py").read_text()

def test_current_physical_mark_projection():
    assert extract.translate()==(PROOF/"collector_source.py").read_text()

@pytest.mark.parametrize("file,old,new",[
    ("py_capi_buffer_runtime.py",
     'atomic_rmw_i64("add", obj, PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, 1, "acq_rel")',
     'atomic_rmw_i64("add", obj, PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, 0, "acq_rel")'),
    ("py_capi_misc_runtime.py",
     'atomic_rmw_i64("add", obj, PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, -1, "acq_rel")',
     'atomic_rmw_i64("add", obj, PYMEMORYVIEWOBJECT_EXPORTS_OFFSET, -2, "acq_rel")'),
    ("py_capi_misc_runtime.py",
     'store_ptr(previous, 32, nxt)','store_ptr(previous, 32, null())'),
    ("freestanding_gc_cycle_collector.py",
     'if atomic_load_i64(meta, 40, "acquire") == 0:',
     'if atomic_load_i64(meta, 40, "acquire") != 0:'),
    ("freestanding_gc_cycle_slots.py",
     'store_i32(node, 16, load_i32(node, 16) | _GC0_REACHABLE)',
     'store_i32(node, 16, load_i32(node, 16))'),
    ("freestanding_gc_cycle_collector.py",
     '_retain_external_buffer_views()\n            attempts = attempts + 1',
     'attempts = attempts + 1'),
])
def test_changed_roster_or_mark_is_rejected(tmp_path,file,old,new):
    names=set(source.PINS)|set(source.internal.PINS)|set(source.managed.PINS)|{"py_abi_constants.py"}
    for name in names:
        shutil.copy2(source.ROOT/name,tmp_path/name)
    path=tmp_path/file
    text=path.read_text()
    assert old in text
    path.write_text(text.replace(old,new,1))
    with pytest.raises(ValueError):source.translate(tmp_path)

def test_independent(tmp_path):
    certificate=tmp_path/"buffer-roster.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(certificate),
                    str(PROOF/"buffer_lease_roster.py"),
                    str(PROOF/"buffer_lease_physical_trace.py"),
                    str(PROOF/"buffer_lease_identity.py"),
                    str(PROOF/"buffer_lease_ledger.py"),
                    str(PROOF/"internal_buffer_lease.py"),
                    str(PROOF/"managed_buffer_retirement.py")],check=True)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(certificate)],check=True)


@pytest.mark.parametrize("name,claim",[
    ("wrong_address","Eq[first_row(Cons(Row(1,2,True,0),Nil()),9),Just(Row(1,2,True,0))]"),
    ("early_export_drop","Eq[exports(Nil(),5,1),0]"),
    ("internal_as_root","Eq[external_seen(Cons(Row(1,5,True,7),Nil()),5),True]"),
])
def test_false_accounting_claim_is_rejected(name,claim):
    from pcc.proof.session import CheckError,Session
    body=(
        "from pcc.proof.prelude import Eq,Refl,Cons,Nil,Just\n"
        "from pcc.proof.buffer_lease_roster_source import Row,first_row,exports,external_seen\n"
        f"def invalid()->{claim}:\n    return Refl()\n"
    )
    with pytest.raises(CheckError):
        Session().check_source(name,body)
