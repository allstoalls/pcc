"""Actual selected dictionary metadata reset keeps all current Link Reads.

A dictionary's entry hash and index words are numeric, even when the
entries pointer is interior to the same backing. Each actual loop step
needs a readable Count at its exact source destination; the old Count
and a retained Link cannot be the same word. The finite source loop
thus preserves every current nonweak field observation. The subsequent
index load is at the *actual* state after the entry loop. The final
length reset is verified, including the used word at offset 48.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Int,Bool,Fn,Data,Pi,suc,nonneg,negsuc,rewrite
from pcc.proof.prelude import Eq,Refl,List,And,Both,Unit,Tt,trans,cong
from pcc.proof.arithmetic import zero_add
from pcc.proof.memory import Memory,At,Ptr,Link,Count,Done,put,Slot,Field,same_ptr
from pcc.proof.collection import Member
from pcc.proof.collector_refinement import Layout,Reads,step,stores_count,reads_count,reads_ptr
from pcc.proof.root_transfer import put_here,put_away
from pcc.proof.weak_metadata_reads import preserve_reads
from pcc.proof.gc_stopped_history_retained_word import read_link_word,link_count_apart
from pcc.proof.gc_dict_clear_metadata_source import reset_counts,dict_reset_entries,dict_reset_indices,dict_reset_lengths,dict_after_entries,dict_clear_metadata


class CountLoop[b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory](Data):pass


@dataclass(frozen=True)
class CountEnd[b:Nat,start:Nat,stride:Nat,i:Nat,value:Int,m:Memory](CountLoop[b,start,stride,i,0,value,m,m]):pass


@dataclass(frozen=True)
class CountNext[b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory](CountLoop[b,start,stride,i,suc(n),value,m,z]):
    old:Int
    word:Eq[m.heap(b)(start+i*stride),Count(old)]
    tail:CountLoop[b,start,stride,suc(i),n,value,put(m,At(b,0),start+i*stride,Count(value)),z]


def actual_counts(b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory,run:CountLoop[b,start,stride,i,n,value,m,z])->Eq[
        reset_counts(m,b,start,stride,i,n,value),Done(z,Tt())]:
    match n,run:
        case 0,CountEnd():return Refl()
        case _,CountNext(old,word,tail):
            mid=put(m,At(b,0),start+i*stride,Count(value))
            seen=trans(cong(lambda off:m.heap(b)(off),zero_add(start+i*stride)),word)
            return step(stores_count(m,At(b,0),start+i*stride,old,value,seen),
                actual_counts(b,start,stride,suc(i),n-1,value,mid,z,tail))


def count_loop_retained(b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory,run:CountLoop[b,start,stride,i,n,value,m,z],
        q:Nat,o:Nat,p:Ptr,word:Eq[m.heap(q)(o),Link(p)])->Eq[z.heap(q)(o),m.heap(q)(o)]:
    match n,run:
        case 0,CountEnd():return Refl()
        case _,CountNext(old,prior,tail):
            off=start+i*stride
            mid=put(m,At(b,0),off,Count(value))
            separate=link_count_apart(m,q,o,b,off,p,old,word,prior)
            frame:Eq[mid.heap(q)(o),m.heap(q)(o)]=rewrite(zero_add(off),put_away(m,b,off,Count(value),q,o,separate))
            return trans(count_loop_retained(b,start,stride,suc(i),n-1,value,mid,z,tail,q,o,p,trans(frame,word)),frame)


def count_loop_read_word(k:Layout,b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory,run:CountLoop[b,start,stride,i,n,value,m,z],
        slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],q:Nat,o:Nat,role:Int,here:Member[Field(At(q,o),role),slots],
        strong:Eq[role==nonneg(3),False])->Eq[z.heap(q)(o),m.heap(q)(o)]:
    actual=read_link_word(k,m,slots,refs,reads,q,o,role,here,strong)
    return count_loop_retained(b,start,stride,i,n,value,m,z,run,q,o,actual.value,actual.word)


def count_loop_reads(k:Layout,b:Nat,start:Nat,stride:Nat,i:Nat,n:Nat,value:Int,m:Memory,z:Memory,run:CountLoop[b,start,stride,i,n,value,m,z],
        slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs])->Reads[k,z,slots,refs]:
    return preserve_reads(k,m,z,slots,refs,reads,lambda q:lambda o:lambda role:lambda here:lambda strong:
        count_loop_read_word(k,b,start,stride,i,n,value,m,z,run,slots,refs,reads,q,o,role,here,strong))


def after_lengths(m:Memory,obj:Nat)->Memory:
    return put(put(m,At(obj,0),16,Count(nonneg(0))),At(obj,0),48,Count(nonneg(0)))


def actual_lengths(m:Memory,obj:Nat,a:Int,b:Int,first:Eq[m.heap(obj)(16),Count(a)],second:Eq[m.heap(obj)(48),Count(b)])->Eq[
        dict_reset_lengths(m,obj),Done(after_lengths(m,obj),Tt())]:
    mid=put(m,At(obj,0),16,Count(nonneg(0)))
    before=trans(put_away(m,obj,16,Count(nonneg(0)),obj,48,Refl()),second)
    return step(stores_count(m,At(obj,0),16,a,nonneg(0),first),stores_count(mid,At(obj,0),48,b,nonneg(0),before))


def length_word_frame(m:Memory,obj:Nat,a:Int,b:Int,first:Eq[m.heap(obj)(16),Count(a)],second:Eq[m.heap(obj)(48),Count(b)],
        q:Nat,o:Nat,p:Ptr,word:Eq[m.heap(q)(o),Link(p)])->Eq[after_lengths(m,obj).heap(q)(o),m.heap(q)(o)]:
    mid=put(m,At(obj,0),16,Count(nonneg(0)))
    one=put_away(m,obj,16,Count(nonneg(0)),q,o,link_count_apart(m,q,o,obj,16,p,a,word,first))
    prior=trans(put_away(m,obj,16,Count(nonneg(0)),obj,48,Refl()),second)
    return trans(put_away(mid,obj,48,Count(nonneg(0)),q,o,link_count_apart(mid,q,o,obj,48,p,b,trans(one,word),prior)),one)


def length_read_word(k:Layout,m:Memory,obj:Nat,a:Int,b:Int,first:Eq[m.heap(obj)(16),Count(a)],second:Eq[m.heap(obj)(48),Count(b)],
        slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],q:Nat,o:Nat,role:Int,here:Member[Field(At(q,o),role),slots],
        strong:Eq[role==nonneg(3),False])->Eq[after_lengths(m,obj).heap(q)(o),m.heap(q)(o)]:
    actual=read_link_word(k,m,slots,refs,reads,q,o,role,here,strong)
    return length_word_frame(m,obj,a,b,first,second,q,o,actual.value,actual.word)


def length_reads(k:Layout,m:Memory,obj:Nat,a:Int,b:Int,first:Eq[m.heap(obj)(16),Count(a)],second:Eq[m.heap(obj)(48),Count(b)],
        slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs])->Reads[k,after_lengths(m,obj),slots,refs]:
    return preserve_reads(k,m,after_lengths(m,obj),slots,refs,reads,lambda q:lambda o:lambda role:lambda here:lambda strong:
        length_read_word(k,m,obj,a,b,first,second,slots,refs,reads,q,o,role,here,strong))


def actual_used_zero(m:Memory,obj:Nat)->Eq[after_lengths(m,obj).heap(obj)(48),Count(nonneg(0))]:
    return put_here(put(m,At(obj,0),16,Count(nonneg(0))),obj,48,Count(nonneg(0)))


def actual_dict_no_tables(m:Memory,obj:Nat,capacity:Eq[m.heap(obj)(24),Count(nonneg(1))])->Eq[
        dict_clear_metadata(m,obj),Done(m,Tt())]:
    return rewrite(reads_count(m,At(obj,0),24,nonneg(1),capacity),Refl())


class DictRows[m:Memory,mid:Memory,z:Memory,obj:Nat](Data):pass


@dataclass(frozen=True)
class MappedDictRows[m:Memory,mid:Memory,z:Memory,obj:Nat](DictRows[m,mid,z,obj]):
    backing:Nat
    entry_offset:Nat
    used:Nat
    initial_capacity:Nat
    capacity_word:Eq[m.heap(obj)(24),Count(nonneg(initial_capacity))]
    mapped:Eq[nonneg(initial_capacity)==nonneg(1),False]
    entries:Eq[m.heap(obj)(40),Link(At(backing,entry_offset))]
    used_word:Eq[m.heap(obj)(48),Count(nonneg(used))]
    entry_resets:CountLoop[backing,entry_offset,24,0,used,nonneg(0),m,mid]
    index_block:Nat
    index_offset:Nat
    capacity:Nat
    indices:Eq[mid.heap(obj)(32),Link(At(index_block,index_offset))]
    actual_capacity:Eq[mid.heap(obj)(24),Count(nonneg(capacity))]
    index_resets:CountLoop[index_block,index_offset,8,0,capacity,negsuc(0),mid,z]
    length:Int
    length_word:Eq[z.heap(obj)(16),Count(length)]
    used_after:Int
    used_after_word:Eq[z.heap(obj)(48),Count(used_after)]


def actual_dict_rows(m:Memory,mid:Memory,z:Memory,obj:Nat,rows:DictRows[m,mid,z,obj])->Eq[
        dict_clear_metadata(m,obj),Done(after_lengths(z,obj),Tt())]:
    entry:Eq[dict_reset_entries(m,obj,At(rows.backing,rows.entry_offset)),Done(mid,Tt())]=rewrite(reads_count(m,At(obj,0),48,nonneg(rows.used),rows.used_word),
        actual_counts(rows.backing,rows.entry_offset,24,0,rows.used,nonneg(0),m,mid,rows.entry_resets))
    indices:Eq[dict_reset_indices(mid,obj,At(rows.index_block,rows.index_offset)),Done(z,Tt())]=rewrite(reads_count(mid,At(obj,0),24,nonneg(rows.capacity),rows.actual_capacity),
        actual_counts(rows.index_block,rows.index_offset,8,0,rows.capacity,negsuc(0),mid,z,rows.index_resets))
    after:Eq[dict_after_entries(mid,obj),Done(after_lengths(z,obj),Tt())]=step(reads_ptr(mid,At(obj,0),32,At(rows.index_block,rows.index_offset),rows.indices),
        step(indices,actual_lengths(z,obj,rows.length,rows.used_after,rows.length_word,rows.used_after_word)))
    return rewrite(reads_count(m,At(obj,0),24,nonneg(rows.initial_capacity),rows.capacity_word),
        rewrite(rows.mapped,step(reads_ptr(m,At(obj,0),40,At(rows.backing,rows.entry_offset),rows.entries),step(entry,after))))


def actual_dict_retained_reads(k:Layout,m:Memory,mid:Memory,z:Memory,obj:Nat,rows:DictRows[m,mid,z,obj],
        slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs])->And[
            Eq[dict_clear_metadata(m,obj),Done(after_lengths(z,obj),Tt())],And[
                Reads[k,after_lengths(z,obj),slots,refs],Eq[after_lengths(z,obj).heap(obj)(48),Count(nonneg(0))]]]:
    first=count_loop_reads(k,rows.backing,rows.entry_offset,24,0,rows.used,nonneg(0),m,mid,rows.entry_resets,slots,refs,reads)
    second=count_loop_reads(k,rows.index_block,rows.index_offset,8,0,rows.capacity,negsuc(0),mid,z,rows.index_resets,slots,refs,first)
    return Both(actual_dict_rows(m,mid,z,obj,rows),Both(
        length_reads(k,z,obj,rows.length,rows.used_after,rows.length_word,rows.used_after_word,slots,refs,second),actual_used_zero(z,obj)))


# The post-metadata dictionary visitor reads used == 0. Any admitted
# nonzero proof fuel suffices, independently of limit and callback.
# The visitor returns without invoking that callback. This is an actual
# source rescan conclusion, not freezing the pre-clear World slot list.
from pcc.proof.dict_slots_source import visit_dict_slots
from pcc.proof.memory import World,Out
from pcc.proof.prelude import Nil
from pcc.proof.collector_refinement import NoSlots
from pcc.proof.core_slot_slices_source import trace,dict_slot


def actual_zero_used_visit(w:World,m:Memory,obj:Nat,fuel:Nat,limit:Int,visitor:Fn[Memory,Ptr,Int,Out[Unit]],context:Ptr,
        used:Eq[m.heap(obj)(48),Count(nonneg(0))])->Eq[
            visit_dict_slots(suc(fuel),w,m,At(obj,0),nonneg(0),limit,visitor,context),Done(m,Both(nonneg(0),nonneg(0)))]:
    return rewrite(reads_count(m,At(obj,0),48,nonneg(0),used),Refl())


def actual_dict_metadata_rescan(w:World,m:Memory,mid:Memory,z:Memory,obj:Nat,rows:DictRows[m,mid,z,obj],fuel:Nat,limit:Int,
        visitor:Fn[Memory,Ptr,Int,Out[Unit]],context:Ptr)->And[Eq[dict_clear_metadata(m,obj),Done(after_lengths(z,obj),Tt())],
            Eq[visit_dict_slots(suc(fuel),w,after_lengths(z,obj),At(obj,0),nonneg(0),limit,visitor,context),
                Done(after_lengths(z,obj),Both(nonneg(0),nonneg(0)))]]:
    return Both(actual_dict_rows(m,mid,z,obj,rows),actual_zero_used_visit(w,after_lengths(z,obj),obj,fuel,limit,visitor,context,actual_used_zero(z,obj)))


def empty_dict_new_reads(k:Layout,m:Memory,entries:Nat,mapped:Bool,present:Fn[Nat,Bool])->Reads[
        k,m,trace(lambda i:dict_slot(entries,mapped,present,i),0,0),Nil()]:
    return NoSlots()
