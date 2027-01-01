"""Continuation chunk and slot-buffer ownership, actual visited slots only.

The constructor allocates the chunk, then (if nonempty) its separate slot
buffer, then publishes into one continuation. Chunk metadata is not an
owning GC slot. The visitor reads chunk[16] and walks the distinct slot
words. Deallocation removes both raw storage mappings. Fresh allocator
identities and valid current chunk/slot pointers are explicit witnesses.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing,And,Both,Inl,Inr,cong,sym,trans
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.core_slot_slices_source import trace,list_slot
from pcc.proof.gc_core_owned_addresses import list_addresses_unique
from pcc.proof.gc_slot_ordinal_freshness import owned_at
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,owned_addresses,AddressesOnce
from pcc.proof.gc_owned_trace_footprint import footprint_within,word_block
from pcc.proof.gc_list_storage_identity import External,Backing,ExternalBacking,publish,preserve_other
from pcc.proof.gc_list_storage_retarget import retire_buffer
from pcc.proof.gc_single_backing_global_freshness import Within


def allocate_chunk_and_slots(raw_owner:Fn[Nat,Maybe[Nat]],owner:Nat,chunk:Nat,slots:Nat)->Fn[Nat,Maybe[Nat]]:
    return publish(publish(raw_owner,owner,chunk),owner,slots)


def both_backings(thing:Fn[Nat,Bool],raw_owner:Fn[Nat,Maybe[Nat]],owner:Nat,chunk:Nat,slots:Nat,
        live:Eq[thing(owner),True],raw_chunk:Eq[thing(chunk),False],raw_slots:Eq[thing(slots),False],
        private_chunk:Eq[raw_owner(chunk),Nothing[Nat]()],private_slots:Eq[raw_owner(slots),Nothing[Nat]()],
        different:Eq[chunk==slots,False])->And[
        Backing[thing,allocate_chunk_and_slots(raw_owner,owner,chunk,slots),External(owner,chunk)],
        Backing[thing,allocate_chunk_and_slots(raw_owner,owner,chunk,slots),External(owner,slots)]]:
    return Both(ExternalBacking(live,raw_chunk,rewrite(different,rewrite(nat_eq_refl(chunk),Refl()))),
        ExternalBacking(live,raw_slots,rewrite(nat_eq_refl(slots),Refl())))


def retire_chunk_and_slots(raw_owner:Fn[Nat,Maybe[Nat]],owner:Nat,chunk:Nat,slots:Nat)->Fn[Nat,Maybe[Nat]]:
    return retire_buffer(retire_buffer(raw_owner,External(owner,slots)),External(owner,chunk))


def retired_both(raw_owner:Fn[Nat,Maybe[Nat]],owner:Nat,chunk:Nat,slots:Nat,apart:Eq[slots==chunk,False])->And[
        Eq[retire_chunk_and_slots(raw_owner,owner,chunk,slots)(chunk),Nothing[Nat]()],
        Eq[retire_chunk_and_slots(raw_owner,owner,chunk,slots)(slots),Nothing[Nat]()]]:
    return Both(rewrite(nat_eq_refl(chunk),Refl()),rewrite(apart,rewrite(nat_eq_refl(slots),Refl())))


def other_unchanged(raw_owner:Fn[Nat,Maybe[Nat]],owner:Nat,chunk:Nat,slots:Nat,q:Nat,
        apart_chunk:Eq[q==chunk,False],apart_slots:Eq[q==slots,False])->Eq[
        retire_chunk_and_slots(allocate_chunk_and_slots(raw_owner,owner,chunk,slots),owner,chunk,slots)(q),raw_owner(q)]:
    return rewrite(apart_chunk,rewrite(apart_slots,Refl()))


def continuation_member(slots:Nat,mapped:Bool,i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(list_slot(slots,mapped,i)),Just(Word(b,o))])->Eq[b,slots]:
    match mapped:
        case True:return sym(cong(word_block,e))
        case False:return impossible(e)


def continuation_footprint(owner:Nat,slots:Nat,mapped:Bool,n:Nat)->And[
        AddressesOnce(owned_addresses(trace(lambda i:list_slot(slots,mapped,i),0,n))),
        Within(External(owner,slots),owned_addresses(trace(lambda i:list_slot(slots,mapped,i),0,n)))]:
    return Both(list_addresses_unique(slots,mapped,n),footprint_within(lambda i:list_slot(slots,mapped,i),External(owner,slots),n,
        lambda i:lambda b:lambda o:lambda bound:lambda e:continuation_member(slots,mapped,i,b,o,e)))
