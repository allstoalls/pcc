"""Bind custody of a native stream to layer publication, detach and close."""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
ROOT=Path(extract.RUNTIME)
PINS={
 'py_file_layers.py':{'_new_lower':'549eb8618b99737c721e1a4bd0cac5cacbb5ce289544697cde9003b2b95131f8',
                      'pcc_file_layer':'2656038493dcf22827fa57ee277344ee84fa4989d940733f6559cf8d21680b97',
                      '_detach':'011aef31d5ee7a44ef34f60996a05daeeb392570dbedeb81500052bdc0147311',
                      '_native_layer_open_locked':'5feebcce0ece7cc80473bc322f251621c676677de914e519bda0d280ff48a857',
                      '_lower_slot':'2934f2817befbef1449ec3c2e45cdce86eab53bd48dbdb67a34d2a9a61c0d8f1'},
 'py_file.py':{'_file_close':'e919de93721aa3f32a4d0f0c3bb184e8b3c80b9bee84a5935358470599dbec59',
               '_file_lower':'a003180b16c81d7c1585ff67f81ae6c9363f212765d35cb183792dc219442037',
               '_file_clear_decoder':'7e28148153471a650fdd76ab1c2bc63aa90a927fa3fd6f95ceb926429ee2a5d3',
               'py_file_finalize':'216bb49dc8f0cc8149524085a2653a0146a8db76c4970f78f9e713e40ab3480c',
               'py_file_finalize_pending':'dc9b0fbe76e8d7880adc9680f5a7a016f29a76fda384d9298976ea48e13258c5',
               '_file_foreign':'2571fe37ca4ef22fc08dabdd4da46986849e88e375416ea9f99eb32e1f68e177',
               '_file_std_fd_plus1':'623f7aee8d39393ebf9c45a2eb04e49f59fb07be40ff55429be799bcd28b7f30'},
 'py_obj.py':{'pcc_gc_store_ptr':'6acb125c44804a62ed807fc328596e7ed6545c92c005d666433e7db02fd5bb7b',
              'py_incref':'2535c166a24d6df7ec18d36498a689a9aa0f26f2b647ef7b6bd2e130d30e2842',
              'py_decref':'51f7a205d81ec3ebca91800cead175b4bb50f75bc4cde0456036b5372c0f9e91'},
 'py_obj_dealloc.py':{'py_dealloc_file':'22062ceb9defc50fb0b6d55da4b246e9bd495f5d93b2ad66a4e725321d78778e'},
 'freestanding_runtime_high_substrate.py':{'pcc_py_gc_minor_graph_lock':'e9ad513627885e7b5f052cf08e4fb24c3c264d3b5281f4d7ae196175dec00fc8',
                                         'pcc_py_gc_minor_graph_unlock':'7982b49cd6b55ca67fe077ab5613f84103673fc73dc798a7f68ae028c5035f16'},
}


def translate(root=ROOT):
    trees={}
    for f,pins in PINS.items():
        t=trees[f]=ast.parse((Path(root)/f).read_text())
        validate_bindings(t,{n:('function',n) for n in pins})
        for n,d in pins.items():
            if hashlib.sha256(normalized(function(t,n)).encode()).hexdigest()!=d:
                raise ValueError('unsupported native stream custody: '+n)
    for f in ('py_file_layers.py','py_file.py'):
        for n,args,result in (
            ('pcc_py_gc_minor_graph_lock','()','c_void'),
            ('pcc_py_gc_minor_graph_unlock','()','c_void'),
            ('pcc_gc_load_ptr','(c_ptr,c_ptr)','c_ptr'),
            ('pcc_gc_store_ptr','(c_ptr,c_ptr,c_ptr)','c_void'),
            ('py_incref','(c_ptr,)','c_void'),('py_decref','(c_ptr,)','c_void'),
        ):
            wanted=normalized(ast.parse(f'{n} = extern("{n}", {args}, {result})').body[0])
            if sum(normalized(s)==wanted for s in trees[f].body)!=1:
                raise ValueError('changed custody graph/owner ABI '+n)
    for f,constants in {'py_file_layers.py':{'_STREAM':16,'_CLOSED':24,'_METADATA':32,'_LOWER':56,'_DETACHED':1048576,'_LIBRARY_TEXT':8388608},
                        'py_file.py':{'_FILE_LOWER':56,'_FILE_DETACHED':1048576,'_FILE_LIBRARY_TEXT':8388608}}.items():
        for n,v in constants.items():
            wanted=normalized(ast.parse(f'{n} = {v}').body[0])
            if sum(normalized(s)==wanted for s in trees[f].body)!=1:
                raise ValueError('changed custody layout '+n)
    return '''"""One logical close right across a native parent and its last lower layer.

Publication, detach and each wrapper's close claim are graph transactions.
Provisional allocations are closed with no stream; only successful
publication reads the CURRENT stream and closed word and transfers the
close right. A delegating close retains the lower object, publishes its
own closed state, and releases the lease before delegating or closing.
Detach revalidates the native open chain and exact owning lower edge;
the returned reference owns the layer independently. One claim of the
terminal right changes it to pending-close, then one actual close returns
it. A standard stream carries no fclose right. The model assumes a valid
native layer chain, caller object owners, graph exclusion and no foreign
recode replacement; concurrent I/O/decoder/storage borrowers, explicit
reconfiguration, complete GC graph and scheduling are separate obligations.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Nat,Data

class Ticket(Data): pass
@dataclass(frozen=True)
class Upper(Ticket): pass
@dataclass(frozen=True)
class Lower(Ticket): pass
@dataclass(frozen=True)
class Pending(Ticket): pass
@dataclass(frozen=True)
class Retired(Ticket): pass
@dataclass(frozen=True)
class Standard(Ticket): pass

class Custody(Data): pass
@dataclass(frozen=True)
class C(Custody):
    shut:Bool
    detached:Bool
    link:Bool
    lower_shut:Bool
    delegate:Bool
    external:Bool
    ticket:Ticket
    closes:Nat

def provisional()->Custody:
    return C(True,False,False,True,False,False,Standard(),0)

def opened()->Custody:
    return C(False,False,False,False,False,False,Upper(),0)

def transfer_layer(t:Ticket)->Ticket:
    match t:
        case Upper(): return Lower()
        case _: return t

def publish(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if d or l: return s
            if c: return C(c,d,True,True,h,e,t,n)
            return C(c,d,True,False,h,e,transfer_layer(t),n)

def claim_upper(t:Ticket)->Ticket:
    match t:
        case Upper(): return Pending()
        case _: return t

def claim_lower(t:Ticket)->Ticket:
    match t:
        case Lower(): return Pending()
        case _: return t

def close_upper(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if c or d: return s
            if l: return C(True,d,l,b,True,e,t,n)
            return C(True,d,l,b,h,e,claim_upper(t),n)

def close_lower(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if b or not (l or h or e): return s
            return C(c,d,l,True,h,e,claim_lower(t),n)

def settle_delegate(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if not h: return s
            match close_lower(s):
                case C(a,f,q,k,x,y,z,w): return C(a,f,q,k,False,y,z,w)

def detach(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            if c or d or not l or b: return s
            return C(c,True,False,b,h,True,t,n)

def finish(s:Custody)->Custody:
    match s:
        case C(c,d,l,b,h,e,t,n):
            match t:
                case Pending(): return C(c,d,l,b,h,e,Retired(),n+1)
                case _: return s

def rights(t:Ticket)->Nat:
    match t:
        case Retired(): return 0
        case Standard(): return 0
        case _: return 1

def total(s:Custody)->Nat:
    match s:
        case C(c,d,l,b,h,e,t,n): return n+rights(t)


class Move(Data): pass
@dataclass(frozen=True)
class Publish(Move): pass
@dataclass(frozen=True)
class CloseUpper(Move): pass
@dataclass(frozen=True)
class CloseLower(Move): pass
@dataclass(frozen=True)
class Settle(Move): pass
@dataclass(frozen=True)
class Detach(Move): pass
@dataclass(frozen=True)
class Finish(Move): pass

def advance(s:Custody,m:Move)->Custody:
    match m:
        case Publish(): return publish(s)
        case CloseUpper(): return close_upper(s)
        case CloseLower(): return close_lower(s)
        case Settle(): return settle_delegate(s)
        case Detach(): return detach(s)
        case Finish(): return finish(s)

def run(s:Custody,moves:list[Move])->Custody:
    match moves:
        case []: return s
        case [m,*rest]: return run(advance(s,m),rest)

def completed(s:Custody)->Nat:
    match s:
        case C(c,d,l,b,h,e,t,n): return n
'''

if __name__=='__main__':sys.stdout.write(translate())
