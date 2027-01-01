"""Bind the registered foreign NEW result lane before extension unlock."""
import ast
import hashlib
import sys
from pathlib import Path
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
POLICY=ROOT.parents[1]/"frontends/python/runtime_object_step.py"
PINS={
    "py_capi_method_entry.py":{
        "pcc_capi_method_call_entry":"29cd18b2dd890f1ab26972d81c5f5843c37741dcfdc547e91a2fa2a59410b194",
        "pcc_capi_method_invoke_into":"87aec2a79f32857f1142b71dc844766be40176c53238fa697ee95ebb2338ff82",
    },
    "py_capi_method_call_runtime.py":{
        "_method_body":"585ab118441ca003b4eb7d8a56be7fd7bb2e269979a769f6c35156dfa4bbfc0f",
        "_method_adopt":"c110cdae84f5c61308a9aa3f0c5ee18e6ab62ffcbcec6d1380146d7b24b4acaa",
        "pcc_capi_method_call_into":"ffcfef22df0ce5ca8891e5802e1536a961d0b156f57af030e2de09d58bc799c3",
        "_method_finish":"f9fc4591e3c001e25bceb8ce71f70cc22665954c4b613e91b8fe0b777fe9ff0c",
    },
    "freestanding_extension_lock.py":{
        "pcc_extension_lock_leave":"079e1a3020bc8d983923ca19b3aad5abb5d56cb5de6077eadff8cea8f8d2bb65",
        "pcc_extension_lock_release":"5546f1f0fe3783d6a609ac7e569fa6ca039bef70923322ea7ef3bed67c37a0c3",
    },
    "freestanding_gc_frame_registry.py":{
        "pcc_gc_note_frame_enter_local_checked":"cd5c6f432d4a5790cecb9ce69d7b6ee7aefac1c31008acc03e4f4edb5cfeefd6",
        "pcc_gc_note_frame_leave_local":"7394d50b090deb3627a5c878666f540e6bb99dba96941ff3fd2bb25b57d7c11f",
    },
}
def translate(root=ROOT,policy=POLICY):
    for f,pins in PINS.items():
        tree=ast.parse((Path(root)/f).read_text())
        validate_bindings(tree,{n:("function",n) for n in pins})
        for n,h in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=h:
                raise ValueError("unsupported method result source: "+n)
        if f=="py_capi_method_entry.py":
            validate_bindings(tree,{n:("pcc.unsafe",n) for n in ("store_ptr","stack_alloc","define_global_i32","memset")})
            for n,args,ret in (
                ("pcc_thread_no_park_enter","()","c_void"),("pcc_thread_no_park_exit","()","c_void"),
                ("pcc_extension_lock_leave","(c_int64,)","c_void"),
                ("pcc_capi_is_type_object_value","(c_ptr,)","c_int64"),
            ):
                want=normalized(ast.parse(f'{n} = extern("{n}",{args},{ret})').body[0])
                if sum(normalized(s)==want for s in tree.body)!=1:raise ValueError("unexpected result ABI "+n)
            for statement in ('_METHOD_SLOT_COUNT = 16','define_global_i32("pcc_capi_method_owned_map",16)'):
                if sum(normalized(s)==normalized(ast.parse(statement).body[0]) for s in tree.body)!=1:raise ValueError("unexpected owned result frame")
        if f=="py_capi_method_call_runtime.py":
            for statement in ('_METHOD_RESULT = 0','_METHOD_SLOT_COUNT = 16'):
                if sum(normalized(s)==normalized(ast.parse(statement).body[0]) for s in tree.body)!=1:raise ValueError("unexpected managed result offset")
    tree=ast.parse(Path(policy).read_text())
    assignments=[s for s in tree.body if isinstance(s,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="_NO_IMPLICIT_POLL_MODULES" for t in s.targets)]
    if len(assignments)!=1 or not isinstance(assignments[0].value,ast.Tuple) or sum(isinstance(x,ast.Constant) and x.value=="py_capi_method_entry" for x in assignments[0].value.elts)!=1:
        raise ValueError("method entry lost no-implicit-poll policy")
    return '''"""Source method result publication before extension unlock.

The activation registers its 16 owning slots, slot zero is the managed
result lane, and the explicit no-park interval publishes the foreign
NEW result before a possibly yielding extension-lock leave. Native
type values use a separate raw cell. This model assumes successful
registration, valid classification and foreign NEW ownership.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.memory import Memory,Ptr,Link,put

def at_unlock(m:Memory,managed:Ptr,raw:Ptr,value:Ptr,native_type:Bool)->Memory:
    return put(m,raw,0,Link(value)) if native_type else put(m,managed,0,Link(value))

def managed_slot()->Nat:
    return 0

def owner_slots()->Nat:
    return 16
'''

if __name__=="__main__":
    sys.stdout.write(translate(Path(sys.argv[1]),Path(sys.argv[2])) if len(sys.argv)>2 else translate())
