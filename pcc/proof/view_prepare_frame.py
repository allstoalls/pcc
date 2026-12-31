"""Physical memory frame of the scalar prepare suffix before weak clear.

The row witnesses are the actual selected views, with resolved storage
and current positive count in the same stopped memory. The source
guards prohibit active C exports and require the stopped world. The
resolved storage of a subclass must be its actual held native payload.
No node word, object count header or view base field is modified here.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Data,Nat,Int,Fn,Pi,linear,nonneg,rewrite
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Tt,Unit,cong,trans
from pcc.proof.memory import Memory,Out,Done,Fault,At,Ptr,Link,Null,Count,put,store,load_i64,is_null,Cell,bind
from pcc.proof.collector_refinement import Layout,Indexed,step,branch,reads_count,stores_count,stored,poked_other,and_left_false
from pcc.proof.collector_free import put_other
from pcc.proof.collector_ground import node_is_node
from pcc.proof.late_weakref import node_apart
from pcc.proof.view_prepare_frame_source import PrepRow,NoBase,PlainView,StorageView,prepare_one,prepare_rows

class PreparedRow[k:Layout,m:Memory,row:PrepRow,after:Memory](Data):pass

@dataclass(frozen=True)
class EmptyBase[k:Layout,m:Memory,view:Nat](PreparedRow[k,m,NoBase(view),m]):
    base:Eq[m.heap(view)(16),Link(Null())]
    no_exports:Eq[m.heap(view)(72),Count(nonneg(0))]

@dataclass(frozen=True)
class PlainPrepared[k:Layout,m:Memory,view:Nat](PreparedRow[k,m,PlainView(view),put(m,At(view,0),32,Link(Null()))]):
    base:Ptr
    old_start:Ptr
    base_word:Eq[m.heap(view)(16),Link(base)]
    nonnull:Eq[is_null(base),False]
    start_word:Eq[m.heap(view)(32),Link(old_start)]
    no_exports:Eq[m.heap(view)(72),Count(nonneg(0))]
    outside:Eq[k.is_node(view),False]

@dataclass(frozen=True)
class StoragePrepared[k:Layout,m:Memory,view:Nat,storage:Nat,prior:Nat](
    PreparedRow[k,m,StorageView(view,storage,prior),
        put(put(m,At(storage,0),40,Count(nonneg(prior))),At(view,0),32,Link(Null()))]):
    base:Ptr
    old_start:Ptr
    base_word:Eq[m.heap(view)(16),Link(base)]
    nonnull:Eq[is_null(base),False]
    start_word:Eq[m.heap(view)(32),Link(old_start)]
    no_exports:Eq[m.heap(view)(72),Count(nonneg(0))]
    export_word:Eq[m.heap(storage)(40),Count(nonneg(prior+1))]
    view_outside:Eq[k.is_node(view),False]
    storage_outside:Eq[k.is_node(storage),False]
    apart:Eq[view==storage,False]

def store_start(m:Memory,view:Nat,old:Ptr,word:Eq[m.heap(view)(32),Link(old)])->Eq[
        store(m,At(view,0),32,Link(Null())),Done(put(m,At(view,0),32,Link(Null())),Tt())]:
    return cong(lambda c:stored(m,At(view,0),32,Link(Null()),c),word)

def row_executes(k:Layout,m:Memory,row:PrepRow,after:Memory,witness:PreparedRow[k,m,row,after])->Eq[
        prepare_one(m,row),Done(after,Tt())]:
    match row,witness:
        case NoBase(view),EmptyBase(_, _):return Refl()
        case PlainView(view),PlainPrepared(base,old_start,base_word,nonnull,start_word,no_exports,outside):
            return store_start(m,view,old_start,start_word)
        case StorageView(view,storage,prior),StoragePrepared(base,old_start,base_word,nonnull,start_word,no_exports,export_word,view_outside,storage_outside,apart):
            after_export=put(m,At(storage,0),40,Count(nonneg(prior)))
            start_after=trans(poked_other(m,storage,40,Count(nonneg(prior)),view,32,apart),start_word)
            count_after:Eq[nonneg(prior+1)-nonneg(1),nonneg(prior)]=linear()
            positive:Eq[nonneg(0)<nonneg(prior+1),True]=linear()
            suffix:Eq[bind(store(m,At(storage,0),40,Count(nonneg(prior))),lambda next:lambda _:store(next,At(view,0),32,Link(Null()))),
                Done(after,Tt())]=step(stores_count(m,At(storage,0),40,nonneg(prior+1),nonneg(prior),export_word),
                    store_start(after_export,view,old_start,start_after))
            computed:Eq[bind(store(m,At(storage,0),40,Count(nonneg(prior+1)-nonneg(1))),lambda next:lambda _:store(next,At(view,0),32,Link(Null()))),
                Done(after,Tt())]=rewrite(count_after,suffix)
            guarded:Eq[bind(store(m,At(storage,0),40,Count(nonneg(prior+1)-nonneg(1))),lambda next:lambda _:store(next,At(view,0),32,Link(Null()))) if nonneg(0)<nonneg(prior+1) else Fault(),
                Done(after,Tt())]=computed
            return step(reads_count(m,At(storage,0),40,nonneg(prior+1),export_word),guarded)

def row_node_frame(k:Layout,m:Memory,row:PrepRow,after:Memory,witness:PreparedRow[k,m,row,after],
        b:Nat,o:Nat,node:Eq[k.is_node(b),True])->Eq[after.heap(b)(o),m.heap(b)(o)]:
    match row,witness:
        case NoBase(view),EmptyBase(_,_):return Refl()
        case PlainView(view),PlainPrepared(_,_,_,_,_,_,outside):
            return poked_other(m,view,32,Link(Null()),b,o,node_apart(k,b,view,node,outside))
        case StorageView(view,storage,prior),StoragePrepared(_,_,_,_,_,_,_,vo,so,_):
            return trans(poked_other(put(m,At(storage,0),40,Count(nonneg(prior))),view,32,Link(Null()),b,o,
                         node_apart(k,b,view,node,vo)),
                         poked_other(m,storage,40,Count(nonneg(prior)),b,o,node_apart(k,b,storage,node,so)))

def row_preserves_protected_word(k:Layout,m:Memory,row:PrepRow,after:Memory,witness:PreparedRow[k,m,row,after],
        b:Nat,o:Nat,not_start:Eq[o==32,False],not_exports:Eq[o==40,False])->Eq[after.heap(b)(o),m.heap(b)(o)]:
    match row,witness:
        case NoBase(view),EmptyBase(_,_):return Refl()
        case PlainView(view),PlainPrepared(_,_,_,_,_,_,_):
            return put_other(m,view,32,Link(Null()),b,o,and_left_false(o==32,b==view,not_start))
        case StorageView(view,storage,prior),StoragePrepared(_,_,_,_,_,_,_,_,_,_):
            return trans(put_other(put(m,At(storage,0),40,Count(nonneg(prior))),view,32,Link(Null()),b,o,
                         and_left_false(o==32,b==view,not_start)),
                         put_other(m,storage,40,Count(nonneg(prior)),b,o,and_left_false(o==40,b==storage,not_exports)))

class PreparedRows[k:Layout,m:Memory,rows:List[PrepRow],after:Memory](Data):pass

@dataclass(frozen=True)
class NoPreparedRows[k:Layout,m:Memory](PreparedRows[k,m,Nil(),m]):pass

@dataclass(frozen=True)
class NextPreparedRow[k:Layout,m:Memory,row:PrepRow,rest:List[PrepRow],after:Memory](
    PreparedRows[k,m,Cons(row,rest),after]):
    middle:Memory
    one:PreparedRow[k,m,row,middle]
    tail:PreparedRows[k,middle,rest,after]

def rows_execute(k:Layout,m:Memory,rows:List[PrepRow],after:Memory,
        witness:PreparedRows[k,m,rows,after])->Eq[prepare_rows(m,rows),Done(after,Tt())]:
    match rows,witness:
        case Nil(),NoPreparedRows():return Refl()
        case Cons(row,rest),NextPreparedRow(middle,one,tail):
            return trans(cong(lambda out:bind(out,lambda next:lambda _:prepare_rows(next,rest)),
                row_executes(k,m,row,middle,one)),rows_execute(k,middle,rest,after,tail))

def rows_node_frame(k:Layout,m:Memory,rows:List[PrepRow],after:Memory,witness:PreparedRows[k,m,rows,after],
        b:Nat,o:Nat,node:Eq[k.is_node(b),True])->Eq[after.heap(b)(o),m.heap(b)(o)]:
    match rows,witness:
        case Nil(),NoPreparedRows():return Refl()
        case Cons(row,rest),NextPreparedRow(middle,one,tail):
            return trans(rows_node_frame(k,middle,rest,after,tail,b,o,node),row_node_frame(k,m,row,middle,one,b,o,node))

def rows_protected_frame(k:Layout,m:Memory,rows:List[PrepRow],after:Memory,witness:PreparedRows[k,m,rows,after],
        b:Nat,o:Nat,not_start:Eq[o==32,False],not_exports:Eq[o==40,False])->Eq[after.heap(b)(o),m.heap(b)(o)]:
    match rows,witness:
        case Nil(),NoPreparedRows():return Refl()
        case Cons(row,rest),NextPreparedRow(middle,one,tail):
            return trans(rows_protected_frame(k,middle,rest,after,tail,b,o,not_start,not_exports),
                row_preserves_protected_word(k,m,row,middle,one,b,o,not_start,not_exports))

def header_owner_count_frame(k:Layout,m:Memory,rows:List[PrepRow],after:Memory,
        witness:PreparedRows[k,m,rows,after],b:Nat)->Eq[after.heap(b)(0),m.heap(b)(0)]:
    return rows_protected_frame(k,m,rows,after,witness,b,0,Refl(),Refl())

def view_base_owner_frame(k:Layout,m:Memory,rows:List[PrepRow],after:Memory,
        witness:PreparedRows[k,m,rows,after],b:Nat)->Eq[after.heap(b)(16),m.heap(b)(16)]:
    return rows_protected_frame(k,m,rows,after,witness,b,16,Refl(),Refl())

# The exact premise needed by the actual roster→raw-rearm→late→disposal
# bridge: every tracked node's flag word survives the scalar preparation.
from pcc.proof.memory import World

def prepare_nodes(w:World,k:Layout,index:Indexed[w,k],m:Memory,rows:List[PrepRow],after:Memory,
        witness:PreparedRows[k,m,rows,after])->Pi[Nat,lambda v:Fn[
        Eq[k.tracked(v),True],Eq[after.heap(k.node(v))(16),m.heap(k.node(v))(16)]]]:
    return lambda v:lambda tracked:rows_node_frame(k,m,rows,after,witness,k.node(v),16,node_is_node(index,v,tracked))
