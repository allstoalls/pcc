"""Exercise the actual linked open/destructor dispatch without calling fclose."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest


ROOT=Path(__file__).resolve().parents[2]
SOURCE=ROOT/"pcc/stdlib/_io.py"


def linked_source_model():
    tree=ast.parse(SOURCE.read_text())
    ns={}
    calls=[]
    errors=[]

    class Binary:
        closed=False
        detached=False
        def __init__(self,busy):
            self.busy=busy
        def close(self):
            calls.append(("ordinary close",self.busy))
            # A busy lower's physical close is deliberately intercepted.
            if not self.busy:
                self.closed=True

    class Text:
        _native_close_owner=False
        _native_gc_owner=False
        _detached=False
        def __init__(self,buffer,*args):
            if getattr(self,"_buffer",None) is not buffer:
                self._native_gc_owner=False
            self._buffer=buffer
        @property
        def closed(self):
            return self._buffer.closed
        def _check(self):
            pass
        def close(self):
            self._buffer.close()

    def reserve(binary,wrapper):
        assert wrapper._buffer is binary
        calls.append(("native reservation",binary.busy))
        if getattr(binary,"error",None) is not None:
            raise binary.error
        if not binary.busy:
            wrapper.close()

    ns.update(TextIOWrapper=Text,_native_linked_close=reserve,
              sys=SimpleNamespace(_report_unraisable=lambda *args:errors.append(args)))

    def get(name,cls=None):
        scope=tree if cls is None else next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name==cls)
        node=next((x for x in scope.body if isinstance(x,ast.FunctionDef) and x.name==name),None)
        if node is None:
            return None
        exec(compile(ast.Module(body=[node],type_ignores=[]),str(SOURCE),"exec"),ns)
        return ns[name]

    finalizer=get("__del__","_IOBase")
    ns["_IOBase"]=SimpleNamespace(__del__=finalizer,_finalize_close=get("_finalize_close","_IOBase"))
    Text._native_gc_close=get("_native_gc_close","TextIOWrapper")
    return Binary,Text,get("_open_text"),get("__del__","TextIOWrapper"),calls,errors


@pytest.mark.parametrize("busy",[True,False])
def test_linked_open_finalizer_reserves_native_lower(busy):
    Binary,_,open_text,finalize,calls,errors=linked_source_model()
    binary=Binary(busy)
    wrapper=open_text(binary,"r",False,"cp1252","strict",None)
    finalize(wrapper)
    expected=[("native reservation",busy)]
    if not busy:
        expected.append(("ordinary close",False))
    assert calls==expected
    assert binary.closed is not busy
    assert wrapper._finalizing and not errors


def test_direct_text_wrapper_and_native_parent_keep_existing_dispatch():
    Binary,Text,_,finalize,calls,errors=linked_source_model()
    ordinary=Text(Binary(False))
    finalize(ordinary)
    assert calls==[("ordinary close",False)]
    recoded=Text(Binary(False))
    recoded._native_close_owner=True
    finalize(recoded)
    assert calls==[("ordinary close",False)]
    assert not errors

def test_closed_or_failed_native_finalizer():
    Binary,_,open_text,finalize,calls,errors=linked_source_model()
    closed=Binary(False)
    closed.closed=True
    finalize(open_text(closed,"r",False,"cp1252","strict",None))
    assert not calls and not errors
    binary=Binary(True)
    binary.error=RuntimeError("close reservation failed")
    finalize(open_text(binary,"r",False,"cp1252","strict",None))
    assert calls==[("native reservation",True)]
    assert len(errors)==1 and errors[0][0] is binary.error
    assert not binary.closed

def test_open_marker_scoped_to_original_buffer():
    Binary,Text,open_text,finalize,calls,errors=linked_source_model()
    original=Binary(True)
    wrapper=open_text(original,"r",False,"cp1252","strict",None)
    Text.__init__(wrapper,original)
    assert wrapper._native_gc_owner
    replacement=Binary(False)
    Text.__init__(wrapper,replacement)
    assert not wrapper._native_gc_owner
    finalize(wrapper)
    assert calls==[("ordinary close",False)] and not errors
