"""Pair association remains exact across arbitrary admitted backshift moves."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite,linear
from pcc.proof.prelude import Eq,Refl,Inl,Inr,Both,And,trans,sym,cong
from pcc.proof.loops import known
from pcc.proof.allocator_rehash_source import word
from pcc.proof.managed_pointer_remove_source import final_words
from pcc.proof.generic_weak_index_source import (
    direct_free,disabled_free,retained_entry,removed_value,counts_after_remove,
)

def paired_write(keys:Fn[Nat,Nat],values:Fn[Nat,Nat],lookup:Fn[Nat,Nat],
        associated:Pi[Nat,lambda q:Eq[values(q),lookup(keys(q))]],
        hole:Nat,k:Nat,v:Nat,value:Eq[v,lookup(k)],q:Nat)->Eq[
        word(values,hole,v,q),lookup(word(keys,hole,k,q))]:
    match known(q==hole):
        case Inl(yes): return rewrite(yes,value)
        case Inr(no): return rewrite(no,associated(q))

def final_association(keys:Fn[Nat,Nat],values:Fn[Nat,Nat],lookup:Fn[Nat,Nat],
        associated:Pi[Nat,lambda q:Eq[values(q),lookup(keys(q))]],
        zero:Eq[lookup(0),0],hole:Nat,moves:list[Nat],q:Nat)->Eq[
        final_words(values,hole,moves,q),lookup(final_words(keys,hole,moves,q))]:
    match moves:
        case []:
            return paired_write(keys,values,lookup,associated,hole,0,0,sym(zero),q)
        case [probe,*rest]:
            return final_association(lambda i:word(keys,hole,keys(probe),i),
                lambda i:word(values,hole,values(probe),i),lookup,
                lambda i:paired_write(keys,values,lookup,associated,hole,keys(probe),values(probe),associated(probe),i),
                zero,probe,rest,q)

def returned_association(keys:Fn[Nat,Nat],values:Fn[Nat,Nat],lookup:Fn[Nat,Nat],
        associated:Pi[Nat,lambda q:Eq[values(q),lookup(keys(q))]],origin:Nat)->Eq[
        removed_value(values,origin),lookup(keys(origin))]:
    return associated(origin)

def new_entry_ticket(alloc:Bool,reverse:Bool,target:Bool)->Eq[
        direct_free(alloc,reverse)+disabled_free(alloc,reverse,target)+retained_entry(alloc,reverse,target),
        1 if alloc else 0]:
    match alloc,reverse,target:
        case True,True,True: return Refl()
        case True,True,False: return Refl()
        case True,False,True: return Refl()
        case True,False,False: return Refl()
        case False,True,True: return Refl()
        case False,True,False: return Refl()
        case False,False,True: return Refl()
        case False,False,False: return Refl()

def target_failure_returns_reverse_owner()->And[
        Eq[direct_free(True,True),0],Eq[disabled_free(True,True,False),1]]:
    return Both(Refl(),Refl())

from pcc.proof.generic_weak_index_source import companion_rehash
from pcc.proof.managed_pointer_rehash_source import managed_words

def companion_fold_association(rows:list[Nat],keys:Fn[Nat,Nat],values:Fn[Nat,Nat],destination:Fn[Nat,Nat],
        out_keys:Fn[Nat,Nat],out_values:Fn[Nat,Nat],lookup:Fn[Nat,Nat],
        old:Pi[Nat,lambda q:Eq[values(q),lookup(keys(q))]],
        partial:Pi[Nat,lambda q:Eq[out_values(q),lookup(out_keys(q))]],q:Nat)->Eq[
        companion_rehash(rows,keys,values,destination,out_values,q),
        lookup(managed_words(rows,keys,destination,out_keys,q))]:
    match rows:
        case []: return partial(q)
        case [i,*rest]:
            match known(keys(i)==0):
                case Inl(skip):
                    return rewrite(skip,companion_fold_association(rest,keys,values,destination,out_keys,out_values,lookup,old,partial,q))
                case Inr(copy):
                    return rewrite(copy,companion_fold_association(rest,keys,values,destination,
                        lambda j:word(out_keys,destination(i),keys(i),j),
                        lambda j:word(out_values,destination(i),values(i),j),lookup,old,
                        lambda j:paired_write(out_keys,out_values,lookup,partial,destination(i),keys(i),values(i),old(i),j),q))

from pcc.proof.generic_weak_index_source import head_needs_insert,head_update
from pcc.proof.allocator_hash_probe_source import Hit,Probe
from pcc.proof.allocator_rehash import word_here,word_other

def existing_head_replacement(probe:Probe,values:Fn[Nat,Nat],slot:Nat,entry:Nat,
        present:Eq[probe,Hit(slot)])->And[
        Eq[head_needs_insert(probe),False],
        Eq[head_update(probe,values,entry,slot),entry]]:
    return rewrite(present,Both(Refl(),word_here(values,slot,entry)))

def existing_head_preserves_other(probe:Probe,values:Fn[Nat,Nat],slot:Nat,entry:Nat,q:Nat,
        present:Eq[probe,Hit(slot)],apart:Eq[q==slot,False])->Eq[
        head_update(probe,values,entry,q),values(q)]:
    return rewrite(present,word_other(values,slot,entry,q,apart))

def fresh_pair_at_vacancy(keys:Fn[Nat,Nat],values:Fn[Nat,Nat],lookup:Fn[Nat,Nat],
        associated:Pi[Nat,lambda q:Eq[values(q),lookup(keys(q))]],
        slot:Nat,k:Nat,v:Nat,value:Eq[v,lookup(k)])->And[
        Eq[word(keys,slot,k,slot),k],
        Eq[word(values,slot,v,slot),v]]:
    return Both(word_here(keys,slot,k),word_here(values,slot,v))

def fresh_pair_association(keys:Fn[Nat,Nat],values:Fn[Nat,Nat],lookup:Fn[Nat,Nat],
        associated:Pi[Nat,lambda q:Eq[values(q),lookup(keys(q))]],
        slot:Nat,k:Nat,v:Nat,value:Eq[v,lookup(k)],q:Nat)->Eq[
        word(values,slot,v,q),lookup(word(keys,slot,k,q))]:
    return paired_write(keys,values,lookup,associated,slot,k,v,value,q)

def count_and_used_debit(count:Nat,used:Nat,same:Eq[count,used])->Eq[
        counts_after_remove(count),counts_after_remove(used)]:
    return cong(counts_after_remove,same)
