"""Rejected caller-owned storage and static image publication controls."""
from pathlib import Path
import subprocess
import sys
import pytest
from pcc.proof import extract_gc_external_admission as extract
from tests.python.runtime_body_model import load_functions

def test_projection():
    assert extract.translate()==Path(extract.__file__).with_name("gc_external_admission_source.py").read_text()

@pytest.mark.parametrize("var",[False,True])
@pytest.mark.parametrize("registration",[-1,0,1])
def test_actual_init_caller_owns_body(var,registration):
    body=128;ty=256;events=[]
    env=dict(ptr_is_null=lambda p:int(p==0),null=lambda:0,
             pcc_capi_cext_tag_for=lambda _:99,PY_FLAG_GC_MALLOC_ALLOC=262144,
             store_i64=lambda p,o,v:events.append(("i64",p,o,v)),
             store_i32=lambda p,o,v:events.append(("i32",p,o,v)),
             store_ptr=lambda p,o,v:events.append(("ptr",p,o,v)),
             pcc_gc_pointer_register=lambda p:events.append(("register",p)) or registration,
             load_i64=lambda p,o:64 if o==40 else 8,
             free=lambda p:events.append(("free",p)))
    name="PyObject_InitVar" if var else "PyObject_Init"
    load_functions(extract.ROOT/"py_capi_object_attr_runtime.py",{name},env)
    result=env[name](body,ty,3) if var else env[name](body,ty)
    assert events[:4]==[("i64",body,0,1),("i32",body,8,99),
                          ("i32",body,12,262144),("register",body)]
    if registration<0:
        assert result==0 and len(events)==4
    else:
        assert result==body and events[4:]==([("i64",body,24,3)] if var else [("ptr",body,16,ty)])
    assert not any(e[0]=="free" for e in events)

@pytest.mark.parametrize("registration",[-1,0,1])
def test_actual_static_header_count_not_published_on_failure(registration):
    p=128;events=[]
    env=dict(ptr_is_null=lambda p:int(p==0),is_tagged_int=lambda p:p&1,
             load_i32=lambda *a:8,PYOBJECTHEADER_FLAGS_OFFSET=12,PY_FLAG_IMMORTAL=8,
             atomic_load_i64=lambda *a:p,ptr_to_int=lambda p:p,
             pcc_gc_pointer_register=lambda p:events.append("register") or registration,
             pcc_platform_abort=lambda:events.append("abort"),
             atomic_store_i64=lambda *a:events.append("publish"))
    load_functions(extract.ROOT/"py_capi_core_runtime.py",{"pcc_capi_publish_static_header"},env)
    env["pcc_capi_publish_static_header"](p)
    assert events==["register","abort" if registration<0 else "publish"]

@pytest.mark.parametrize("registration",[-1,0,1])
def test_actual_literal_record_after_registration(registration):
    events=[]
    env=dict(pcc_gc_pointer_register=lambda p:events.append("register") or registration,
             _static_literal_record=lambda p:events.append("record"))
    load_functions(extract.ROOT/"py_gc_backend.py",{"pcc_gc_pointer_register_static_literal"},env)
    assert env["pcc_gc_pointer_register_static_literal"](128)==registration
    assert events==(["register"] if registration<0 else ["register","record"])


def test_independent_external_registration_and_image_geometry(tmp_path):
    proof = Path(extract.__file__).parent
    cert = tmp_path / "external-admission.cert"
    modules = [str(proof / name) for name in (
        "gc_external_admission.py", "gc_static_image_geometry.py")]
    for command in (["-m", "pcc.proof", "export", str(cert), *modules],
                    ["-m", "pcc.proof.recheck", str(cert)]):
        run = subprocess.run([sys.executable, *command], capture_output=True,
                             text=True, timeout=360)
        assert run.returncode == 0, (run.stdout, run.stderr)


@pytest.mark.parametrize("place",[0,63,64,127,128])
@pytest.mark.parametrize("registration",[-1,1])
def test_actual_ascii_ready_bit_only_after_registration(place,registration):
    events=[]
    base=4096;bits=8192
    env=dict(ptr_add=lambda a,b:a+b,global_addr=lambda n:base if n=="pcc_ascii_image_chars" else bits,
        logical_shift_right_i64=lambda x,n:x>>n,atomic_load_i64=lambda *a:0,
        pcc_gc_pointer_register=lambda p:events.append(("register",p)) or registration,
        null=lambda:0,atomic_rmw_i64=lambda op,p,o,mask,order:events.append((op,p,o,mask,order)))
    load_functions(extract.ROOT/"freestanding_ascii_chars.py",{"image_at"},env)
    result=env["image_at"](place);address=base+place*48
    assert events[0]==("register",address)
    if registration<0:
        assert result==0 and len(events)==1
    else:
        assert result==address
        assert events[1]==("or",bits,(place>>6)*8,1<<(place&63),"release")
