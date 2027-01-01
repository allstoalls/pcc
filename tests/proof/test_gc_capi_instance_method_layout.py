"""Actual C API wrapper allocation and GC visitor agree on a non-type owner slot."""
import ast
from pathlib import Path
from tests.python.runtime_body_model import load_functions

ROOT=Path(__file__).resolve().parents[2]/"pcc"/"runtime"/"py"
SOURCE=ROOT/"py_capi_type_descriptor_runtime.py"


def test_instance_method_keeps_type_and_visits_callable_as_owned_field():
    tree=ast.parse(SOURCE.read_text())
    definition=next(n.value for n in tree.body if isinstance(n,ast.Expr)
        and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Name)
        and n.value.func.id=="define_global_struct_words"
        and isinstance(n.value.args[0],ast.Constant) and n.value.args[0].value=="PyInstanceMethod_Type")
    basic=ast.literal_eval(definition.args[6])
    kind,obj,func,ctx=1024,4096,8192,12288
    globals_={"PyInstanceMethod_Type":kind,"pcc_gc_config_initialized":2048,
        "pcc_gc_backend_selected":2056,"pcc_diagnostics_runtime_log_fast_state":2064}
    memory={kind+40:basic,kind+48:0,kind+176:0x1000|0x4000,2048:1,
            ctx:1,ctx+8:0,ctx+24:obj}
    references={func:1}
    allocations=[]
    visits=[]
    def load(base,offset):return memory.get(base+offset,0)
    def store(base,offset,value):memory[base+offset]=value
    def allocate(size,tag,flags):
        allocations.append(size)
        for off in range(0,size,8):store(obj,off,0)
        return obj
    sentinel=333
    ns=dict(ptr_is_null=lambda p:p==0,ptr_eq=lambda a,b:a==b,ptr_add=lambda p,o:p+o,
        global_addr=lambda n:globals_[n],load_i64=load,load_i32=load,load_ptr=load,store_ptr=store,
        PyCallable_Check=lambda value:1,pcc_capi_type_to_value=lambda value:value,
        _cext_tag_for_type=lambda t:65536,pcc_gc_alloc=allocate,pcc_capi_type_is_gc=lambda t:1,
        py_gc_track=lambda p:None,py_gc_backend=lambda:0,null=lambda:0,
        py_incref=lambda p:references.__setitem__(p,references.get(p,0)+1) if p==func else None,
        py_decref=lambda p:references.__setitem__(p,references.get(p,0)-1) if p==func else None,
        function_addr=lambda name:sentinel if name=="pcc_capi_visit_cext_object_slot_ref" else 444,
        call_void_ptr_i64_ptr=lambda cb,slot,role,arg:visits.append((slot,role)))
    load_functions(ROOT/"py_capi_type_runtime.py",{"PyType_GenericAlloc","pcc_capi_type_alloc_untracked"},ns,local_helpers=False)
    load_functions(ROOT/"py_obj.py",{"pcc_gc_store_ptr","pcc_gc_load_ptr"},ns,local_helpers=False)
    load_functions(ROOT/"py_capi_visit_runtime.py",{"pcc_capi_visit_slot"},ns,local_helpers=False)
    load_functions(SOURCE,{"PyInstanceMethod_New","_im_traverse","_im_clear"},ns,local_helpers=False)
    assert ns["PyInstanceMethod_New"](func)==obj
    ns["_im_traverse"](obj,sentinel,ctx)
    actual=(allocations,memory[obj+16],visits,references[func])
    assert actual==([32],kind,[(obj+24,1)],2),actual
    ns["_im_clear"](obj)
    assert memory[obj+16]==kind and memory[obj+24]==0 and references[func]==1


def test_instance_method_ownership_source_current():
    from pcc.proof import extract_instance_method_ownership as extract
    assert extract.translate()==Path(extract.__file__).with_name("instance_method_ownership_source.py").read_text()


def test_independent_instance_method_ownership(tmp_path):
    import subprocess
    import sys
    from pcc.proof import extract_instance_method_ownership as extract
    proof=Path(extract.__file__).with_name("gc_instance_method_ownership.py")
    cert=tmp_path/"instance-method-ownership.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(proof)],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=1800)
        assert result.returncode==0,(result.stdout,result.stderr)
