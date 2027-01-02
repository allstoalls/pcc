"""Bind the post-allocator initializer lookup/retain to actual class writers.

An __init__ that the program assigned (py_class_init_is_assigned) goes to
_direct_assigned_init before the lookup and takes no lease here.
"""
from pathlib import Path
import ast
import hashlib
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function
from pcc.proof.extract_root_transfer import normalized,validate_bindings
ROOT=Path(extract.RUNTIME)
PINS={
 'py_class_special.py':{'_direct_class_init':'c35af31aa1f52d48c8f4dde089fad21577624017183201a174b54aef6869026a',
                        '_hold_class_function':'3be03dae47c0b785cf062e14effb27a5e24d858537cc12b0404cbb2ba442ad5c',
                        '_direct_number_call':'f09c263b478e531e405f4e35592b0a01ca79c52dd7e86bcbd78f0f82a68fc087'},
 'py_class_members.py':{'_direct_builtin_parent':'5951f3b28aa25271e7d6ca8e529c2a7888e13d07cfe609d788dcee1e6033231c',
                        '_number_constructor':'1efa3685425c42677f307bb24e4331f603d133f600a0119790cc16cf9a3be1cd'},
 'py_obj.py':{'pcc_gc_counts_alone':'687c1a2456ebe8dbd93ab4f07a46b6d9cb975cd432d846a22db4d7d34f5b85f2',
              'pcc_gc_store_root':'ce5d1fca4d51121bc65c304d8c96f1a16b2d8d8739c4ae449dc26c13cbc876df'},
 'freestanding_runtime_debug.py':{'publish_counts_alone':'f274a91152ef1af38bb560ec4ecf2c92d09da9e39bca25a36cc8affb86bc1225'},
 'py_class.py':{'py_class_lookup':'58ac3ed72f41005e0c4349bb82b2fc4bfcab082807c010358cdedbea8f9df6f7',
                '_class_lookup_in_mro':'6d02ddc24750aec30c4068435284e348fbce2c9aac44e4c4c588ba7f748ae615',
                '_class_attr_exchange':'05cf6eb832671159103af7ecc2a1f3383114772c2ec95357ca144b6e364ac1d2',
                '_class_method_alias_follow_locked':'14f415c43c9c784db3baa98cd39ef8468d8cc712231d99fdda78e854a3947509',
                '_class_method_alias_sync':'2eb49ecc221f0b1e3d55e966e184e0b5b48b31304563ec91db0ab22484d1e24f',
                'py_class_add_method':'0106c6f747e21a97d8c5dadbbadecd6ae94e4ce5059686e5f512bf52ae488774'},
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
                raise ValueError('unsupported numeric init selection source: '+n)
    for f in ('py_class.py','py_class_special.py'):
        for n in ('pcc_py_gc_minor_graph_lock','pcc_py_gc_minor_graph_unlock'):
            expected=normalized(ast.parse(f'{n} = extern("{n}", (), c_void)').body[0])
            if sum(normalized(s)==expected for s in trees[f].body)!=1:
                raise ValueError('reader/writer lease binding changed '+n)
    expected=normalized(ast.parse('pcc_gc_counts_alone = extern("pcc_gc_counts_alone", (), c_int64)').body[0])
    if sum(normalized(s)==expected for s in trees['py_class_special.py'].body)!=1:
        raise ValueError('post-allocator admission binding changed')
    return '''"""Selected numeric initializer's read, retain and release cut.

The sole-carrier admission is freshly read after arbitrary allocator code.
For a shared runtime the reader holds the actual graph lease across the
borrowed compiled-method-table lookup and counted root store. The numeric
result retains its class; the valid method is kept by the class until a
namespace writer can progress. Class method table mutation/reallocation
uses the same graph lease. The slot is empty after releasing the allocator,
so obtaining the owner does not drop a previous method. Only after release
may the Python initializer run. A nonfunction/missing lookup takes no owner.
The already proven counts word and graph-lock contracts are premises; this
cut excludes unrelated generic lookup paths and nonnumeric layouts.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool, Nat, Data
from pcc.proof.prelude import Maybe, Just, Nothing

class State(Data):
    pass
@dataclass(frozen=True)
class S(State):
    alone:Bool
    lease:Bool
    table:Nat
    borrowed:Nat
    retained:Nat

def acquire(alone:Bool,table:Nat)->State:
    return S(alone,not alone,table,0,0)

def writer(s:State,new:Nat)->State:
    match s:
        case S(a,l,t,b,r):
            return s if a or l else S(a,l,new,b,r)

def lookup(s:State)->Maybe[State]:
    match s:
        case S(a,l,t,b,r):
            return Just(S(a,l,t,t,r)) if a or l else Nothing()

def retain(s:State,valid:Bool)->Maybe[State]:
    match s:
        case S(a,l,t,b,r):
            if not (a or l): return Nothing()
            if not valid: return Just(S(a,l,t,b,0))
            if not b==t: return Nothing()
            return Just(S(a,l,t,b,b)) if 0<b and r==0 else Nothing()

def unlock(s:State)->State:
    match s:
        case S(a,l,t,b,r): return S(a,False,t,b,r)

def ready_to_invoke(s:State)->Bool:
    match s:
        case S(a,l,t,b,r): return not l and 0<r
'''

if __name__=='__main__':sys.stdout.write(translate())
