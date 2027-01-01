"""One actual cell birth/return updates the object heap and cell roster.

Unlike a raw allocation, a successful exact-cell publication does not
insert a raw registry key. Raw resident allocation identities are
distinct from the affected cell identity, and the physical memory
change preserves those residents. The source/registry histories share
the same final memory and the cell agreement is maintained.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,And,Both
from pcc.proof.heap_safety import Heap,Sound,Allocate,Dispose,perform
from pcc.proof.gc_refcount_word_agreement import CountWords
from pcc.proof.gc_raw_terminal_heap_agreement import NoOutgoing
from pcc.proof.gc_cell_lifecycle_source import Live,query_live
from pcc.proof.gc_cell_roster_agreement import CellTable,CellAgreement,publish_at,retire_at,actual_birth_roster,actual_terminal_roster,birth_other_storage
from pcc.proof.gc_registry_source_history import Registry,Image,Residents,RegistryHistory,Next,Stop,ResidentFrame,Admitted,step_residents
from pcc.proof.gc_source_mutator_history import SourceHistory,NextStep,NoSteps,Birth,Terminal
from pcc.proof.managed_registry_heap import physical_live,retired_memory,other_storage_unchanged
from pcc.proof.raw_birth_header_source import birth_header


def cell_birth_registry(r:Registry,h:Heap,size:Nat,cells:CellTable,key:Nat,agreement:CellAgreement(h,r.memory,cells),
        good:Sound[h],words:CountWords(h,r.memory),resident:Residents(r),
        fresh:Eq[h.live(r.memory.next),False],valid:Eq[16<=size,True],
        private:Fn[Eq[cells.known(key),True],Eq[query_live(True,cells.state(key)),False]],
        distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==r.memory.next,False]]]],
        raw_distinct:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[r.block_of(r.read(q))==r.memory.next,False]]])->And[
            SourceHistory[h,perform(h,Allocate(r.memory.next))],
            And[RegistryHistory[r,Image(birth_header(r.memory,size),r.block_of,r.read)],
            And[Residents(Image(birth_header(r.memory,size),r.block_of,r.read)),
            And[Sound[perform(h,Allocate(r.memory.next))],
            And[CountWords(perform(h,Allocate(r.memory.next)),birth_header(r.memory,size)),
                CellAgreement(perform(h,Allocate(r.memory.next)),birth_header(r.memory,size),publish_at(cells,key,r.memory.next))]]]]]:
    actual=actual_birth_roster(h,r.memory,size,cells,key,agreement,good,words,fresh,valid,private,distinct)
    action=ResidentFrame(birth_header(r.memory,size))
    admitted:Admitted(r,action)=lambda q:lambda nz:birth_other_storage(r.memory,size,r.block_of,r.read(q),raw_distinct(q)(nz))
    physical:RegistryHistory[r,Image(birth_header(r.memory,size),r.block_of,r.read)]=Next(action,admitted,Stop())
    source:SourceHistory[h,perform(h,Allocate(r.memory.next))]=NextStep(Birth(r.memory.next),fresh,NoSteps())
    return Both(source,Both(physical,Both(step_residents(r,action,admitted,resident),actual)))


def cell_terminal_registry(r:Registry,h:Heap,cells:CellTable,key:Nat,agreement:CellAgreement(h,r.memory,cells),
        good:Sound[h],words:CountWords(h,r.memory),resident:Residents(r),
        known:Eq[cells.known(key),True],live:Eq[cells.state(key),Live()],
        zero:Eq[h.counts(cells.block(key)),0],unrooted:Eq[h.rooted(cells.block(key)),False],none:NoOutgoing(h.edges,cells.block(key)),
        distinct:Pi[Nat,lambda q:Fn[Eq[q==key,False],Fn[Eq[cells.known(q),True],Eq[cells.block(q)==cells.block(key),False]]]],
        raw_distinct:Pi[Nat,lambda q:Fn[Eq[r.read(q)==0,False],Eq[r.block_of(r.read(q))==cells.block(key),False]]])->And[
            SourceHistory[h,perform(h,Dispose(cells.block(key)))],
            And[RegistryHistory[r,Image(retired_memory(r.memory,cells.block(key)),r.block_of,r.read)],
            And[Residents(Image(retired_memory(r.memory,cells.block(key)),r.block_of,r.read)),
            And[Sound[perform(h,Dispose(cells.block(key)))],
            And[CountWords(perform(h,Dispose(cells.block(key))),retired_memory(r.memory,cells.block(key))),
                CellAgreement(perform(h,Dispose(cells.block(key))),retired_memory(r.memory,cells.block(key)),retire_at(cells,key))]]]]]:
    v=cells.block(key)
    actual=actual_terminal_roster(h,r.memory,cells,key,agreement,good,words,known,live,zero,unrooted,none,distinct)
    action=ResidentFrame(retired_memory(r.memory,v))
    admitted:Admitted(r,action)=lambda q:lambda nz:other_storage_unchanged(r.memory,v,r.block_of,r.read(q),raw_distinct(q)(nz))
    physical:RegistryHistory[r,Image(retired_memory(r.memory,v),r.block_of,r.read)]=Next(action,admitted,Stop())
    source:SourceHistory[h,perform(h,Dispose(v))]=NextStep(Terminal(v),Both(zero,unrooted),NoSteps())
    return Both(source,Both(physical,Both(step_residents(r,action,admitted,resident),actual)))
