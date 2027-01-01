"""Owned slot uniqueness for the actual core ordinal formulas."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,linear,impossible,rewrite
from pcc.proof.prelude import Eq,Refl,Maybe,Just,Nothing,Inl,Inr,Empty,trans,sym,cong
from pcc.proof.collector_refinement import look,branch,otherwise
from pcc.proof.core_slot_slices_source import list_slot,tuple_slot,set_slot,channel_core_slot,channel_endpoint_slot,instance_slot,weak_slot,dict_slot,trace
from pcc.proof.division import division,mod_less
from pcc.proof.gc_disposal_physical_slot_freshness import WordAddress,Word,owned_addresses,AddressesOnce
from pcc.proof.gc_slot_ordinal_freshness import owned_at,NoAlias,distinct_actual_trace


def offset_of(word:Maybe[WordAddress])->Nat:
    match word:
        case Just(Word(_,o)):return o
        case Nothing():return 0


def offset_list(items:Nat,mapped:Bool,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(list_slot(items,mapped,i)),Just(Word(b,o))])->Eq[i*8,o]:
    match mapped:
        case True:return cong(offset_of,e)
        case False:return impossible(e)


def offset_tuple(owner:Nat,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(tuple_slot(owner,i)),Just(Word(b,o))])->Eq[24+i*8,o]:
    return cong(offset_of,e)


def offset_set(entries:Nat,mapped:Bool,present:Fn[Nat,Bool],i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(set_slot(entries,mapped,present,i)),Just(Word(b,o))])->Eq[i*16+8,o]:
    match look(mapped and present(i)):
        case Inl(yes):
            return cong(offset_of,trans(sym(cong(owned_at,branch(yes,Refl()))),e))
        case Inr(no):
            absent:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(cong(owned_at,otherwise(no,Refl()))),e)
            return impossible(absent)


def offset_channel(owner:Nat,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(channel_core_slot(owner,i)),Just(Word(b,o))])->Eq[128+i*8,o]:
    return cong(offset_of,e)


def offset_instance(owner:Nat,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(instance_slot(owner,i)),Just(Word(b,o))])->Eq[16+i*8,o]:
    match i:
        case 0:return impossible(e)
        case _:
            offset:Eq[24+(i-1)*8,o]=cong(offset_of,e)
            return linear(offset)


def offset_weak(owner:Nat,i:Nat,b:Nat,o:Nat,e:Eq[owned_at(weak_slot(owner,i)),Just(Word(b,o))])->Eq[16+i*8,o]:
    match i:
        case 0:return impossible(e)
        case _:return cong(offset_of,e)


def list_injective(items:Nat,mapped:Bool,n:Nat)->NoAlias(lambda i:list_slot(items,mapped,i),n):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(less,offset_list(items,mapped,i,b,o,a),offset_list(items,mapped,j,b,o,c))


def tuple_injective(owner:Nat,n:Nat)->NoAlias(lambda i:tuple_slot(owner,i),n):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(less,offset_tuple(owner,i,b,o,a),offset_tuple(owner,j,b,o,c))


def set_injective(entries:Nat,mapped:Bool,present:Fn[Nat,Bool],n:Nat)->NoAlias(lambda i:set_slot(entries,mapped,present,i),n):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(less,offset_set(entries,mapped,present,i,b,o,a),offset_set(entries,mapped,present,j,b,o,c))


def channel_injective(owner:Nat,n:Nat)->NoAlias(lambda i:channel_core_slot(owner,i),n):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(less,offset_channel(owner,i,b,o,a),offset_channel(owner,j,b,o,c))


def endpoint_injective(owner:Nat)->NoAlias(lambda i:channel_endpoint_slot(owner,i),1):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(less,bound)


def instance_injective(owner:Nat,n:Nat)->NoAlias(lambda i:instance_slot(owner,i),n):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(less,offset_instance(owner,i,b,o,a),offset_instance(owner,j,b,o,c))


def weak_injective(owner:Nat,n:Nat)->NoAlias(lambda i:weak_slot(owner,i),n):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:linear(less,offset_weak(owner,i,b,o,a),offset_weak(owner,j,b,o,c))


def dictionary_offset(i:Nat)->Nat:
    return (i//2)*24+(16 if i%2==0 else 8)


def offset_dict(entries:Nat,mapped:Bool,present:Fn[Nat,Bool],i:Nat,b:Nat,o:Nat,
        e:Eq[owned_at(dict_slot(entries,mapped,present,i)),Just(Word(b,o))])->Eq[dictionary_offset(i),o]:
    match look(mapped and present(i//2)):
        case Inl(yes):
            same:Eq[owned_at(dict_slot(entries,mapped,present,i)),Just(Word(entries,dictionary_offset(i)))]=rewrite(yes,Refl())
            return cong(offset_of,trans(sym(same),e))
        case Inr(no):
            same:Eq[owned_at(dict_slot(entries,mapped,present,i)),Nothing[WordAddress]()]=rewrite(no,Refl())
            absent:Eq[Nothing[WordAddress](),Just(Word(b,o))]=trans(sym(same),e)
            return impossible(absent)


def dict_offsets_distinct(i:Nat,j:Nat,less:Eq[i<j,True],same:Eq[dictionary_offset(i),dictionary_offset(j)])->Empty:
    di=division(i,2,Refl())
    dj=division(j,2,Refl())
    mi=mod_less(i,2,Refl())
    mj=mod_less(j,2,Refl())
    match look(i%2==0),look(j%2==0):
        case Inl(even_i),Inl(even_j):
            a:Eq[dictionary_offset(i),(i//2)*24+16]=rewrite(even_i,Refl())
            b:Eq[dictionary_offset(j),(j//2)*24+16]=rewrite(even_j,Refl())
            return linear(di,dj,mi,mj,less,a,b,same,even_i,even_j)
        case Inr(odd_i),Inr(odd_j):
            a:Eq[dictionary_offset(i),(i//2)*24+8]=rewrite(odd_i,Refl())
            b:Eq[dictionary_offset(j),(j//2)*24+8]=rewrite(odd_j,Refl())
            return linear(di,dj,mi,mj,less,a,b,same,odd_i,odd_j)
        case Inl(even_i),Inr(odd_j):
            a:Eq[dictionary_offset(i),(i//2)*24+16]=rewrite(even_i,Refl())
            b:Eq[dictionary_offset(j),(j//2)*24+8]=rewrite(odd_j,Refl())
            match look(i//2<j//2):
                case Inl(low):return linear(a,b,same,low)
                case Inr(not_low):
                    match look(j//2<i//2):
                        case Inl(high):return linear(di,dj,mi,mj,less,high)
                        case Inr(not_high):return linear(a,b,same,not_low,not_high)
        case Inr(odd_i),Inl(even_j):
            a:Eq[dictionary_offset(i),(i//2)*24+8]=rewrite(odd_i,Refl())
            b:Eq[dictionary_offset(j),(j//2)*24+16]=rewrite(even_j,Refl())
            match look(i//2<=j//2):
                case Inr(no):return linear(di,dj,mi,mj,less,no)
                case Inl(yes):return linear(a,b,same,yes)


def dictionary_injective(entries:Nat,mapped:Bool,present:Fn[Nat,Bool],n:Nat)->NoAlias(lambda i:dict_slot(entries,mapped,present,i),n):
    return lambda i:lambda j:lambda b:lambda o:lambda less:lambda bound:lambda a:lambda c:dict_offsets_distinct(i,j,less,trans(offset_dict(entries,mapped,present,i,b,o,a),sym(offset_dict(entries,mapped,present,j,b,o,c))))


def list_addresses_unique(items:Nat,mapped:Bool,n:Nat)->AddressesOnce(owned_addresses(trace(lambda i:list_slot(items,mapped,i),0,n))):
    return distinct_actual_trace(lambda i:list_slot(items,mapped,i),n,0,n,linear(),list_injective(items,mapped,n))


def tuple_addresses_unique(owner:Nat,n:Nat)->AddressesOnce(owned_addresses(trace(lambda i:tuple_slot(owner,i),0,n))):
    return distinct_actual_trace(lambda i:tuple_slot(owner,i),n,0,n,linear(),tuple_injective(owner,n))


def set_addresses_unique(entries:Nat,mapped:Bool,present:Fn[Nat,Bool],n:Nat)->AddressesOnce(
        owned_addresses(trace(lambda i:set_slot(entries,mapped,present,i),0,n))):
    return distinct_actual_trace(lambda i:set_slot(entries,mapped,present,i),n,0,n,linear(),set_injective(entries,mapped,present,n))


def dictionary_addresses_unique(entries:Nat,mapped:Bool,present:Fn[Nat,Bool],n:Nat)->AddressesOnce(
        owned_addresses(trace(lambda i:dict_slot(entries,mapped,present,i),0,n))):
    return distinct_actual_trace(lambda i:dict_slot(entries,mapped,present,i),n,0,n,linear(),dictionary_injective(entries,mapped,present,n))
