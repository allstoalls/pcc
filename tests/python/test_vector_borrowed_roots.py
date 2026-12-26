"""Private local input roots are not transferred or registered as stable parameters."""
import os
import re
import subprocess
import sys
import pytest
from pcc.frontends.python.pipeline import compile_python_multi

PROGRAM = """import gc
def plain(a,b):
    gc.collect()
    return a is b
def default(a,b=5):
    return a+b
class C:
    def method(self,a,b):
        gc.collect()
        return a is b
    def fallback(self,a,b=9):
        return a+b
    def zero(self):
        gc.collect()
        return 19
    def __call__(self,a,b):
        return a is b
def invoke(fn,x):
    y=x
    result=fn(x,y)
    unpacked=fn(x,y,**{})
    assert result == unpacked
    return result and x is y
def invoke_literal(fn,x):
    return fn(x,1),x
def invoke_method_literal(obj,x):
    return obj.fallback(1,x),x
print(invoke_literal(default,4))
print(invoke_method_literal(C(),5))
def invoke_zero(obj):
    return obj.zero()
def invoke_owned(obj,x):
    return obj.method(x,[1])
def invoke_complex(obj,x):
    return obj.fallback((x:=4),x)
print(invoke_zero(C()))
print(invoke_owned(C(),[1]))
print(invoke_complex(C(),8))
class Shadow:
    pass
shadow=Shadow()
shadow.zero=lambda:23
shadow.method=lambda a,b:(a,b)
print(invoke_zero(shadow))
print(invoke_owned(shadow,[2]))
class Upper:
    def upper(self):
        return "custom"
def invoke_upper(obj):
    return obj.upper()
print(invoke_upper(Upper()))
print(invoke_upper("native"))
def bad_arg():
    raise ValueError("arg")
failure_drops=[]
class Drop:
    def __init__(self, name):
        self.name = name
    def __del__(self):
        if self.name.startswith("fail-"):
            failure_drops.append(self.name)
        else:
            print("drop", self.name)
class DropSink:
    def method(self,a,b):
        print("sink")
    def failure(self,a,b):
        raise ValueError("callback")
    def defaults(self,a,b,c=3):
        print("default", c)
def invoke_drop(obj):
    obj.method(Drop("left"),Drop("right"))
def invoke_drop_failure(obj):
    obj.failure(Drop("fail-left"),Drop("fail-right"))
def invoke_drop_defaults(obj):
    obj.defaults(Drop("default-left"),Drop("default-right"))
invoke_drop(DropSink())
try:
    invoke_drop_failure(DropSink())
except ValueError as e:
    print(str(e))
gc.collect()
assert sorted(failure_drops)==["fail-left","fail-right"]
print(failure_drops)
invoke_drop_defaults(DropSink())
def invoke_bad(obj):
    return obj.method(1,bad_arg())
try:
    invoke_bad(C())
except ValueError as e:
    print(str(e))

def invoke_default(fn,x):
    return fn(x),x
def invoke_method(obj,x):
    y=x
    result=obj.method(x,y)
    return result and x is y
def invoke_method_default(obj,x):
    return obj.fallback(x),x
def raise_(a,b):
    raise ValueError("bad")
def check_error(fn,x):
    try:
        fn(x,x)
    except ValueError as e:
        return str(e),x
v=[1,2]
print(invoke(plain,v))
print(invoke(C(),v))
print(invoke(C().method,v))
print(invoke_default(default,2))
print(invoke_method(C(),v))
print(invoke_method_default(C(),2))
print(check_error(raise_,v))
c=C()
c.method=plain
print(invoke_method(c,v))
class NonFunction:
    def __call__(self,a,b):
        gc.collect()
        return a is b
c.method=NonFunction()
print(invoke_method(c,v))
C.method=lambda self,a,b: a is b
print(invoke_method(C(),v))
def capture(fn,x):
    def mutate():
        nonlocal x
        x=[3]
        return x
    y=fn(x,mutate())
    return y,x
print(capture(plain,v))
def walrus(fn,x):
    y=fn(x,(x:=[4]))
    return y,x
print(walrus(plain,v))
def reassign_result(fn,x):
    x=fn(x,x)
    return x
print(reassign_result(plain,v))
def keywords(fn,x):
    return fn(a=x,b=x)
print(keywords(plain,v))
def generator(fn,x):
    yield fn(x,x)
print(list(generator(plain,v)))
class Appendable:
    def __init__(self):
        self.values=[]
    def append(self,item):
        self.values.append(item)
def rebind_receiver(fn,x):
    x.append(1)
    fn(x,x)
    x=Appendable()
    fn(x,x)
    x.append(2)
    return x.values
print(rebind_receiver(plain,[]))
def invoke_boxed(fn,x):
    return fn(x,x)
def boxed_capture(x):
    def rebind():
        nonlocal x
        x=[99]
        gc.collect()
    def consume(a,b):
        rebind()
        return a is b,a
    result=invoke_boxed(consume,x)
    return result,x
print(boxed_capture([8]))
def callback_rebind(x):
    def rebind():
        nonlocal x
        x=[17]
        gc.collect()
    def execute(a,b):
        rebind()
        return a is b,a
    return execute(x,x),x
print(callback_rebind([9]))
class CapturedMethod:
    def invoke(self,fn,x):
        def rebind():
            nonlocal x
            x=[99]
            gc.collect()
        result=fn(x,1)
        rebind()
        return result,x
print(CapturedMethod().invoke(lambda a,b:(a,b),[12]))
try:
    try:
        raise KeyError("outer")
    finally:
        print(invoke(plain,v))
except KeyError as e:
    print(str(e))
"""

def test_borrowed_positional_locals_ir(tmp_path):
    src=tmp_path/"main.py"
    src.write_text("def invoke(fn,x):\n    y=x\n    return fn(x,y)\ndef method(obj,x):\n    y=x\n    return obj.method(x,y)\ndef mixed(fn,x):\n    return fn(x,(x:=[3]))\ndef keyword(fn,x):\n    return fn(x,b=x)\ndef literal(fn,x):\n    return fn(x,1)\ndef method_literal(obj,x):\n    return obj.method(\"tag\",x)\ndef method_zero(obj):\n    return obj.zero()\ndef method_complex(obj,x):\n    return obj.method(x,[1])\n")
    out = tmp_path / "main.ll"
    compile_python_multi([str(src)], str(out), emit_llvm_only=True,
                         entry_module="main", module_names=["main"])
    text = out.read_text()
    for name in ("invoke", "method", "mixed", "keyword", "literal", "method_literal",
                 "method_zero", "method_complex"):
        body = re.search(r"define[^\n]+@user_main_" + name + r"\([^\n]*\{(.*?)\n\}", text, re.S)
        assert body is not None
        assert ("@py_obj_call_vector_borrowed_roots" in body[1]) == (
            name in ("invoke", "method", "literal", "method_literal"))
        assert ("@py_obj_call_loaded_method_owned_roots" in body[1]) == (
            name in ("method_zero", "method_complex"))
        if name == "mixed":
            assert "@py_obj_call_value_roots(" in body[1]
        if name == "keyword":
            assert "@py_obj_call_keywords_borrowed_roots(" in body[1]


@pytest.mark.integration
@pytest.mark.parametrize("audit", ("0", "2"))
def test_borrowed_positional_locals_native(tmp_path, threaded_pcc_runtime_archive, audit):
    src = tmp_path / "main.py"
    src.write_text(PROGRAM)
    out=tmp_path/("native.exe" if sys.platform=="win32" else "native")
    compile_python_multi([str(src)],str(out),entry_module="main",module_names=["main"],backend="self",ir_scaffold_mode="on",runtime_archive=str(threaded_pcc_runtime_archive))
    expected=subprocess.run([sys.executable,str(src)],capture_output=True,text=True,timeout=120)
    actual=subprocess.run([str(out)],capture_output=True,text=True,timeout=120,env=dict(os.environ, PATH="/nonexistent", PCC_GC_REFCOUNT_PROVENANCE_PROBE=audit))
    assert expected.returncode==0,expected.stderr
    assert (actual.returncode,actual.stdout,actual.stderr)==(0,expected.stdout,"")
