"""From actual ordinal geometry to single-backing footprint observations."""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg,suc,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Maybe,Just,Nothing,Inl,Inr,cong,sym,trans
from pcc.proof.arithmetic import nat_eq_true,band_left,zero_add
from pcc.proof.memory import Slot,At,Field,advance
from pcc.proof.collector_refinement import look
from pcc.proof.collector_verdict import or_other
from pcc.proof.core_slot_slices_source import trace,list_slot,tuple_slot,set_slot,dict_slot
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,owned_addresses,present,AddressesOnce
from pcc.proof.gc_slot_ordinal_freshness import owned_at,address_trace,trace_addresses,view_address,NoAddress,HasAddress,NoAlias,distinct_actual_trace
from pcc.proof.gc_core_owned_addresses import offset_of,tuple_injective,set_injective,dictionary_injective
from pcc.proof.gc_list_storage_identity import Storage,Inline,External,block_of,items_pointer,slot_pointer,canonical_slot
from pcc.proof.gc_single_backing_global_freshness import Within


class BlockRows[base:Nat,rows:List[WordAddress]](Data):pass

@dataclass(frozen=True)
class BlockEnd[base:Nat](BlockRows[base,Nil()]):pass

@dataclass(frozen=True)
class BlockNext[base:Nat,b:Nat,o:Nat,rest:List[WordAddress]](BlockRows[base,Cons(Word(b,o),rest)]):
    same:Eq[b,base]
    more:BlockRows[base,rest]


def block_membership(base:Nat,rows:List[WordAddress],blocks:BlockRows[base,rows],b:Nat,o:Nat,
        here:Eq[present(b,o,rows),True])->Eq[b,base]:
    match rows,blocks:
        case Nil(),BlockEnd():return impossible(here)
        case Cons(Word(c,p),rest),BlockNext(same,more):
            match look(b==c and o==p):
                case Inl(hit):return trans(nat_eq_true(b,c,band_left(b==c,o==p,hit)),same)
                case Inr(miss):
                    tail:Eq[present(b,o,rest),True]=or_other(b==c and o==p,present(b,o,rest),here,miss)
                    return block_membership(base,rest,more,b,o,tail)


def trace_blocks(inspect:Fn[Nat,Maybe[Slot]],base:Nat,limit:Nat,start:Nat,count:Nat,
        fits:Eq[start+count<=limit,True],
        meaning:Pi[Nat,lambda i:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[i<limit,True],
            Eq[owned_at(inspect(i)),Just(Word(b,o))],Eq[b,base]]]]])->BlockRows[base,address_trace(inspect,start,count)]:
    match count:
        case 0:return BlockEnd()
        case _:
            tail=trace_blocks(inspect,base,limit,suc(start),count-1,linear(fits),meaning)
            match view_address(owned_at(inspect(start))):
                case NoAddress(no):return rewrite(no,tail)
                case HasAddress(b,o,yes):
                    return rewrite(yes,BlockNext(meaning(start)(b)(o)(linear(fits))(yes),tail))


def footprint_within(inspect:Fn[Nat,Maybe[Slot]],storage:Storage,n:Nat,
        meaning:Pi[Nat,lambda i:Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[i<n,True],
            Eq[owned_at(inspect(i)),Just(Word(b,o))],Eq[b,block_of(storage)]]]]])->Within(storage,owned_addresses(trace(inspect,0,n))):
    blocks=trace_blocks(inspect,block_of(storage),n,0,n,linear(),meaning)
    return lambda b:lambda o:lambda here:block_membership(block_of(storage),address_trace(inspect,0,n),blocks,b,o,
        trans(sym(cong(lambda xs:present(b,o,xs),trace_addresses(inspect,0,n))),here))


def word_block(slot:Maybe[WordAddress])->Nat:
    match slot:
        case Just(Word(b,_)):return b
        case Nothing():return 0


def normalized_list_visit(s:Storage,i:Nat)->Maybe[Slot]:
    return Just(canonical_slot(s,i))


def actual_list_pointer(s:Storage,i:Nat)->Eq[advance(items_pointer(s),i*8),slot_pointer(s,i)]:
    match s:
        case Inline(_):return Refl()
        case External(_,_):return cong(lambda o:At(block_of(s),o),zero_add(i*8))


def is_inline(s:Storage)->Bool:
    match s:
        case Inline(_):return True
        case External(_,_):return False


def list_offset(s:Storage,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(normalized_list_visit(s,i)),Just(Word(b,o))])->Eq[
        (40 if is_inline(s) else 0)+i*8,o]:
    match s:
        case Inline(_):return cong(offset_of,e)
        case External(_,_):return linear(cong(offset_of,e))




def normalized_list_unique(s:Storage,n:Nat)->AddressesOnce(owned_addresses(trace(lambda i:normalized_list_visit(s,i),0,n))):
    return distinct_actual_trace(lambda i:normalized_list_visit(s,i),n,0,n,linear(),
        lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(less,list_offset(s,i,b,o,a),list_offset(s,j,b,o,c)))


def normalized_list_member(s:Storage,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(normalized_list_visit(s,i)),Just(Word(b,o))])->Eq[b,block_of(s)]:
    match s:
        case Inline(_):return sym(cong(word_block,e))
        case External(_,_):return sym(cong(word_block,e))


def normalized_list_within(s:Storage,n:Nat)->Within(s,owned_addresses(trace(lambda i:normalized_list_visit(s,i),0,n))):
    return footprint_within(lambda i:normalized_list_visit(s,i),s,n,
        lambda i:lambda b:lambda o:lambda bound:lambda e:normalized_list_member(s,i,b,o,e))

def tuple_member(owner:Nat,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(tuple_slot(owner,i)),Just(Word(b,o))])->Eq[b,owner]:
    return sym(cong(word_block,e))


def set_member(entries:Nat,mapped:Bool,occupied:Fn[Nat,Bool],i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(set_slot(entries,mapped,occupied,i)),Just(Word(b,o))])->Eq[b,entries]:
    match look(mapped and occupied(i)):
        case Inl(yes):
            same:Eq[owned_at(set_slot(entries,mapped,occupied,i)),Just(Word(entries,i*16+8))]=rewrite(yes,Refl())
            return sym(cong(word_block,trans(sym(same),e)))
        case Inr(no):
            none:Eq[owned_at(set_slot(entries,mapped,occupied,i)),Nothing[WordAddress]()]=rewrite(no,Refl())
            absent:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(none),e)
            return impossible(absent)


def dict_member(entries:Nat,mapped:Bool,occupied:Fn[Nat,Bool],i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(dict_slot(entries,mapped,occupied,i)),Just(Word(b,o))])->Eq[b,entries]:
    match look(mapped and occupied(i//2)):
        case Inl(yes):
            same:Eq[owned_at(dict_slot(entries,mapped,occupied,i)),Just(Word(entries,(i//2)*24+(16 if i%2==0 else 8)))]=rewrite(yes,Refl())
            return sym(cong(word_block,trans(sym(same),e)))
        case Inr(no):
            none:Eq[owned_at(dict_slot(entries,mapped,occupied,i)),Nothing[WordAddress]()]=rewrite(no,Refl())
            absent:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(none),e)
            return impossible(absent)


def tuple_within(owner:Nat,n:Nat)->Within(Inline(owner),owned_addresses(trace(lambda i:tuple_slot(owner,i),0,n))):
    return footprint_within(lambda i:tuple_slot(owner,i),Inline(owner),n,
        lambda i:lambda b:lambda o:lambda bound:lambda e:tuple_member(owner,i,b,o,e))


def set_within(owner:Nat,entries:Nat,mapped:Bool,occupied:Fn[Nat,Bool],n:Nat)->Within(
        External(owner,entries),owned_addresses(trace(lambda i:set_slot(entries,mapped,occupied,i),0,n))):
    return footprint_within(lambda i:set_slot(entries,mapped,occupied,i),External(owner,entries),n,
        lambda i:lambda b:lambda o:lambda bound:lambda e:set_member(entries,mapped,occupied,i,b,o,e))


def dict_within(owner:Nat,entries:Nat,mapped:Bool,occupied:Fn[Nat,Bool],n:Nat)->Within(
        External(owner,entries),owned_addresses(trace(lambda i:dict_slot(entries,mapped,occupied,i),0,n))):
    return footprint_within(lambda i:dict_slot(entries,mapped,occupied,i),External(owner,entries),n,
        lambda i:lambda b:lambda o:lambda bound:lambda e:dict_member(entries,mapped,occupied,i,b,o,e))
