"""Stable published-table/source-record consistency for provenance reads.

The key-only seen probes and locked exact lookup use the same finite
probe sequence in a stable snapshot. A missing publication means only
unknown; the authoritative table/node fallback is not declared empty.
The physical key/node correspondence and publication identity are
explicit premises, not a header dereference of an unknown address.
"""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,Int,Fn,Pi,nonneg,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,trans,sym,cong,Inl,Inr
from pcc.proof.memory import Memory,Ptr,Null,World,Done,is_null
from pcc.proof.collector_refinement import look
from pcc.proof.allocator_hash_probe_source import Probe,Hit,Vacancy,Exhausted
from pcc.proof.allocator_bind_probe_result import found
from pcc.proof.managed_pointer_rehash_source import managed_probe
from pcc.proof.managed_pointer_publication_source import Snapshot as Published,Pair,Missing,seen,positive_probe
from pcc.proof.managed_pointer_publication import positive_probe_agrees
from pcc.proof.managed_provenance_source import Provenance,pcc_gc_pointer_is_managed
from pcc.proof.managed_provenance import bit,invalid,exact,stable_exact

def nonzero(n:Int)->Bool:
    return not(n==nonneg(0))

def bit_nonzero(b:Bool)->Eq[not(bit(b)==nonneg(0)),b]:
    match b:
        case True:return Refl()
        case False:return Refl()

def seen_contains(pub:Published,rows:list[Nat],read:Fn[Nat,Nat],key:Nat,
        hit:Eq[seen(pub,rows,read,key,True),True])->Eq[found(managed_probe(rows,read,key)),True]:
    match pub:
        case Missing():return impossible(hit)
        case Pair(_,_):return trans(sym(positive_probe_agrees(managed_probe(rows,read,key))),hit)

def node_at_probe(p:Probe,nodes:Fn[Nat,Ptr])->Ptr:
    match p:
        case Hit(i):return nodes(i)
        case Vacancy(_):return Null()
        case Exhausted():return Null()

def published_node(pub:Published,rows:list[Nat],read:Fn[Nat,Nat],key:Nat,nodes:Fn[Nat,Ptr],fallback:Ptr)->Ptr:
    match pub:
        case Missing():return fallback
        case Pair(_,_):return node_at_probe(managed_probe(rows,read,key),nodes)

def result_has_node(p:Probe,nodes:Fn[Nat,Ptr],
        filled:Pi[Nat,lambda i:Fn[Eq[p,Hit(i)],Eq[not is_null(nodes(i)),True]]],
        hit:Eq[positive_probe(p),True])->Eq[not is_null(node_at_probe(p,nodes)),True]:
    match p:
        case Hit(i):return filled(i)(Refl())
        case Vacancy(_):return impossible(hit)
        case Exhausted():return impossible(hit)

def seen_published_node(pub:Published,rows:list[Nat],read:Fn[Nat,Nat],key:Nat,nodes:Fn[Nat,Ptr],fallback:Ptr,
        filled:Pi[Nat,lambda i:Fn[Eq[managed_probe(rows,read,key),Hit(i)],Eq[not is_null(nodes(i)),True]]],
        hit:Eq[seen(pub,rows,read,key,True),True])->Eq[not is_null(published_node(pub,rows,read,key,nodes,fallback)),True]:
    match pub:
        case Missing():return impossible(hit)
        case Pair(_,_):return result_has_node(managed_probe(rows,read,key),nodes,filled,hit)

def record_result(record:Ptr,same_key:Bool)->Ptr:
    return record if same_key else Null()

def object_seen(record:Ptr,same_key:Bool,pub:Published,rows:list[Nat],read:Fn[Nat,Nat],key:Nat)->Bool:
    return seen(pub,rows,read,key,True) if is_null(record) else not is_null(record_result(record,same_key))

def object_value(record:Ptr,same_key:Bool,pub:Published,rows:list[Nat],read:Fn[Nat,Nat],key:Nat,
        nodes:Fn[Nat,Ptr],fallback:Ptr)->Ptr:
    return published_node(pub,rows,read,key,nodes,fallback) if is_null(record) else record_result(record,same_key)

def seen_object_value(record:Ptr,same_key:Bool,pub:Published,rows:list[Nat],read:Fn[Nat,Nat],key:Nat,
        nodes:Fn[Nat,Ptr],fallback:Ptr,
        filled:Pi[Nat,lambda i:Fn[Eq[managed_probe(rows,read,key),Hit(i)],Eq[not is_null(nodes(i)),True]]],
        hit:Eq[object_seen(record,same_key,pub,rows,read,key),True])->Eq[
        not is_null(object_value(record,same_key,pub,rows,read,key,nodes,fallback)),True]:
    match look(is_null(record)):
        case Inl(absent):
            return rewrite(absent,seen_published_node(pub,rows,read,key,nodes,fallback,filled,
                trans(sym(cong(lambda b:seen(pub,rows,read,key,True) if b else not is_null(record_result(record,same_key)),absent)),hit)))
        case Inr(present):
            return rewrite(present,trans(sym(cong(lambda b:seen(pub,rows,read,key,True) if b else not is_null(record_result(record,same_key)),present)),hit))

def managed_bit_consistent(s:Provenance,pub:Published,rows:list[Nat],read:Fn[Nat,Nat],key:Nat,
        seen_word:Eq[s.managed_seen,bit(seen(pub,rows,read,key,True))],
        exact_word:Eq[s.managed_contains,bit(found(managed_probe(rows,read,key)))],
        hit:Eq[not(s.managed_seen==nonneg(0)),True])->Eq[not(s.managed_contains==nonneg(0)),True]:
    observed=trans(sym(bit_nonzero(seen(pub,rows,read,key,True))),
        trans(sym(cong(nonzero,seen_word)),hit))
    return trans(cong(nonzero,exact_word),
        trans(bit_nonzero(found(managed_probe(rows,read,key))),seen_contains(pub,rows,read,key,observed)))

def object_bit_consistent(s:Provenance,record:Ptr,same_key:Bool,pub:Published,rows:list[Nat],read:Fn[Nat,Nat],key:Nat,
        nodes:Fn[Nat,Ptr],fallback:Ptr,
        seen_word:Eq[s.object_seen,bit(object_seen(record,same_key,pub,rows,read,key))],
        exact_word:Eq[s.object_found,object_value(record,same_key,pub,rows,read,key,nodes,fallback)],
        filled:Pi[Nat,lambda i:Fn[Eq[managed_probe(rows,read,key),Hit(i)],Eq[not is_null(nodes(i)),True]]],
        hit:Eq[not(s.object_seen==nonneg(0)),True])->Eq[not is_null(s.object_found),True]:
    observed=trans(sym(bit_nonzero(object_seen(record,same_key,pub,rows,read,key))),
        trans(sym(cong(nonzero,seen_word)),hit))
    return trans(cong(lambda p:not is_null(p),exact_word),seen_object_value(record,same_key,pub,rows,read,key,nodes,fallback,filled,observed))

def actual_stable_indexes(w:World,m:Memory,o:Ptr,s:Provenance,valid:Eq[invalid(o),False],
        m_pub:Published,m_rows:list[Nat],m_read:Fn[Nat,Nat],key:Nat,
        m_seen:Eq[s.managed_seen,bit(seen(m_pub,m_rows,m_read,key,True))],
        m_exact:Eq[s.managed_contains,bit(found(managed_probe(m_rows,m_read,key)))],
        record:Ptr,same_key:Bool,o_pub:Published,o_rows:list[Nat],o_read:Fn[Nat,Nat],nodes:Fn[Nat,Ptr],fallback:Ptr,
        o_seen:Eq[s.object_seen,bit(object_seen(record,same_key,o_pub,o_rows,o_read,key))],
        o_exact:Eq[s.object_found,object_value(record,same_key,o_pub,o_rows,o_read,key,nodes,fallback)],
        filled:Pi[Nat,lambda i:Fn[Eq[managed_probe(o_rows,o_read,key),Hit(i)],Eq[not is_null(nodes(i)),True]]])->Eq[
        pcc_gc_pointer_is_managed(w,m,o,s),Done(m,bit(exact(s,o)))]:
    return stable_exact(w,m,o,s,valid,
        lambda hit:object_bit_consistent(s,record,same_key,o_pub,o_rows,o_read,key,nodes,fallback,o_seen,o_exact,filled,hit),
        lambda hit:managed_bit_consistent(s,m_pub,m_rows,m_read,key,m_seen,m_exact,hit))

# Actual stable-index query equality can now instantiate the source
# managed-read premise of a native class/payload lookup.
from pcc.proof.managed_provenance import exact_flags,flag_at,any_from_slot,LiveSources,exact_hit_live,bit_positive,transfer_any

def exact_read_registered(w:World,m:Memory,o:Ptr,s:Provenance,
        run:Eq[pcc_gc_pointer_is_managed(w,m,o,s),Done(m,bit(exact(s,o)))],
        i:Nat,hit:Eq[flag_at(exact_flags(s,o),i),True])->Eq[pcc_gc_pointer_is_managed(w,m,o,s),Done(m,nonneg(1))]:
    return trans(run,cong(lambda b:Done(m,bit(b)),any_from_slot(exact_flags(s,o),i,hit)))

def exact_read_live(w:World,m:Memory,o:Ptr,s:Provenance,
        run:Eq[pcc_gc_pointer_is_managed(w,m,o,s),Done(m,bit(exact(s,o)))],
        live:Bool,reads:LiveSources[s,o,live],positive:Eq[pcc_gc_pointer_is_managed(w,m,o,s),Done(m,nonneg(1))])->Eq[live,True]:
    return transfer_any(exact_flags(s,o),live,lambda i:lambda hit:exact_hit_live(s,o,live,reads,i,hit),
        bit_positive(m,exact(s,o),trans(sym(run),positive)))
