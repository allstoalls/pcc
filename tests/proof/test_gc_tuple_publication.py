"""Actual owner eligibility, deep membership, and checked registration."""
from pathlib import Path
import ast
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_gc_tuple_publication as extract
from pcc.proof.gc_tuple_publication_source import tuple_child_eligible
from pcc.runtime.py import py_abi_constants as abi


def test_source_current():
    assert extract.translate()==Path("pcc/proof/gc_tuple_publication_source.py").read_text()


def test_actual_eligibility_does_not_read_nested_items():
    source=extract.ROOT/"py_tuple.py"
    function=next(n for n in ast.parse(source.read_text()).body
                  if isinstance(n,ast.FunctionDef) and n.name=="_tuple_item_can_participate_in_cycle")
    def never(*args):
        raise AssertionError("eligibility must not load nested tuple slots")
    ns={name:getattr(abi,name) for name in dir(abi) if name.startswith("PY")}
    ns.update(ptr_is_null=lambda _:False,is_tagged_int=lambda _:False,
              _ptr_can_have_header=lambda _:True,load_i32=lambda obj,off:obj[0],
              load_i64=lambda obj,off: obj[1] if off==abi.PYTUPLEOBJECT_LEN_OFFSET else never(),
              pcc_gc_load_ptr=never)
    exec(compile(ast.Module(body=[function],type_ignores=[]),str(source),"exec"),ns)
    for tag in (*range(36),100,104,200,65536):
        for length in (0,1,129):
            for depth in (0,64,65,1000):
                assert bool(ns["_tuple_item_can_participate_in_cycle"]((tag,length),depth))==tuple_child_eligible(tag,length)


@pytest.mark.parametrize("before,after",[
    ('tag == PY_TYPE_THREAD or tag == PY_TYPE_TASK','tag == PY_TYPE_TASK'),
    ('return 1 if load_i64(item, PYTUPLEOBJECT_LEN_OFFSET) > 0 else 0','return 0'),
    ('    if tag <= PY_TYPE_STR:','    if depth > 64: return 0\n    if tag <= PY_TYPE_STR:'),
])
def test_mutation_rejected(tmp_path,before,after):
    for source in extract.ROOT.glob("*.py"):
        shutil.copyfile(source,tmp_path/source.name)
    target=tmp_path/"py_tuple.py";text=target.read_text()
    assert before in text
    target.write_text(text.replace(before,after,1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_independent(tmp_path):
    cert=tmp_path/"tuple-publication.cert"
    subprocess.run([sys.executable,"-m","pcc.proof","export",str(cert),
        "pcc/proof/gc_tuple_publication.py"],check=True)
    subprocess.run([sys.executable,"-m","pcc.proof.recheck",str(cert)],check=True)
