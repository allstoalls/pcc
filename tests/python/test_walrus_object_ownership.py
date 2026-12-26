"""A walrus binding keeps its own reference after the truth test consumes a temporary."""
import os
from pathlib import Path
import subprocess
import pytest


@pytest.mark.parametrize("expression", ['re.match(r"(?P<word>[a-z]+)", "alpha")', 'pattern.match("alpha")', 'pattern.match((" alpha ").strip())'])
def test_walrus_match_survives_truth_test_and_collection(tmp_path: Path, pcc_runtime_archive, expression):
    from pcc.frontends.python.pipeline import compile_python
    source = tmp_path / "walrus_match.py"
    source.write_text('''import re
import gc
from pcc.extern import extern, c_int64
pattern = re.compile(r"(?P<word>[a-z]+)")

def exercise():
    if match := MATCH_EXPRESSION:
        gc.collect()
        print(match.group("word"))
    else:
        raise RuntimeError("match lost")
exercise()
'''.replace("MATCH_EXPRESSION", expression))
    binary = tmp_path / "walrus_match"
    compile_python(str(source), str(binary), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        ran = subprocess.run([str(binary)], env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
                             capture_output=True, text=True, timeout=15)
        assert ran.returncode == 0, f"GC{backend}: " + ran.stdout + ran.stderr
        assert ran.stdout.strip() == "alpha"


def test_walrus_borrowed_aliases_rebinding_and_truth_failure(tmp_path: Path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    source = tmp_path / "walrus_aliases.py"
    source.write_text('''import gc
released = []
class Probe:
    def __init__(self, label: str):
        self.label = label
    def __bool__(self):
        gc.collect()
        if self.label == "throws":
            raise ValueError("truth failed")
        return False
    def __del__(self):
        released.append(self.label)
def exercise(value):
    if value := Probe("false"):
        raise RuntimeError("wrong truth value")
    if value.label != "false":
        raise RuntimeError("parameter binding lost")
    anchor = [7]
    if borrowed := anchor:
        anchor = []
        gc.collect()
        if borrowed[0] != 7:
            raise RuntimeError("borrowed value lost")
    alias = (other := [8])
    other = []
    gc.collect()
    if alias[0] != 8:
        raise RuntimeError("expression result lost")
    left = right = [9]
    left = []
    gc.collect()
    if right[0] != 9:
        raise RuntimeError("chained binding lost")
    try:
        if bad := Probe("throws"):
            pass
    except ValueError:
        pass
    if bad.label != "throws":
        raise RuntimeError("raising truth test lost binding")
def main():
    exercise([11])
    gc.collect()
    print(sorted(released))
main()
''')
    binary = tmp_path / "walrus_aliases"
    compile_python(str(source), str(binary), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        ran = subprocess.run([str(binary)], env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
                             capture_output=True, text=True, timeout=15)
        assert ran.returncode == 0, f"GC{backend}: " + ran.stdout + ran.stderr
        assert ran.stdout.strip() == "['false', 'throws']"


@pytest.mark.parametrize("extra", ("", ", **{}"))
def test_walrus_call_operand_publishes_before_rebinding(tmp_path, pcc_runtime_archive, extra):
    from pcc.frontends.python.pipeline import compile_python
    import sys

    source = tmp_path / "walrus_call.py"
    source.write_text('''import gc
class Probe:
    def __init__(self, label):
        self.label=label
def inspect(a,b):
    gc.collect()
    print(a.label,b.label,a is b)
    return b
class Receiver:
    def method(self,a,b):
        return inspect(a,b)
def invoke(fn,x):
    result=fn(x,(x:=Probe("new"))EXTRA)
    return result is x
def invoke_method(obj,x):
    result=obj.method(x,(x:=Probe("new"))EXTRA)
    return result is x
print(invoke(inspect,Probe("old")))
print(invoke_method(Receiver(),Probe("old")))

def inspect_list(a,b):
    gc.collect()
    print(a,b,a is b)
    return b

def list_operands(fn):
    x = [1]
    alias = [2]
    result = fn(x,(x:=alias)EXTRA)
    print(result is x, x is alias)
    result = fn(x,(x:=[3])EXTRA)
    print(result is x)

def identity(a):
    gc.collect()
    return a

def nested(fn):
    x = [4]
    y = [5]
    result = fn((x:=(y:=[6]))EXTRA)
    print(result is x, x is y)

def fail():
    gc.collect()
    raise ValueError("later argument")

def fail_after_binding(fn):
    x = [7]
    try:
        fn((x:=[8]),fail()EXTRA)
    except ValueError as e:
        print(str(e), x)

def scalar(fn):
    n = 1
    print(fn((n:=2)EXTRA), n)
    print(fn((n:=3)EXTRA), n)

list_operands(inspect_list)
nested(identity)
fail_after_binding(inspect_list)
scalar(identity)
'''.replace('EXTRA', extra))
    binary = tmp_path / ("walrus_call.exe" if sys.platform == "win32" else "walrus_call")
    compile_python(str(source),str(binary),backend="self",ir_scaffold_mode="on",runtime_archive=str(pcc_runtime_archive))
    expected = subprocess.run([sys.executable,str(source)],capture_output=True,text=True,check=True,timeout=30)
    actual = subprocess.run([str(binary)],capture_output=True,text=True,check=True,timeout=30)
    assert (actual.stdout,actual.stderr)==(expected.stdout,"")
