"""Align the actual flag/hold result with the materialized candidate batch."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Fn,Pi,Bool,nonneg,suc
from pcc.proof.prelude import Eq,List,Refl,subst,sym
from pcc.proof.memory import World,Memory,Flags,Count,State,At,Link
from pcc.proof.collection import Member
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_ground import Parted
from pcc.proof.collector_hold import Answered,armed,held,over,raised,asked
from pcc.proof.collector_batch import length
from pcc.proof.collector_select import Row
from pcc.proof.collector_selection_hold import flag_hold_source
from pcc.proof.collector_whole_hold import row_ground
from pcc.proof.collector_quiet_disposal import quiet_items
from pcc.proof.materialized_census import as_batch
from pcc.proof.gc_materialized_batch_once import quiet_batch_eq
from pcc.proof.gc_quiet_actual_hold_entry import quiet_hold_entry


def actual_as_batch_hold(w:World,k:Layout,thing:Fn[Nat,Bool],m:Memory,array:Nat,start:Nat,us:List[Nat],spare:Nat,
        g:Fn[Nat,Flags],old:Fn[Nat,Nat],row:Row[k,m,array,start,0,us],
        apart:Parted[row_ground(w,k,thing,m)],desk_node:Eq[k.is_node(array),False],desk_thing:Eq[thing(array),False],
        states:Pi[Nat,lambda v:Fn[Eq[k.tracked(v),True],Eq[m.heap(k.node(v))(16),State(g(v))]]],
        counts:Pi[Nat,lambda v:Fn[Eq[thing(v),True],Eq[m.heap(v)(0),Count(nonneg(old(v)))]]],
        tracked:Pi[Nat,lambda u:Fn[Member[u,us],Eq[k.tracked(u),True]]],
        owners:Pi[Nat,lambda u:Fn[Member[u,us],Eq[m.heap(k.node(u))(0),Link(At(u,0))]]],
        quiet:Eq[asked(w,nonneg(0),quiet_items(us)),nonneg(0)])->Answered[
        row_ground(w,k,thing,m),over(lambda f:held(f),over(lambda f:armed(f),g,as_batch(us)),as_batch(us)),
        raised(old,as_batch(us)),nonneg(0),
        flag_hold_source(row_ground(w,k,thing,m),m,array,start,length(as_batch(us)),spare+suc(length(as_batch(us))))]:
    s=row_ground(w,k,thing,m)
    result=quiet_hold_entry(w,k,thing,m,array,start,us,spare,g,old,row,apart,desk_node,desk_thing,states,counts,tracked,owners,quiet)
    return subst(lambda batch:Answered[s,over(lambda f:held(f),over(lambda f:armed(f),g,batch),batch),
        raised(old,batch),nonneg(0),flag_hold_source(s,m,array,start,length(batch),spare+suc(length(batch)))],
        sym(quiet_batch_eq(us)),result)
