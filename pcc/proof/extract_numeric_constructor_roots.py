"""Source-bound ownership path for a selected one-argument numeric constructor,
and for the instance of a class over list, tuple, dict or set.

This is the direct rooted transport, not selection equivalence for every
Python callable. Method lookup lifetime, a caller-owned source, the native
callee's return-owner contract and frame/root primitives remain premises.
A class whose __init__ py_class_init_is_assigned names leaves this path before
the lookup, with the instance in its root (_direct_assigned_init).
py_obj_call_vector_borrowed_roots goes another way where the root of its result is not
empty (method_roots.py), which this path never is. It asks pcc_inherited_member_call_roots, which
leaves a constructor and an initializer of the program alone: neither has a member
descriptor of list, dict, set, frozenset, tuple or str. It then answers 1 and has done
nothing. The __init__ of list, dict, set and the builtin exception classes has one, and
container_init.py and exception_init.py say what that call does.
_direct_allocator_call makes the same events for the __new__ of a container's class:
its last step is the initializer of the program, or no event of a root when the
container's own runs. _direct_container_call has the events from Value on, with the
new container in the root of the initializer's result. An initializer of the program
that another thread takes away before the lookup leaves the container's own to run:
it makes no event of a root either.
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
 'py_class_special.py':{
    '_direct_call':'b8c39382ef420cdbd14eff3d26d6f5c704679f78028041e1cde120b813adc3f1',
    '_direct_class_call':'a686f3cc188254578d6dd888956cd453454b62213311cf92a52ed3d280c608d5',
    '_direct_number_call':'f09c263b478e531e405f4e35592b0a01ca79c52dd7e86bcbd78f0f82a68fc087',
    '_direct_class_init':'c35af31aa1f52d48c8f4dde089fad21577624017183201a174b54aef6869026a',
    '_hold_class_function':'3be03dae47c0b785cf062e14effb27a5e24d858537cc12b0404cbb2ba442ad5c',
    '_direct_allocator_call':'0fa11d3d1a11787492455ac1b8ab183d2a55b7ec0db2e7c53f8c0dd891bccb76',
    '_direct_container_call':'6fddab5313dd38d726b389c467f536e30c220853e30ecf9091b6003141de7287',
    '_direct_container_init':'37c71c8329d24dd7eb5f855eafc415872278c21b8fd7469e54b7ae5326b35c14',
    'py_class_call_borrowed_roots':'02d485ab1994fc3c96d74e427b72410d78d26196d9e149a142d1836c36e226f5',
    '_direct_call_shape':'183dd34c8fdc93789550833e53d2bd7408769ec6c59e006aa85140ca47b80ecd'},
 'py_class_builtin_types.py':{'_container_subclass_new':'c71d29bf3ed090f5700c4520505a6c85f7deec09f37f3f28dda0e24f9dbc8fe9',
                              '_container_subclass_init':'46f0aeb222024ad0c819fca852974fd0bc01874b66ef717d7fe92c102234cf9e',
                              '_container_subclass_fill':'ec7c6cd0d88ad140ec094b8c53eaa24dd17f3b05471c73953f7a04200295dea6'},
 'py_class_members.py':{'_number_constructor':'1efa3685425c42677f307bb24e4331f603d133f600a0119790cc16cf9a3be1cd'},
 'py_obj_ops_dispatch.py':{'_constructed_class':'e1ca6c74f098265619727078c50171aa3c35fe66e066d26fd60c82ed7e0d5125'},
 'py_class_create.py':{'py_obj_call_vector_borrowed_roots':'88d388420add59fbef97e1f4eb62d9a81d3f7f858318895a8eef83e903f3bb5c',
                       '_call_with_tuple_of_roots':'f0a108c8ba36bc89cf048ea1088f8999015f89d6228ab6fb4a1fe39aaa8e6269'},
 'py_inherited_members.py':{'pcc_inherited_member_call_roots':'48e046f41c271c4692a86c9b37c1e5e70fb282feaf756d0e2bc4a4c27153f6eb'},
 'py_func.py':{'py_func_try_vector_call_method_roots':'43db4209fecb9e58a77561df3cfbe856cd34fd1d3983c8b764f50bb87d2cbda6',
               '_vector_call_bound':'e8e94608d23d4d0e9c55413822b4fbfa034940d2b131844f0c04371880ae72d9'},
 'py_obj.py':{'pcc_gc_store_root':'ce5d1fca4d51121bc65c304d8c96f1a16b2d8d8739c4ae449dc26c13cbc876df',
              'pcc_gc_publish_owned_root':'12ed7635b3136f3a644966466265e8140057b90ba0f683bbcef743b18ebcb2b3',
              'pcc_gc_root_move':'039ecabdf1ad1e8a942649b6e9dc60c41031e55199f8b245d4f41d9d0e8722d3',
              'pcc_gc_frame_enter':'2dfe8f4f4caf1a34044d20609373eee7c454c71fe4137d8fbf6f1c342eca377d',
              'pcc_gc_frame_leave':'d6921bda7521951e7b21d37afc648f2954687fca67ee3db0e415c5ad77d7a629'},
 'py_substrate.py':{'py_tls_exc_swap_slot':'6ec5e2b78edf0cc54d69c2f1f29ee54b5ec16d566b90dde04bd04d75121749dd'},
}


def translate(root=ROOT):
    trees={}
    for name,pins in PINS.items():
        tree=trees[name]=ast.parse((Path(root)/name).read_text())
        validate_bindings(tree,{n:('function',n) for n in pins})
        for n,d in pins.items():
            if hashlib.sha256(normalized(function(tree,n)).encode()).hexdigest()!=d:
                raise ValueError('unsupported numeric constructor owner path: '+n)
    tree=trees['py_class_special.py']
    for i,n in enumerate(('CALLABLE','ARGS','KEYWORDS','RESULT','INIT','INIT_RESULT','ERROR','COUNT')):
        wanted=normalized(ast.parse(f'_DIRECT_CALL_{n} = {i}').body[0])
        if sum(normalized(s)==wanted for s in tree.body)!=1:
            raise ValueError('unexpected direct call root slot '+n)
    wanted=normalized(ast.parse('define_global_i32("pcc_direct_call_frame_map", 7)').body[0])
    if sum(normalized(s)==wanted for s in tree.body)!=1:
        raise ValueError('unexpected registered frame size')
    validate_bindings(tree,{'C_POINTER_SIZE':('pcc.runtime.py.py_abi_constants','C_POINTER_SIZE'),
                            **{n:('pcc.unsafe',n) for n in ('stack_alloc','memset','load_ptr','store_ptr','ptr_add','ptr_is_null')}})
    for local,symbol,args,result in (
        ('pcc_gc_frame_enter','pcc_gc_frame_enter','(c_ptr,c_ptr)','c_void'),
        ('pcc_gc_frame_leave','pcc_gc_frame_leave','(c_ptr,)','c_void'),
        ('pcc_gc_store_root','pcc_gc_store_root','(c_ptr,c_ptr)','c_void'),
        ('pcc_gc_publish_owned_root','pcc_gc_publish_owned_root','(c_ptr,)','c_int64'),
        ('pcc_gc_root_move','pcc_gc_root_move','(c_ptr,c_ptr)','c_int64'),
        ('py_tls_exc_swap_slot','py_tls_exc_swap_slot','(c_ptr,)','c_void'),
        ('py_func_try_vector_call_method_roots','py_func_try_vector_call_method_roots','(c_ptr,c_ptr,c_ptr,c_int64,c_ptr)','c_ptr'),
        ('py_obj_call_vector_borrowed_roots','py_obj_call_vector_borrowed_roots','(c_ptr,c_ptr,c_ptr,c_int64,c_ptr,c_int64)','c_int64'),
        ('_number_constructor','pcc_class_number_constructor','(c_ptr,)','c_ptr'),
        ('_constructed_class','pcc_constructed_class','(c_ptr,c_ptr)','c_ptr'),
        ('_container_subclass_new','pcc_container_subclass_new','(c_int64,c_ptr,c_ptr,c_int64,c_ptr,c_ptr)','c_int64'),
        ('_container_subclass_fill','pcc_container_subclass_fill','(c_int64,c_ptr,c_ptr,c_ptr,c_int64,c_ptr)','c_int64'),
        ('_container_subclass_init','pcc_container_subclass_init','(c_int64,c_ptr,c_ptr,c_ptr,c_ptr,c_int64,c_ptr)','c_int64'),
        ('py_class_lookup','py_class_lookup','(c_ptr,c_ptr)','c_ptr'),
        ('pcc_gc_counts_alone','pcc_gc_counts_alone','()','c_int64'),
        ('pcc_py_gc_minor_graph_lock','pcc_py_gc_minor_graph_lock','()','c_void'),
        ('pcc_py_gc_minor_graph_unlock','pcc_py_gc_minor_graph_unlock','()','c_void'),
    ):
        wanted=normalized(ast.parse(f'{local} = extern({symbol!r}, {args}, {result})').body[0])
        if sum(normalized(s)==wanted for s in tree.body)!=1:
            raise ValueError('unexpected direct call ABI '+local)
    return '''"""Ownership events of the actual checked one-argument constructor path.

The seven-slot frame holds callable, args, keywords, result, allocator or
initializer, initializer result and error. This cut passes a positional
source owned by the caller, so args and keywords are null. Logical slots
are distinct; count deltas follow the existing checked store/move/return
contracts. New/Init callbacks may collect; the callable, caller source and
appropriate temporary owners remain live. A decline is before entry.
The exception slot is exchanged before releasing the failed result and
restored after clearing temporary roots. This does not prove arbitrary
callee execution or mutable class lookup across concurrent writes.

An instance of a class over a container needs no method. The new container
waits in the root of the initializer's result until the instance owns it,
and stays there while the source is read, which can run the program. An
initializer that the class got meanwhile needs that root for its result.
When that one is gone at its lookup, the container's own fills the value
that the instance keeps.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Bool,Data
from pcc.proof.prelude import Maybe,Just,Nothing

class Frame(Data):
    pass

@dataclass(frozen=True)
class F(Frame):
    active:Bool
    cls:Bool
    method:Bool
    result:Bool
    returned:Bool
    saved_error:Bool
    output:Bool

class Event(Data):
    pass

@dataclass(frozen=True)
class Open(Event): pass
@dataclass(frozen=True)
class HoldMethod(Event): pass
@dataclass(frozen=True)
class Allocator(Event): pass
@dataclass(frozen=True)
class Result(Event): pass
@dataclass(frozen=True)
class Publish(Event): pass
@dataclass(frozen=True)
class DropMethod(Event): pass
@dataclass(frozen=True)
class Classify(Event): pass
@dataclass(frozen=True)
class LookupInit(Event): pass
@dataclass(frozen=True)
class Initializer(Event): pass
@dataclass(frozen=True)
class InitReturn(Event): pass
@dataclass(frozen=True)
class MoveResult(Event): pass
@dataclass(frozen=True)
class SaveError(Event): pass
@dataclass(frozen=True)
class DropResult(Event): pass
@dataclass(frozen=True)
class Clean(Event): pass
@dataclass(frozen=True)
class RestoreError(Event): pass
@dataclass(frozen=True)
class Leave(Event): pass
@dataclass(frozen=True)
class Value(Event): pass
@dataclass(frozen=True)
class Instance(Event): pass
@dataclass(frozen=True)
class Fill(Event): pass
@dataclass(frozen=True)
class DropValue(Event): pass

# Caller-owned source remains an explicit invariant for both calls.
def step(source:Bool,frame:Frame,event:Event)->Maybe[Frame]:
    match frame:
        case F(a,c,m,r,i,e,o):
            match event:
                case Open():
                    return Just(F(True,True,False,False,False,False,o)) if not a and source else Nothing()
                case HoldMethod():
                    return Just(F(a,c,True,r,i,e,o)) if a and c and not m else Nothing()
                case Allocator():
                    return Just(frame) if a and c and m and source and not r else Nothing()
                case Result():
                    return Just(F(a,c,m,True,i,e,o)) if a and c and m and not r else Nothing()
                case Publish():
                    return Just(frame) if a and r else Nothing()
                case DropMethod():
                    return Just(F(a,c,False,r,i,e,o)) if a and r and m else Nothing()
                case Classify():
                    return Just(frame) if a and c and r else Nothing()
                case LookupInit():
                    return Just(frame) if a and c and r and not m else Nothing()
                case Initializer():
                    return Just(frame) if a and c and m and r and source else Nothing()
                case InitReturn():
                    return Just(F(a,c,m,r,True,e,o)) if a and r and m and not i else Nothing()
                case MoveResult():
                    return Just(F(a,c,m,False,i,e,True)) if a and r and not o else Nothing()
                case SaveError():
                    return Just(F(a,c,m,r,i,True,o)) if a and not e else Nothing()
                case DropResult():
                    return Just(F(a,c,m,False,i,e,o)) if a and e else Nothing()
                case Clean():
                    return Just(F(a,False,False,False,False,e,o)) if a and not r else Nothing()
                case RestoreError():
                    return Just(F(a,c,m,r,i,False,o)) if a and e and not c and not m and not r and not i else Nothing()
                case Leave():
                    return Just(F(False,False,False,False,False,False,o)) if a and not c and not m and not r and not i and not e else Nothing()
                case Value():
                    return Just(F(a,c,m,r,True,e,o)) if a and c and source and not m and not r and not i else Nothing()
                case Instance():
                    return Just(F(a,c,m,True,i,e,o)) if a and c and not m and not r else Nothing()
                case Fill():
                    return Just(frame) if a and r and i and source else Nothing()
                case DropValue():
                    return Just(F(a,c,m,r,False,e,o)) if a and r and i else Nothing()

def run(source:Bool,frame:Frame,events:list[Event])->Maybe[Frame]:
    match events:
        case []: return Just(frame)
        case [first,*rest]:
            match step(source,frame,first):
                case Nothing(): return Nothing()
                case Just(next): return run(source,next,rest)

def empty(output:Bool)->Frame:
    return F(False,False,False,False,False,False,output)

# The selected path holds its method before entry, publishes the returned
# root before any release or classification, and owns the actual result
# throughout the optional initializer (which can choose another method).
def foreign_result()->list[Event]:
    return [Open(),HoldMethod(),Allocator(),Result(),Publish(),DropMethod(),Classify(),MoveResult(),Clean(),Leave()]

def initialized()->list[Event]:
    return [Open(),HoldMethod(),Allocator(),Result(),Publish(),DropMethod(),Classify(),LookupInit(),HoldMethod(),Initializer(),InitReturn(),MoveResult(),Clean(),Leave()]

def no_initializer()->list[Event]:
    return [Open(),HoldMethod(),Allocator(),Result(),Publish(),DropMethod(),Classify(),LookupInit(),MoveResult(),Clean(),Leave()]

def decline()->list[Event]:
    return [Open(),HoldMethod(),Clean(),Leave()]

def allocator_error()->list[Event]:
    return [Open(),HoldMethod(),Allocator(),SaveError(),DropResult(),Clean(),RestoreError(),Leave()]

def publication_error()->list[Event]:
    return [Open(),HoldMethod(),Allocator(),Result(),SaveError(),DropResult(),Clean(),RestoreError(),Leave()]

def initializer_error()->list[Event]:
    return [Open(),HoldMethod(),Allocator(),Result(),Publish(),DropMethod(),Classify(),LookupInit(),HoldMethod(),Initializer(),SaveError(),DropResult(),Clean(),RestoreError(),Leave()]

def bad_initializer_return()->list[Event]:
    return [Open(),HoldMethod(),Allocator(),Result(),Publish(),DropMethod(),Classify(),LookupInit(),HoldMethod(),Initializer(),InitReturn(),SaveError(),DropResult(),Clean(),RestoreError(),Leave()]

def destination_error()->list[Event]:
    return [Open(),HoldMethod(),Allocator(),Result(),Publish(),DropMethod(),Classify(),LookupInit(),HoldMethod(),Initializer(),InitReturn(),SaveError(),DropResult(),Clean(),RestoreError(),Leave()]

# A class that inherits both methods of its container.
def container()->list[Event]:
    return [Open(),Value(),Instance(),Fill(),MoveResult(),Clean(),Leave()]

def empty_container()->list[Event]:
    return [Open(),Instance(),MoveResult(),Clean(),Leave()]

def container_value_error()->list[Event]:
    return [Open(),SaveError(),DropResult(),Clean(),RestoreError(),Leave()]

def container_instance_error()->list[Event]:
    return [Open(),Value(),SaveError(),DropResult(),Clean(),RestoreError(),Leave()]

def container_fill_error()->list[Event]:
    return [Open(),Value(),Instance(),Fill(),SaveError(),DropResult(),Clean(),RestoreError(),Leave()]

def container_reselected()->list[Event]:
    return [Open(),Value(),Instance(),DropValue(),LookupInit(),HoldMethod(),Initializer(),InitReturn(),MoveResult(),Clean(),Leave()]

def container_inherits_again()->list[Event]:
    return [Open(),Value(),Instance(),DropValue(),LookupInit(),MoveResult(),Clean(),Leave()]
'''

if __name__=='__main__':
    sys.stdout.write(translate())
