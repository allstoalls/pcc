"""The real owned-runtime descriptor subclass retains snapshot ownership."""
from pathlib import Path
import subprocess

import pytest

from tests.owned_runtime_c_fixture import link_c_harness_bounded
from tests.python.owned_regression_support import assert_owned_program, explicit_owned_runtime

@pytest.mark.pcc_gate(platforms=("linux",),machines=("x86_64","amd64"))
def test_descriptor_payload_owner(tmp_path,threaded_pcc_runtime_archive):
    fixture=Path(__file__).with_name("fixtures")/"gc_descriptor_payload_owner.c"
    binary=tmp_path/"descriptor-payload"
    result=link_c_harness_bounded(fixture,binary,runtime_archive=threaded_pcc_runtime_archive)
    assert result.returncode==0,result.stdout+result.stderr
    for _ in range(5):
        run=subprocess.run([binary],capture_output=True,text=True,timeout=30)
        assert (run.returncode,run.stdout,run.stderr)==(
            42,"lazy identity: one; replaced payload: 3 reader owners; current payload: 3 owners; reader waited\n","")

PROGRAM=r'''
import gc

def first(obj):
    return 10

def second(obj):
    return 20

class P(property):
    pass

class S(staticmethod):
    pass

class C(classmethod):
    pass

p=property.__new__(P)
assert p.fget is None
property.__init__(p, first)
assert p.fget is first
assert p.__get__(object(),object)==10
property.__init__(p, second)
gc.collect()
assert p.fget is second
assert p.__get__(object(),object)==20
s=S(first)
assert s.__func__ is first
staticmethod.__init__(s, second)
gc.collect()
assert s.__func__ is second
assert s(object())==20
c=C(first)
assert c.__func__ is first
classmethod.__init__(c, second)
gc.collect()
assert c.__func__ is second
assert c.__get__(None,object)()==20
print("descriptor payload reinit: ok")
'''

@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler",("pcc0","pcc1"),indirect=True)
def test_descriptor_payload_reinit(python_program_compiler,request,explicit_owned_runtime,tmp_path,capfd):
    mode=request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM,"descriptor payload reinit: ok\n",tmp_path,
        python_program_compiler,mode,explicit_owned_runtime,capfd,provenance_probe="2")
