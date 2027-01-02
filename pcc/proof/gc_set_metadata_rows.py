"""Actual capacity-wide set metadata reset and previously NULL key frame.

The source writes each key NULL, then numeric hash zero. The key store
is idempotent for any already-NULL physical Link, even if that word is
the current source destination. A subsequent Count write cannot alias
that Link. Thus previously cleared NULL keys remain NULL throughout
the actual capacity loop. The old key observation is not an assertion
that a dummy/tombstone is an owning graph edge.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Int,Bool,Data,suc,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,And,Both,Tt,trans,cong,Inl,Inr,sym
from pcc.proof.memory import Memory,At,Ptr,Null,Link,Count,Done,put,same_ptr,store
from pcc.proof.arithmetic import zero_add,nat_eq_true,band_left,band_right
from pcc.proof.collector_refinement import look,step,stored,stores_count
from pcc.proof.root_transfer import put_away,put_here
from pcc.proof.gc_stopped_history_retained_word import link_count_apart,read_link_word
from pcc.proof.gc_set_channel_metadata_source import set_reset_rows


def null_key(m:Memory,b:Nat,start:Nat,i:Nat)->Memory:
    return put(m,At(b,start+i*16+8),0,Link(Null()))


def cleared_entry(m:Memory,b:Nat,start:Nat,i:Nat)->Memory:
    return put(null_key(m,b,start,i),At(b,start+i*16),0,Count(nonneg(0)))


class SetRows[b:Nat,start:Nat,i:Nat,n:Nat,m:Memory,z:Memory](Data):pass


@dataclass(frozen=True)
class SetEnd[b:Nat,start:Nat,i:Nat,m:Memory](SetRows[b,start,i,0,m,m]):pass


@dataclass(frozen=True)
class SetNext[b:Nat,start:Nat,i:Nat,n:Nat,m:Memory,z:Memory](SetRows[b,start,i,suc(n),m,z]):
    key:Ptr
    word:Eq[m.heap(b)(start+i*16+8),Link(key)]
    old_hash:Int
    hash_word:Eq[null_key(m,b,start,i).heap(b)(start+i*16),Count(old_hash)]
    tail:SetRows[b,start,suc(i),n,cleared_entry(m,b,start,i),z]


def set_actual_rows(b:Nat,start:Nat,i:Nat,n:Nat,m:Memory,z:Memory,rows:SetRows[b,start,i,n,m,z])->Eq[
        set_reset_rows(m,b,start,i,n),Done(z,Tt())]:
    match n,rows:
        case 0,SetEnd():return Refl()
        case _,SetNext(key,word,old,hashword,tail):
            o=start+i*16+8
            h=start+i*16
            one=null_key(m,b,start,i)
            keywritten:Eq[store(m,At(b,0),o,Link(Null())),Done(one,Tt())]=rewrite(zero_add(o),
                cong(lambda cell:stored(m,At(b,o),0,Link(Null()),cell),word))
            hashwritten:Eq[store(one,At(b,0),h,Count(nonneg(0))),Done(cleared_entry(m,b,start,i),Tt())]=rewrite(zero_add(h),
                stores_count(one,At(b,h),0,old,nonneg(0),hashword))
            return step(keywritten,step(hashwritten,set_actual_rows(b,start,suc(i),n-1,cleared_entry(m,b,start,i),z,tail)))


def null_store_retains(m:Memory,b:Nat,o:Nat,q:Nat,p:Nat,word:Eq[m.heap(q)(p),Link(Null())])->Eq[
        put(m,At(b,o),0,Link(Null())).heap(q)(p),m.heap(q)(p)]:
    match look(same_ptr(At(q,p),At(b,o))):
        case Inr(no):return put_away(m,b,o,Link(Null()),q,p,no)
        case Inl(yes):
            match nat_eq_true(q,b,band_right(p==o,q==b,yes)),nat_eq_true(p,o,band_left(p==o,q==b,yes)):
                case Refl(),Refl():return trans(put_here(m,b,o,Link(Null())),sym(word))


def one_set_null_retains(m:Memory,b:Nat,start:Nat,i:Nat,old:Int,hashword:Eq[null_key(m,b,start,i).heap(b)(start+i*16),Count(old)],
        q:Nat,p:Nat,word:Eq[m.heap(q)(p),Link(Null())])->Eq[cleared_entry(m,b,start,i).heap(q)(p),m.heap(q)(p)]:
    o=start+i*16+8
    h=start+i*16
    one=null_key(m,b,start,i)
    first:Eq[one.heap(q)(p),m.heap(q)(p)]=null_store_retains(m,b,o,q,p,word)
    apart=link_count_apart(one,q,p,b,h,Null(),old,trans(first,word),hashword)
    second:Eq[cleared_entry(m,b,start,i).heap(q)(p),one.heap(q)(p)]=put_away(one,b,h,Count(nonneg(0)),q,p,apart)
    return trans(second,first)


def set_rows_keep_null(b:Nat,start:Nat,i:Nat,n:Nat,m:Memory,z:Memory,rows:SetRows[b,start,i,n,m,z],q:Nat,p:Nat,
        word:Eq[m.heap(q)(p),Link(Null())])->Eq[z.heap(q)(p),m.heap(q)(p)]:
    match n,rows:
        case 0,SetEnd():return Refl()
        case _,SetNext(_,_,old,hashword,tail):
            first=one_set_null_retains(m,b,start,i,old,hashword,q,p,word)
            return trans(set_rows_keep_null(b,start,suc(i),n-1,cleared_entry(m,b,start,i),z,tail,q,p,trans(first,word)),first)


def one_set_nulls_current(m:Memory,b:Nat,start:Nat,i:Nat,old:Int,hashword:Eq[null_key(m,b,start,i).heap(b)(start+i*16),Count(old)])->Eq[
        cleared_entry(m,b,start,i).heap(b)(start+i*16+8),Link(Null())]:
    o=start+i*16+8
    h=start+i*16
    one=null_key(m,b,start,i)
    first:Eq[one.heap(b)(o),Link(Null())]=put_here(m,b,o,Link(Null()))
    apart=link_count_apart(one,b,o,b,h,Null(),old,first,hashword)
    second:Eq[cleared_entry(m,b,start,i).heap(b)(o),one.heap(b)(o)]=put_away(one,b,h,Count(nonneg(0)),b,o,apart)
    return trans(second,first)


# Every actual row in the finite source capacity visit has a NULL key.
# Previously completed keys need no numeric address/stride proof across
# later key stores: even aliasing NULL writes are idempotent.
from pcc.proof.runtime import impossible,linear


def all_set_keys_null(b:Nat,start:Nat,i:Nat,n:Nat,m:Memory,z:Memory,rows:SetRows[b,start,i,n,m,z],j:Nat,
        lower:Eq[i<=j,True],upper:Eq[j<i+n,True])->Eq[z.heap(b)(start+j*16+8),Link(Null())]:
    match n,rows:
        case 0,SetEnd():
            bad:Eq[False,True]=linear(lower,upper)
            return impossible(bad)
        case _,SetNext(_,_,old,hashword,tail):
            mid=cleared_entry(m,b,start,i)
            match look(suc(i)<=j):
                case Inr(no):
                    same:Eq[j,i]=linear(lower,no)
                    match same:
                        case Refl():
                            current=one_set_nulls_current(m,b,start,i,old,hashword)
                            return trans(set_rows_keep_null(b,start,suc(i),n-1,mid,z,tail,b,start+i*16+8,current),current)
                case Inl(below):
                    above:Eq[j<suc(i)+(n-1),True]=linear(upper)
                    return all_set_keys_null(b,start,suc(i),n-1,mid,z,tail,j,below,above)


# The actual source then writes size and fill (not capacity) to zero.
from pcc.proof.runtime import Pi,Fn
from pcc.proof.memory import is_null,Slot,Field
from pcc.proof.prelude import List,Nil
from pcc.proof.collector_refinement import reads_count,reads_ptr,Layout,Reads,NoSlots
from pcc.proof.gc_set_channel_metadata_source import set_reset_lengths,set_reset_entries,set_clear_metadata
from pcc.proof.core_slot_slices_source import set_slot,trace


def set_after_lengths(m:Memory,obj:Nat)->Memory:
    return put(put(m,At(obj,0),16,Count(nonneg(0))),At(obj,0),32,Count(nonneg(0)))


def actual_set_lengths(m:Memory,obj:Nat,size:Int,fill:Int,size_word:Eq[m.heap(obj)(16),Count(size)],fill_word:Eq[m.heap(obj)(32),Count(fill)])->Eq[
        set_reset_lengths(m,obj),Done(set_after_lengths(m,obj),Tt())]:
    one=put(m,At(obj,0),16,Count(nonneg(0)))
    before=trans(put_away(m,obj,16,Count(nonneg(0)),obj,32,Refl()),fill_word)
    return step(stores_count(m,At(obj,0),16,size,nonneg(0),size_word),stores_count(one,At(obj,0),32,fill,nonneg(0),before))


def set_lengths_keep_link(m:Memory,obj:Nat,size:Int,fill:Int,size_word:Eq[m.heap(obj)(16),Count(size)],fill_word:Eq[m.heap(obj)(32),Count(fill)],
        q:Nat,o:Nat,p:Ptr,word:Eq[m.heap(q)(o),Link(p)])->Eq[set_after_lengths(m,obj).heap(q)(o),m.heap(q)(o)]:
    one=put(m,At(obj,0),16,Count(nonneg(0)))
    first=put_away(m,obj,16,Count(nonneg(0)),q,o,link_count_apart(m,q,o,obj,16,p,size,word,size_word))
    before=trans(put_away(m,obj,16,Count(nonneg(0)),obj,32,Refl()),fill_word)
    second=put_away(one,obj,32,Count(nonneg(0)),q,o,link_count_apart(one,q,o,obj,32,p,fill,trans(first,word),before))
    return trans(second,first)


class MappedSet[m:Memory,z:Memory,obj:Nat,b:Nat,start:Nat,capacity:Nat](Data):pass


@dataclass(frozen=True)
class ActualMappedSet[m:Memory,z:Memory,obj:Nat,b:Nat,start:Nat,capacity:Nat](MappedSet[m,z,obj,b,start,capacity]):
    entries:Eq[m.heap(obj)(40),Link(At(b,start))]
    capacity_word:Eq[m.heap(obj)(24),Count(nonneg(capacity))]
    reset:SetRows[b,start,0,capacity,m,z]
    size:Int
    fill:Int
    size_word:Eq[z.heap(obj)(16),Count(size)]
    fill_word:Eq[z.heap(obj)(32),Count(fill)]


def actual_set_mapped(m:Memory,z:Memory,obj:Nat,b:Nat,start:Nat,capacity:Nat,rows:MappedSet[m,z,obj,b,start,capacity])->Eq[
        set_clear_metadata(m,obj),Done(set_after_lengths(z,obj),Tt())]:
    entries:Eq[set_reset_entries(m,obj,At(b,start)),Done(z,Tt())]=rewrite(reads_count(m,At(obj,0),24,nonneg(capacity),rows.capacity_word),
        set_actual_rows(b,start,0,capacity,m,z,rows.reset))
    return step(reads_ptr(m,At(obj,0),40,At(b,start),rows.entries),
        step(entries,actual_set_lengths(z,obj,rows.size,rows.fill,rows.size_word,rows.fill_word)))


def actual_set_final_null(m:Memory,z:Memory,obj:Nat,b:Nat,start:Nat,capacity:Nat,rows:MappedSet[m,z,obj,b,start,capacity],i:Nat,
        here:Eq[i<capacity,True])->Eq[set_after_lengths(z,obj).heap(b)(start+i*16+8),Link(Null())]:
    before=all_set_keys_null(b,start,0,capacity,m,z,rows.reset,i,linear(),rewrite(zero_add(capacity),here))
    return trans(set_lengths_keep_link(z,obj,rows.size,rows.fill,rows.size_word,rows.fill_word,b,start+i*16+8,Null(),before),before)


# Exact family-4 visitor presence: a key is visited only when nonnull
# and different from the set dummy. All the actual keys being NULL
# determines an empty post-metadata roster, despite unchanged capacity.
def actual_present(m:Memory,b:Nat,dummy:Ptr,i:Nat)->Bool:
    match m.heap(b)(i*16+8):
        case Link(key):return not is_null(key) and not same_ptr(key,dummy)
        case _:return False


def absent_key(m:Memory,b:Nat,dummy:Ptr,i:Nat,word:Eq[m.heap(b)(i*16+8),Link(Null())])->Eq[actual_present(m,b,dummy,i),False]:
    return rewrite(word,Refl())


def empty_set_trace(m:Memory,b:Nat,dummy:Ptr,i:Nat,n:Nat,capacity:Nat,fit:Eq[i+n<=capacity,True],
        nulls:Pi[Nat,lambda j:Fn[Eq[j<capacity,True],Eq[m.heap(b)(j*16+8),Link(Null())]]])->Eq[
            trace(lambda j:set_slot(b,True,lambda q:actual_present(m,b,dummy,q),j),i,n),Nil[Slot]()]:
    match n:
        case 0:return Refl()
        case _:
            there:Eq[i<capacity,True]=linear(fit)
            tail:Eq[suc(i)+(n-1)<=capacity,True]=linear(fit)
            return rewrite(absent_key(m,b,dummy,i,nulls(i)(there)),empty_set_trace(m,b,dummy,suc(i),n-1,capacity,tail,nulls))


def actual_set_post_roster(m:Memory,z:Memory,obj:Nat,b:Nat,capacity:Nat,rows:MappedSet[m,z,obj,b,0,capacity],dummy:Ptr)->And[
        Eq[set_clear_metadata(m,obj),Done(set_after_lengths(z,obj),Tt())],Eq[
            trace(lambda j:set_slot(b,True,lambda q:actual_present(set_after_lengths(z,obj),b,dummy,q),j),0,capacity),Nil[Slot]()]]:
    return Both(actual_set_mapped(m,z,obj,b,0,capacity,rows),empty_set_trace(set_after_lengths(z,obj),b,dummy,0,capacity,capacity,linear(),
        lambda j:lambda valid:trans(sym(cong(lambda off:set_after_lengths(z,obj).heap(b)(off+8),zero_add(j*16))),actual_set_final_null(m,z,obj,b,0,capacity,rows,j,valid))))


# Other backing allocations are untouched. A read from the same backing
# may be retained when its actual word is already NULL (the preceding
# clear pass, not the metadata loop, consumes the owning reference).
from pcc.proof.prelude import Or
from pcc.proof.collector_free import and_no
from pcc.proof.collection import Member
from pcc.proof.weak_metadata_reads import preserve_reads


def set_rows_other_block(b:Nat,start:Nat,i:Nat,n:Nat,m:Memory,z:Memory,rows:SetRows[b,start,i,n,m,z],q:Nat,o:Nat,
        other:Eq[q==b,False])->Eq[z.heap(q)(o),m.heap(q)(o)]:
    match n,rows:
        case 0,SetEnd():return Refl()
        case _,SetNext(_,_,_,_,tail):
            key=start+i*16+8
            h=start+i*16
            one=null_key(m,b,start,i)
            mid=cleared_entry(m,b,start,i)
            first:Eq[one.heap(q)(o),m.heap(q)(o)]=put_away(m,b,key,Link(Null()),q,o,and_no(o==key,q==b,other))
            second:Eq[mid.heap(q)(o),one.heap(q)(o)]=put_away(one,b,h,Count(nonneg(0)),q,o,and_no(o==h,q==b,other))
            return trans(set_rows_other_block(b,start,suc(i),n-1,mid,z,tail,q,o,other),trans(second,first))


def set_rows_retained_word(b:Nat,start:Nat,i:Nat,n:Nat,m:Memory,z:Memory,rows:SetRows[b,start,i,n,m,z],q:Nat,o:Nat,
        admitted:Or[Eq[q==b,False],Eq[m.heap(q)(o),Link(Null())]])->Eq[z.heap(q)(o),m.heap(q)(o)]:
    match admitted:
        case Inl(other):return set_rows_other_block(b,start,i,n,m,z,rows,q,o,other)
        case Inr(nullword):return set_rows_keep_null(b,start,i,n,m,z,rows,q,o,nullword)


def set_mapped_read_word(k:Layout,m:Memory,z:Memory,obj:Nat,b:Nat,start:Nat,capacity:Nat,rows:MappedSet[m,z,obj,b,start,capacity],
        slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],q:Nat,o:Nat,role:Int,here:Member[Field(At(q,o),role),slots],
        nonweak:Eq[role==nonneg(3),False],admitted:Or[Eq[q==b,False],Eq[m.heap(q)(o),Link(Null())]])->Eq[
            set_after_lengths(z,obj).heap(q)(o),m.heap(q)(o)]:
    actual=read_link_word(k,m,slots,refs,reads,q,o,role,here,nonweak)
    first=set_rows_retained_word(b,start,0,capacity,m,z,rows.reset,q,o,admitted)
    return trans(set_lengths_keep_link(z,obj,rows.size,rows.fill,rows.size_word,rows.fill_word,q,o,actual.value,trans(first,actual.word)),first)


def actual_set_retained_reads(k:Layout,m:Memory,z:Memory,obj:Nat,b:Nat,start:Nat,capacity:Nat,rows:MappedSet[m,z,obj,b,start,capacity],
        slots:List[Slot],refs:List[Nat],reads:Reads[k,m,slots,refs],
        admitted:Pi[Nat,lambda q:Pi[Nat,lambda o:Pi[Int,lambda role:Fn[
            Member[Field(At(q,o),role),slots],Eq[role==nonneg(3),False],Or[Eq[q==b,False],Eq[m.heap(q)(o),Link(Null())]]]]]])->And[
            Eq[set_clear_metadata(m,obj),Done(set_after_lengths(z,obj),Tt())],Reads[k,set_after_lengths(z,obj),slots,refs]]:
    return Both(actual_set_mapped(m,z,obj,b,start,capacity,rows),preserve_reads(k,m,set_after_lengths(z,obj),slots,refs,reads,
        lambda q:lambda o:lambda role:lambda here:lambda nonweak:
            set_mapped_read_word(k,m,z,obj,b,start,capacity,rows,slots,refs,reads,q,o,role,here,nonweak,admitted(q)(o)(role)(here)(nonweak))))
