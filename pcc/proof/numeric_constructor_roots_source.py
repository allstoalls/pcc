"""Ownership events of the actual checked one-argument constructor path.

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
