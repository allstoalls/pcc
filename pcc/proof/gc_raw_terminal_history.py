"""A raw terminal retirement is one shared source/registry history step.

The same physical memory and allocation identity are consumed by
successful unregister/free and by the counted-heap Dispose transition.
All remaining registry residents, graph edges and count words are kept.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,nonneg
from pcc.proof.prelude import Eq,And,Both,Tt,Unit
from pcc.proof.memory import At,Done
from pcc.proof.heap_safety import Heap,Sound,Dispose,perform
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_raw_terminal_heap_agreement import NoOutgoing,actual_raw_terminal
from pcc.proof.raw_unregister_lifetime_source import admitted_release
from pcc.proof.gc_registry_source_history import (Registry,Residents,RegistryHistory,Stop,Next,RemoveRelease,
    ReleaseInput,ReleaseCut,released,step_residents)
from pcc.proof.gc_source_mutator_history import SourceHistory,NextStep,NoSteps,Terminal


def terminal_history(r:Registry,h:Heap,v:Nat,bits:Nat,origin:Nat,home:Fn[Nat,Nat],
        good:Sound[h],words:CountWords(h,r.memory),resident:Residents(r),
        live:Eq[h.live(v),True],zero:Eq[h.counts(v),0],unrooted:Eq[h.rooted(v),False],
        none:NoOutgoing(h.edges,v),cut:ReleaseInput[r,v,bits,origin,home])->And[
            Eq[admitted_release(r.memory,At(v,0),nonneg(1)),Done(released(r,v,bits,origin,home).memory,Tt())],
            And[SourceHistory[h,perform(h,Dispose(v))],
            And[RegistryHistory[r,released(r,v,bits,origin,home)],
            And[Residents(released(r,v,bits,origin,home)),
            And[Sound[perform(h,Dispose(v))],
            And[CountWords(perform(h,Dispose(v)),released(r,v,bits,origin,home).memory),
                Eq[perform(h,Dispose(v)).edges,h.edges]]]]]]]:
    match cut:
        case ReleaseCut(inside,nonfull,selected,identity,hits,separated,outside):
            actual=actual_raw_terminal(h,r.memory,v,words,good,live,zero,unrooted,none,
                r.block_of,bits,origin,r.read,home,inside,nonfull,selected,identity,hits,resident,separated)
            action=RemoveRelease(v,bits,origin,home)
            physical:RegistryHistory[r,released(r,v,bits,origin,home)]=Next(action,cut,Stop())
            modeled:SourceHistory[h,perform(h,Dispose(v))]=NextStep(Terminal(v),Both(zero,unrooted),NoSteps())
            return Both(actual.left,Both(modeled,Both(physical,Both(step_residents(r,action,cut,resident),
                Both(actual.right.left,Both(actual.right.right.left,actual.right.right.right.left))))))
