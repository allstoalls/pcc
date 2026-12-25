"""Explicit keywords share rooted loaded methods and checked lookup-time snapshots."""
import re
import subprocess
import sys

import pytest
from pcc.frontends.python import pipeline

PROGRAM = '''class Box:
    def put(self, value, *, scale=1):
        return value * scale

class Child(Box):
    def put(self, value, *, scale=1):
        return value * scale + 10

def replacement(value, *, scale=1):
    return value * scale + 100

class Hook(Box):
    @property
    def put(self):
        return replacement

class Owner:
    def __init__(self, box: Box):
        self.box = box

def dynamic(obj, value):
    return obj.put(value, scale=2)

def known(obj: Box, value):
    return obj.put(value, scale=2)

def chained(owner: Owner, value):
    return owner.box.put(value, scale=2)

def replace(obj):
    obj.put = replacement
    return 3

def ordered(obj, value):
    return obj.put(value, scale=replace(obj))

def unpacked(obj, value, kw):
    return obj.put(value, **kw)

calls = []
def make_default():
    calls.append(1)
    return 4

class Dynamic(Box):
    def put(self, value, *, scale=make_default()):
        return value * scale + 20

b = Box()
b.extra = 7
print(dynamic(b, 5), known(Child(), 5), chained(Owner(b), 5))
print(dynamic(Hook(), 5))
print(ordered(b, 5), dynamic(b, 5))
d = Dynamic()
print(ordered(d, 5), dynamic(d, 5), len(calls))
print(unpacked(Child(), 4, {"scale": 3}))
try:
    dynamic(object(), 1)
except AttributeError:
    print("missing")

class PosOnly:
    def put(self, /, value, **kw):
        return value + kw["self"]

def supplied_receiver(obj, value):
    return obj.put(value + 1, self=3)

print(supplied_receiver(PosOnly(), 4))
try:
    supplied_receiver(Box(), 4)
except TypeError:
    print("duplicate receiver")

def boom():
    raise ValueError("argument")

try:
    Box().put(boom(), scale=2)
except ValueError:
    print("argument failure")
'''


def _body(text, name):
    match = re.search(r"(?m)^define[^\n]*@user_loaded_keyword_" + re.escape(name) + r"\([^\n]*\)[^\n]*\{\n(.*?)^\}", text, re.M|re.S)
    assert match is not None, name
    return match[1]


def test_simple_keyword_route_uses_owned_loaded_target(tmp_path):
    source = tmp_path / "loaded_keyword.py"
    ir = tmp_path / "loaded_keyword.ll"
    source.write_text(PROGRAM)
    pipeline.compile_python(str(source), str(ir), backend="self", emit_llvm_only=True, ir_scaffold_mode="on")
    text = ir.read_text()
    for name in ('dynamic','known','chained'):
        body = _body(text, name)
        assert re.search(r"\bcall\b[^\n]*@py_obj_load_method\(", body)
        assert re.search(r"\bcall\b[^\n]*@py_obj_call_keywords_borrowed_roots\([^\n]*, ptr null\)", body)
        assert not re.search(r"\bcall\b[^\n]*@py_(?:dict|tuple)_", body)
    body = _body(text, 'ordered')
    assert '@py_obj_load_method_snapshot(' in body
    assert re.search(r"@py_obj_call_keywords_borrowed_roots\([^\n]*, ptr %[^,\n]*snapshot[^,\n]*\)", body)
    body = _body(text, 'unpacked')
    assert '@py_obj_getattr(' in body
    assert '@py_obj_call_method_snapshot(' not in body


@pytest.mark.integration
def test_loaded_keyword_route_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "loaded_keyword.py"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)],capture_output=True,timeout=30,check=True)
    output = tmp_path / "loaded_keyword"
    python_program_compiler(str(source),str(output),backend="self",runtime_archive=str(pcc_runtime_archive),ir_scaffold_mode="on")
    result = subprocess.run([str(output)],capture_output=True,timeout=30)
    assert (result.returncode,result.stdout,result.stderr)==(0,expected.stdout,b"")


@pytest.mark.integration
def test_native_snapshot_retains_lookup_time_signature(tmp_path, threaded_pcc_runtime_archive):
    from pathlib import Path
    import os
    from tests.owned_c_execution import compile_owned_c_with_runtime
    source=Path(__file__).resolve().parents[2]/"tests/fixtures/native/loaded_method_snapshot.c"
    output=tmp_path/"snapshot"
    compile_owned_c_with_runtime(source,output,runtime_archive=threaded_pcc_runtime_archive)
    for debug in (None,"1"):
        env=dict(os.environ,PATH="/nonexistent",PCC_GC_REFCOUNT_PROVENANCE_PROBE="2")
        env.pop("PCC_DEBUG_RUNTIME",None)
        if debug is not None:env["PCC_DEBUG_RUNTIME"]=debug
        result=subprocess.run([str(output)],env=env,capture_output=True,timeout=60)
        assert (result.returncode,result.stdout,result.stderr)==(0,b"snapshot, legacy, malformed: exact\n",b"")
