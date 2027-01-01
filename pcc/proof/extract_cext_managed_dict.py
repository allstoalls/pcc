"""Bind the fixed-size extension managed-dictionary slot and collector cut."""
from pathlib import Path
import ast,hashlib,sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings

ROOT=Path(extract.RUNTIME)
PINS={
'py_capi_cext_runtime.py':{
   '_managed_dict_slot':'8966b7690115821911b5a1ba0bba0a0b2a766f84fc2452e53b5d271ded655e2f',
   'pcc_capi_object_dict_slot':'75fa1ae76f5b84b214cdcdd0b8fe955da065c025805a5fb3bd8e494074392dd2',
   'PyObject_VisitManagedDict':'efe78ba6590b214ed212357b254dda0aabb3ebeae37355123b18bb40abc06bf9',
   'PyObject_ClearManagedDict':'53c2e6aade29d12068ea2d4211f248397e87280885a5802901a8ef436786b5e8',
   'PyObject_GenericGetDict':'647be11fd0f7098c53f550258bd4b10f9ff257b431b3d959b358a0f7c1db7585',
   'PyObject_GenericSetDict':'155d55fcc723b57c9748aa92f83a9b93478decf4f9794d6758fb59759177daa7',
   'pcc_capi_dealloc_cext_object':'3e372a3f6fb65b4bc2514121da7467d5c1f3b413ddbef3b961a374dbba0baf67',
},
'py_capi_type_runtime.py':{
   '_ready_managed_dict':'a6ba100b9d8e5fd3129d5352b9ecd47fc93f711634e64a918d3a3e55c6e68967',
   '_subtype_dict_slot':'2c5f9a96b8b73cb72354ad00abb022c2211201668898c9a19a80cc7ea7c75f00',
   'pcc_capi_subtype_traverse':'e10e3aff74a0f3ffdebfdd1c25a3981c18b275d1c38e6b8c39a73ee7f8bb3e2b',
   'pcc_capi_subtype_release':'121f3293c7272949460f90d63f854117686182cc2d68254d5438331859e3fc8a',
   'pcc_capi_subtype_clear':'ece5cc4a851bee329214ccd974e83f0eb9cf1dc2162976e7258a0468c5fe00a1',
},
'py_obj.py':{
   'pcc_gc_load_ptr':'b1761e545ba93cce39b8bf47cf1234fd5cbf8e67521da42678adbb16fb40ad27',
   'pcc_gc_store_ptr':'6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b',
},
'py_capi_visit_runtime.py':{
   'pcc_capi_visit_slot':'5e31d8e6dba58a38554f083565e70eb86a4ba7a1cb0b271a1e20617b314ad943',
},
'freestanding_gc_cycle_incremental.py':{
   '_scan_requires_stop':'4b99c3e4babbfe38f610d5f75577a08a3135be13de1a934384092938dba5857c',
}}
def translate(root=ROOT):
    root=Path(root)
    for name,entries in PINS.items():
        tree=ast.parse((root/name).read_text())
        if name=="py_capi_cext_runtime.py":
            # A forward extern declaration deliberately names the later
            # exported slot lookup. Permit that exact declaration only.
            declaration=normalized(ast.parse('pcc_capi_object_dict_slot = extern("pcc_capi_object_dict_slot", (c_ptr, c_ptr), c_ptr)').body[0])
            forwarded=[n for n in tree.body if normalized(n)==declaration]
            if len(forwarded)!=1:
                raise ValueError("managed dictionary lookup ABI changed")
            tree.body.remove(forwarded[0])
        validate_bindings(tree,{n:("function",n) for n in entries})
        for n,h in entries.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=h:
                raise ValueError("unsupported managed dictionary source: "+n)
    types=ast.parse((root/"py_capi_type_runtime.py").read_text())
    constants=[n for n in types.body if isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name) and n.target.id=="_MANAGED_DICT"]
    stores=[n for n in ast.walk(types) if isinstance(n,ast.Name) and n.id=="_MANAGED_DICT" and isinstance(n.ctx,ast.Store)]
    if len(constants)!=1 or len(stores)!=1 or normalized(constants[0])!=normalized(ast.parse("_MANAGED_DICT: int = 1 << 4").body[0]):
        raise ValueError("managed dictionary flag changed")
    cext=ast.parse((root/"py_capi_cext_runtime.py").read_text())
    for declaration in (
        'pcc_capi_visit_slot = extern("pcc_capi_visit_slot", (c_ptr, c_ptr, c_ptr), c_int32)',
        'pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)',
        'pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)',
    ):
        exact=normalized(ast.parse(declaration).body[0])
        if sum(normalized(n)==exact for n in cext.body)!=1:
            raise ValueError("managed dictionary ABI changed")
    return '''"""Fixed-size extension managed dictionary at its actual owning word.

The projection covers the successful fixed-size type-ready path, the
offset/extent guard, visitor and clearing address, and suppression of
the duplicate subtype visit. The aligned-offset arithmetic is expressed
by its quotient/remainder representation; the owning object, valid
type layout, stable slot and extension callback protocol remain actual
witnesses. Arbitrary extension traversals and concurrent unsynchronized
extension mutation are not admitted.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,nonneg
from pcc.proof.memory import Ptr,At,Null,Memory,Link,put

def rounded(q:Nat,r:Nat)->Nat:
    return 8*q if r==0 else 8*(q+1)

def dict_slot(owner:Nat,offset:Nat,extent:Nat,valid:Bool)->Ptr:
    return At(owner,offset) if valid and (0<offset and offset+8<=extent) else Null()

def managed_slot(owner:Nat,offset:Nat,extent:Nat,valid:Bool,managed:Bool)->Ptr:
    return dict_slot(owner,offset,extent,valid) if managed else Null()

def subtype_slot(owner:Nat,offset:Nat,managed:Bool)->Ptr:
    return Null() if managed else (At(owner,offset) if 0<offset else Null())

def should_visit(nonnull:Bool,present:Bool)->Bool:
    return nonnull and present

def cleared_word(m:Memory,owner:Nat,offset:Nat)->Memory:
    return put(m,At(owner,offset),0,Link(Null()))
'''

if __name__=="__main__":
    sys.stdout.write(translate())
