"""Bind finalizer method selection, counted hold, claim, and callback release."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
ROOT=Path(extract.RUNTIME)
PINS={
 'py_dunder.py':{'_finalizer_owner_enter':'b93a92b00feefc1a128ff9a9d82ef363716365fcb0cc4e1a07cbc1d3ef4d2d66',
                 '_finalizer_owner_leave':'33a46cfa3aefe666bd6e0ad7bd670882a2cf798cb3ee242c68348db4fea004c2',
                 'py_user_del_pending':'676366d345f1230a4baf37ec6d7dd3ae306a1716647b1aea0e340309f4a6f004',
                 'py_user_del_dispatch':'e790e955c39ac50f04e1badde19eacdc3c61ea3205d2e79d6a09810d2a1bfc92',
                 '_call_user_unary_method_void':'0a356b1b105a2de2274e446460d9a98e7a2a9832f7000411038c127c26c5e271'},
 'py_gc_backend.py':{'pcc_gc_pointer_is_managed':'84edd2d1fe3dddf42dac0e443d3394c1694279e4c343d426b9264685c90f27f7'},
 'py_class.py':{'py_class_lookup':'58ac3ed72f41005e0c4349bb82b2fc4bfcab082807c010358cdedbea8f9df6f7',
                '_class_lookup_in_mro':'fbf3cf899147d610dd7ecfe966db9b94aee99870eba64f4921477781da830068',
                '_class_attr_exchange':'05cf6eb832671159103af7ecc2a1f3383114772c2ec95357ca144b6e364ac1d2',
                '_class_method_alias_follow_locked':'14f415c43c9c784db3baa98cd39ef8468d8cc712231d99fdda78e854a3947509',
                '_class_method_alias_sync':'2eb49ecc221f0b1e3d55e966e184e0b5b48b31304563ec91db0ab22484d1e24f',
                'py_class_add_method':'0106c6f747e21a97d8c5dadbbadecd6ae94e4ce5059686e5f512bf52ae488774',
                '_class_attr_drop_displaced':'929fdc57554051f96312b08ccb0f4165f41d11b8f401d938d17cec4ac2f5e637'},
 'freestanding_thread_kernel_pthread.py':{'pcc_refcount_incref':'4a985fcd32ab1ada0f60c534a3fccb8877fbf426673cf7cb5f906b83dfffe847',
                                         'pcc_refcount_decref':'a6ac597b594a845ff71c1003015161050b535724a3d2927a9b4ec7cd2300bc69'},
 'py_obj.py':{'py_incref':'2535c166a24d6df7ec18d36498a689a9aa0f26f2b647ef7b6bd2e130d30e2842',
              'py_decref':'51f7a205d81ec3ebca91800cead175b4bb50f75bc4cde0456036b5372c0f9e91'},
 'freestanding_runtime_high_substrate.py':{'pcc_py_gc_minor_graph_lock':'e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8',
                                         'pcc_py_gc_minor_graph_unlock':'7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16'},
}
# Both terminal count helpers use masked RMW; the claim no longer performs
# a whole-word store. The wrapper source has explicit foreign ABI names.

def translate(root=ROOT):
    trees={}
    for f,pins in PINS.items():
        t=trees[f]=ast.parse((Path(root)/f).read_text())
        validate_bindings(t,{n:('function',n) for n in pins})
        for n,d in pins.items():
            if hashlib.sha256(normalized(function(t,n)).encode()).hexdigest()!=d:
                raise ValueError('unsupported finalizer selection source: '+n)
    dunder=trees['py_dunder.py']
    validate_bindings(dunder,{'atomic_load_i32':('pcc.unsafe','atomic_load_i32'),
                             'atomic_rmw_i32':('pcc.unsafe','atomic_rmw_i32'),
                             'PYOBJECTHEADER_FLAGS_OFFSET':('pcc.runtime.py.py_abi_constants','PYOBJECTHEADER_FLAGS_OFFSET')})
    abi=ast.parse((Path(root)/'py_abi_constants.py').read_text())
    for name,value in {'PYOBJECTHEADER_FLAGS_OFFSET':12,'PY_FLAG_FINALIZED':4,'PY_FLAG_GC_DEALLOCATING':524288}.items():
        expected=normalized(ast.parse(f'{name} = {value}').body[0])
        if sum(normalized(s)==expected for s in abi.body)!=1:
            raise ValueError('changed finalizer header ABI '+name)
    for f in ('py_dunder.py','py_class.py'):
        for n in ('pcc_py_gc_minor_graph_lock','pcc_py_gc_minor_graph_unlock'):
            expected=normalized(ast.parse(f'{n} = extern("{n}", (), c_void)').body[0])
            if sum(normalized(s)==expected for s in trees[f].body)!=1:
                raise ValueError('changed graph lease ABI '+n)
    for n,args,result in (
        ('py_class_lookup','(c_ptr,c_ptr)','c_ptr'),
        ('pcc_gc_pointer_is_managed','(c_ptr,)','c_int64'),
        ('py_incref','(c_ptr,)','c_void'),('py_decref','(c_ptr,)','c_void'),
        ('pcc_refcount_incref','(c_ptr,)','c_int64'),('pcc_refcount_decref','(c_ptr,)','c_int64'),
    ):
        expected=normalized(ast.parse(f'{n} = extern("{n}", {args}, {result})').body[0])
        if sum(normalized(s)==expected for s in dunder.body)!=1:
            raise ValueError('changed finalizer owner ABI '+n)
    return '''"""Finalizer method ownership after borrowing the actual class table.

Classifier, managed retain, finalized claim and temporary self owner are
inside the graph lease. The class writer cannot retire the borrowed owner
until it obtains that lease; after release the callback's owner remains
through invocation and unraisable reporting. Raw code is not an object.
The outer scope is released before Python runs; the terminal reference is
returned without recursive deallocation, restoring DEALLOCATING only for
an enclosing terminal release with no resurrection owner. Independent flag
bits survive masked atomic updates. Existing graph admission, caller object
and class ownership, raw-pointer classification and refcount semantics are
premises. This is the user-instance finalizer branch, not all C finalizers
or unrelated borrowed class lookups.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data,Nat
from pcc.proof.prelude import Maybe,Just,Nothing

class Header(Data):
    pass
@dataclass(frozen=True)
class H(Header):
    finalized:Bool
    dying:Bool
    others:Nat

def mark(h:Header)->Header:
    match h:
        case H(f,d,o): return H(True,d,o)

def revive(h:Header)->Header:
    match h:
        case H(f,d,o): return H(f,False,o)

def finish_header(h:Header,was_dying:Bool,resurrected:Bool)->Header:
    match h:
        case H(f,d,o): return H(f,True,o) if was_dying and not resurrected else h

class Owners(Data):
    pass
@dataclass(frozen=True)
class O(Owners):
    lease:Bool
    managed:Bool
    class_owner:Bool
    method_hold:Bool
    self_hold:Bool
    marked:Bool

def begin(managed:Bool,already_finalized:Bool)->Maybe[Owners]:
    return Nothing() if already_finalized else Just(O(True,managed,managed,False,False,False))

def claim(s:Owners)->Maybe[Owners]:
    match s:
        case O(l,m,c,h,o,f):
            return Just(O(l,m,c,m,True,True)) if l and not f and (not m or c) else Nothing()

def class_replace(s:Owners)->Owners:
    match s:
        case O(l,m,c,h,o,f): return s if l else O(False,m,False,h,o,f)

def unlock(s:Owners)->Owners:
    match s:
        case O(l,m,c,h,o,f): return O(False,m,c,h,o,f)

def can_invoke(s:Owners)->Bool:
    match s:
        case O(l,m,c,h,o,f): return not l and o and f and (not m or h)

def method_credits(s:Owners)->Nat:
    match s:
        case O(l,m,c,h,o,f): return (1 if c else 0)+(1 if h else 0)

def release_method(s:Owners)->Owners:
    match s:
        case O(l,m,c,h,o,f): return O(l,m,c,False,o,f)

def release_self(s:Owners)->Owners:
    match s:
        case O(l,m,c,h,o,f): return O(l,m,c,h,False,f)
'''

if __name__=='__main__':sys.stdout.write(translate())
