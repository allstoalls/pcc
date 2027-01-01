"""One successful raw birth is shared by source and registry histories.

The count word exists before successful exact-key publication. The
program gains the same fresh allocation identity with one counted
owner, and existing registry residents and object headers are preserved.
Only the projected header, not the constructor's body, is covered.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn
from pcc.proof.prelude import Eq,And,Both,Refl
from pcc.proof.heap_safety import Heap,Sound,Allocate,perform
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_raw_birth_count_agreement import actual_birth_words
from pcc.proof.gc_registry_source_history import (
    Registry,Residents,RegistryHistory,Stop,Next,BirthInput,AllocateInitializedPublish,initialized_created,step_residents,
)
from pcc.proof.gc_source_mutator_history import SourceHistory,NextStep,NoSteps,Birth


def initialized_birth_history(r:Registry,h:Heap,size:Nat,keys:Fn[Nat,Nat],slot:Nat,key:Nat,bits:Nat,home:Fn[Nat,Nat],
        good:Sound[h],words:CountWords(h,r.memory),resident:Residents(r),
        fresh:Eq[h.live(r.memory.next),False],valid:Eq[16<=size,True],
        cut:BirthInput[r,keys,size,slot,key,bits,home])->And[
            SourceHistory[h,perform(h,Allocate(r.memory.next))],
            And[RegistryHistory[r,initialized_created(r,keys,size,slot,key)],
            And[Residents(initialized_created(r,keys,size,slot,key)),
            And[Sound[perform(h,Allocate(r.memory.next))],
            And[CountWords(perform(h,Allocate(r.memory.next)),initialized_created(r,keys,size,slot,key).memory),
                Eq[perform(h,Allocate(r.memory.next)).edges,h.edges]]]]]]:
    action=AllocateInitializedPublish(keys,size,slot,key,bits,home)
    physical:RegistryHistory[r,initialized_created(r,keys,size,slot,key)]=Next(action,cut,Stop())
    modeled:SourceHistory[h,perform(h,Allocate(r.memory.next))]=NextStep(Birth(r.memory.next),fresh,NoSteps())
    actual=actual_birth_words(h,r.memory,size,good,fresh,valid,words)
    return Both(modeled,Both(physical,Both(step_residents(r,action,cut,resident),
        Both(actual.left,Both(actual.right,Refl())))))
