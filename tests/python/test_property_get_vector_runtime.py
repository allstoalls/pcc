"""Test the exact property descriptor runtime owner, before native qualification."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest
from py_class_sources import joined_source_path


def _model(*, handled=True, pending=False, missing=False, class_access=False, result="result"):
    owner = joined_source_path(Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_class.py")
    nodes = [n for n in ast.parse(owner.read_text()).body
             if isinstance(n, ast.FunctionDef)
             and n.name in ("_descriptor_call_get", "_descriptor_function_call")]
    calls = []
    desc, obj, func, none = "descriptor", "instance", "function", "None"
    property_tag, function_tag = 100, 101
    def load_i32(o, offset):
        return property_tag if o == desc else function_tag
    def vector(f, receiver, args, count, out):
        assert count == 0
        calls.append(("vector", f, receiver, args))
        out[0] = int(handled)
        return result if handled else None
    def tuple_new(n):
        calls.append(("tuple", n))
        return [None] * n
    def generic(f, args, kwargs):
        calls.append(("generic", f, tuple(args), kwargs))
        return result
    ns = dict(
        null=lambda: None, ptr_is_null=lambda x: int(x is None),
        is_tagged_int=lambda _: 0, load_i32=load_i32,
        PYOBJECTHEADER_TYPE_TAG_OFFSET=8, PY_TYPE_CLASSMETHOD=102,
        PY_TYPE_STATICMETHOD=103, PY_TYPE_PROPERTY=property_tag,
        PY_TYPE_FUNC=function_tag, PYPROPERTYOBJECT_FGET_OFFSET=16,
        PYSTATICMETHODOBJECT_FUNC_OFFSET=24,
        C_POINTER_SIZE=8,
        ptr_add=lambda p, i: (p, i),
        store_ptr=lambda p, i, x: p.__setitem__(i // 8, x),
        load_ptr=lambda p, i: p[i // 8],
        pcc_gc_load_ptr=lambda o, p: None if missing else func,
        global_load_ptr=lambda _: none,
        ptr_eq=lambda a,b: int(a==b),
        py_incref=lambda x: calls.append(("retain",x)),
        py_decref=lambda x: calls.append(("release",x)),
        py_raise_owned=lambda x: calls.append(("raise",x)),
        py_exc_new=lambda tag,msg:(tag,msg),
        cstr=lambda x:x,
        py_err_occurred=lambda: int(pending),
        stack_alloc=lambda n: [0] * (n // 8),
        load_i64=lambda p,i:p[0],
        store_i64=lambda p,i,x:p.__setitem__(0,x),
        py_func_try_vector_call_method_roots=vector,
        py_tuple_new=tuple_new,
        py_tuple_set_item=lambda a,i,x:a.__setitem__(i,x),
        py_obj_call=generic,
        _class_require_result=lambda out,*args:out,
        _descriptor_method=lambda *args:None,
        _is_extension_value=lambda _: False,
    )
    exec(compile(ast.fix_missing_locations(ast.Module(nodes,type_ignores=[])),
                 str(owner),"exec"),ns)
    return ns["_descriptor_call_get"](desc,none if class_access else obj,"owner"),calls


def test_property_vector_hit_skips_argument_tuple():
    out,calls = _model()
    assert out=="result"
    assert ("vector","function","instance",None) in calls
    assert not any(c[0] in ("tuple","generic") for c in calls)


def test_property_vector_decline_keeps_single_generic_call():
    out,calls = _model(handled=False)
    assert out=="result"
    assert calls.count(("vector","function","instance",None))==1
    assert calls.count(("tuple",1))==1
    assert calls.count(("generic","function",("instance",),"None"))==1


def test_property_class_access_and_pending_exception_preserve_old_path():
    out,calls = _model(class_access=True)
    assert out=="descriptor" and calls==[("retain","descriptor")]
    out,calls = _model(pending=True)
    assert out=="result" and not any(c[0]=="vector" for c in calls)
    assert calls.count(("tuple",1))==1


def test_property_vector_raised_error_is_not_retried():
    out,calls = _model(result=None)
    assert out is None
    assert calls.count(("vector","function","instance",None))==1
    assert not any(c[0] in ("tuple","generic") for c in calls)
