"""Bind the actual role-2 class-slot reload/clear and selected debit."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract_class_slot_roles,extract_gc_deferred_clear_branch
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract_class_slot_roles.ROOT)
PINS={
    "py_obj.py":{"pcc_gc_load_ptr":"b1761e545ba93cce39b8bf47cf1234fd5cbf8e67521da42678adbb16fb40ad27"},
    "freestanding_gc_cycle_collector.py":{
        "_dealloc_unreachable":"adb5e3d3f5667665ddb8b179f6dc981978d7cb6a0f38ddf648721132ca40d92c",
        "_collect":"8e804b69b2c7d7ee9c52a3138eb42d2fea6df9b16d591fc69f3f74cdf7634bf8",
    },
}


def translate(root=ROOT):
    root=Path(root)
    # Exact instance constructor, full/sliced visitor, typed terminal
    # deallocator, and the byte-16 class-slot ABI are bound by this gate.
    extract_class_slot_roles.translate(root)
    # Exact checked py_decref and its stopped last-owner transfer.
    extract_gc_deferred_clear_branch.translate(root)
    for filename,rows in PINS.items():
        tree=ast.parse((root/filename).read_text())
        validate_bindings(tree,{name:("function",name) for name in rows})
        for name,digest in rows.items():
            if hashlib.sha256(normalized(function(tree,name)).encode()).hexdigest()!=digest:
                raise ValueError("unsupported instance class handoff: "+name)
    create=ast.parse((root/"py_class_create.py").read_text())
    validate_bindings(create,{n:("pcc.unsafe",n) for n in ("ptr_add","store_ptr","ptr_is_null","null")})
    for text in ('pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)',
                 'py_decref = extern("py_decref", (c_ptr,), c_void)'):
        wanted=normalized(ast.parse(text).body[0])
        if sum(normalized(node)==wanted for node in create.body)!=1:
            raise ValueError("changed instance class debit ABI")
    obj=ast.parse((root/"py_obj.py").read_text())
    validate_bindings(obj,{n:("pcc.unsafe",n) for n in ("ptr_is_null","null","load_ptr")})
    return SOURCE


SOURCE='"""Actual final instance class-slot owner handoff during stopped disposal.\n\nOnly the selected ordinary instance deallocator branch is projected:\nthe original class slot at byte 16 is reloaded after other owner\nreleases, nulled, then its nonnull counted owner is decref\'d. The\nactual full slot visitor reports the class at ordinal zero as role 2.\nFor the checked terminal-last branch with the stopped deferred scope\nopen, the original class owner becomes one FIFO record instead of\ndecrementing the physical header. For the nonterminal branch, exactly\none count is decremented. Other deallocator actions remain separate.\n"""\nfrom __future__ import annotations\nfrom pcc.proof.runtime import Nat\nfrom pcc.proof.prelude import Unit\nfrom pcc.proof.memory import World,Memory,At,Out,Null,Link,bind,load_ptr,store,release\nfrom pcc.proof.deferred_queue_words_source import append_record\n\n\ndef class_then_enqueue(w:World,m:Memory,owner:Nat,pending:Nat)->Out[Unit]:\n    return bind(load_ptr(m,At(owner,16),0),lambda image:lambda cls:\n        bind(store(image,At(owner,16),0,Link(Null())),lambda cleared:lambda _:\n            append_record(w,cleared,At(pending,0),cls)))\n\n\ndef class_then_pay(m:Memory,owner:Nat)->Out[Unit]:\n    return bind(load_ptr(m,At(owner,16),0),lambda image:lambda cls:\n        bind(store(image,At(owner,16),0,Link(Null())),lambda cleared:lambda _:\n            release(cleared,cls)))\n'


if __name__=="__main__":
    sys.stdout.write(translate())
