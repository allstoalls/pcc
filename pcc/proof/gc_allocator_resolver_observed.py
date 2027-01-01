"""Connect stable descriptor reads, radix selection and GC's primary query.

The general create=0 projection consumes the actual descriptor kind,
base, stride, count, prefix and acquire side word. The stable cache
coverage theorem identifies the same radix descriptor. Machine addresses
and logical block offsets must still have an admitted mapping; this is
not a proof of every descriptor lifetime, concurrent publication, or
raw-address incarnation.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,linear,rewrite
from pcc.proof.prelude import Eq,Refl,Just,Maybe,Nothing,monus,trans,sym,cong,And,Both
from pcc.proof.memory import Memory,World,Ptr,At,Null,Link
from pcc.proof.allocator_radix_cache_source import probe
from pcc.proof.allocator_radix_walk_source import actual_walk
from pcc.proof.allocator_radix_cache import admitted_probe
from pcc.proof.allocator_radix_cache_source import cache_hit
from pcc.proof.allocator_side_cell_source import admitted_cell
from pcc.proof.allocator_side_cell import admitted_exact
from pcc.proof.gc_callback_revalidation_physical_lookup import Lookup,side_read
from pcc.proof.gc_primary_resolved_lookup import Resolved,bind_resolver


from pcc.proof.gc_allocator_resolver_observed_source import from_descriptor,general_lookup


def mapped_exact(read:Fn[Nat,Fn[Nat,Nat]],span:Nat,address:Nat,block:Nat,start:Nat,k:Nat,
        live:Eq[span==0,False],kind:Eq[read(span)(0)==1,True],base:Eq[read(span)(16)==0,False],
        aligned:Eq[read(span)(16)%4096==0,True],lower:Eq[address<read(span)(16),False],
        positive:Eq[0<read(span)(8),True],prefix:Eq[read(span)(120)==48 or read(span)(120)==32,True],
        inside:Eq[address-read(span)(16)<65536,True],room:Eq[k<read(span)(24),True],
        exact:Eq[address-read(span)(16),read(span)(120)+k*read(span)(8)],
        mapped:Eq[read(span)(40)==0,False])->Eq[from_descriptor(read,span,address,block,start),At(block,start+k*8)]:
    selected=admitted_exact(read(span)(8),read(span)(24),read(span)(120),address-read(span)(16),k,positive,prefix,inside,room,exact)
    return rewrite(live,rewrite(kind,rewrite(base,rewrite(aligned,rewrite(lower,rewrite(selected,rewrite(mapped,Refl())))))))


def absent_descriptor(read:Fn[Nat,Fn[Nat,Nat]],address:Nat,block:Nat,start:Nat)->Eq[from_descriptor(read,0,address,block,start),Null()]:
    return Refl()


def cold_exact(read:Fn[Nat,Fn[Nat,Nat]],span:Nat,address:Nat,block:Nat,start:Nat,k:Nat,
        live:Eq[span==0,False],kind:Eq[read(span)(0)==1,True],base:Eq[read(span)(16)==0,False],
        aligned:Eq[read(span)(16)%4096==0,True],lower:Eq[address<read(span)(16),False],
        positive:Eq[0<read(span)(8),True],prefix:Eq[read(span)(120)==48 or read(span)(120)==32,True],
        inside:Eq[address-read(span)(16)<65536,True],room:Eq[k<read(span)(24),True],
        exact:Eq[address-read(span)(16),read(span)(120)+k*read(span)(8)],
        cold:Eq[read(span)(40)==0,True])->Eq[from_descriptor(read,span,address,block,start),Null()]:
    selected=admitted_exact(read(span)(8),read(span)(24),read(span)(120),address-read(span)(16),k,positive,prefix,inside,room,exact)
    return rewrite(live,rewrite(kind,rewrite(base,rewrite(aligned,rewrite(lower,rewrite(selected,rewrite(cold,Refl())))))))


def selected_descriptor(read:Fn[Nat,Fn[Nat,Nat]],root:Nat,cached:Nat,address:Nat,span:Nat,block:Nat,start:Nat,
        nonnull:Eq[address==0,False],low:Eq[address//4096==0,False],high:Eq[281474976710656<=address//4096,False],
        cache:Fn[Eq[cache_hit(read,cached,address//4096)==0,False],
                 Eq[actual_walk(read,root,address//4096),cache_hit(read,cached,address//4096)]],
        walk:Eq[actual_walk(read,root,address//4096),span])->Eq[general_lookup(read,root,cached,address,block,start),
            from_descriptor(read,span,address,block,start)]:
    chosen=trans(admitted_probe(read,root,cached,address//4096,low,high,cache),walk)
    return rewrite(nonnull,cong(lambda s:from_descriptor(read,s,address,block,start),chosen))


def lookup_from_descriptor(w:World,m:Memory,obj:Nat,read:Fn[Nat,Fn[Nat,Nat]],root:Nat,cached:Nat,address:Nat,
        span:Nat,block:Nat,start:Nat,k:Nat,slots:Ptr,cap:Ptr,bits:Nat,home:Nat,node:Ptr,
        selected:Eq[general_lookup(read,root,cached,address,block,start),from_descriptor(read,span,address,block,start)],
        resolved:Eq[from_descriptor(read,span,address,block,start),At(block,start+k*8)],
        word:Eq[m.heap(block)(start+k*8),Link(node)],same:Eq[node,w.node_of(At(obj,0))])->Resolved[
            w,m,obj,general_lookup(read,root,cached,address,block,start)]:
    actual=side_read(w,m,obj,block,start+k*8,slots,cap,bits,home,node,word,same)
    return bind_resolver(w,m,obj,general_lookup(read,root,cached,address,block,start),actual,sym(trans(selected,resolved)))


def mapped_lookup_word(w:World,m:Memory,obj:Nat,read:Fn[Nat,Fn[Nat,Nat]],root:Nat,cached:Nat,address:Nat,
        span:Nat,block:Nat,start:Nat,k:Nat,slots:Ptr,cap:Ptr,bits:Nat,home:Nat,node:Ptr,
        machine:Fn[Ptr,Nat],object_address:Eq[machine(At(obj,0)),address],
        mapped_word:Eq[machine(At(block,start+k*8)),read(span)(40)+k*8],
        selected:Eq[general_lookup(read,root,cached,address,block,start),from_descriptor(read,span,address,block,start)],
        resolved:Eq[from_descriptor(read,span,address,block,start),At(block,start+k*8)],
        word:Eq[m.heap(block)(start+k*8),Link(node)],same:Eq[node,w.node_of(At(obj,0))])->And[
            Resolved[w,m,obj,general_lookup(read,root,cached,machine(At(obj,0)),block,start)],
            Eq[machine(general_lookup(read,root,cached,machine(At(obj,0)),block,start)),read(span)(40)+k*8]]:
    exact=lookup_from_descriptor(w,m,obj,read,root,cached,address,span,block,start,k,slots,cap,bits,home,node,selected,resolved,word,same)
    return rewrite(object_address,Both(exact,trans(cong(machine,trans(selected,resolved)),mapped_word)))
