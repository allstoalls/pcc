"""Construct the no-finalizer flag/hold result from the actual selected row.

The mark has finished and selection has written the candidate pointer
array. The phase base is its own actual memory, with no cleared-slot
precondition. Current node identities and header words are observations.
The source's asked result must be zero for this quiet cut.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Int,nonneg,suc
from pcc.proof.prelude import Eq,Refl,List,subst
from pcc.proof.memory import World,Memory,Flags,Count,State,Link,At
from pcc.proof.collection import Member
from pcc.proof.collector_refinement import Layout
from pcc.proof.collector_ground import Parted
from pcc.proof.collector_select import Row
from pcc.proof.collector_hold import Answered,armed,held,over,raised,asked
from pcc.proof.collector_batch import length
from pcc.proof.collector_quiet_disposal import quiet_items
from pcc.proof.collector_whole_hold import row_ground
from pcc.proof.collector_selection_hold import selection_held,flag_hold_source
from pcc.proof.gc_disposal_initial_memory import initial_kept,fresh_raw_untouched


def quiet_hold_entry(w:World,k:Layout,thing:Fn[Nat,Bool],m:Memory,array:Nat,start:Nat,us:List[Nat],spare:Nat,
        g:Fn[Nat,Flags],old:Fn[Nat,Nat],
        row:Row[k,m,array,start,0,us],
        apart:Parted[row_ground(w,k,thing,m)],desk_node:Eq[k.is_node(array),False],desk_thing:Eq[thing(array),False],
        states:Pi[Nat,lambda v:Fn[Eq[k.tracked(v),True],Eq[m.heap(k.node(v))(16),State(g(v))]]],
        counts:Pi[Nat,lambda v:Fn[Eq[thing(v),True],Eq[m.heap(v)(0),Count(nonneg(old(v)))]]],
        tracked:Pi[Nat,lambda u:Fn[Member[u,us],Eq[k.tracked(u),True]]],
        owners:Pi[Nat,lambda u:Fn[Member[u,us],Eq[m.heap(k.node(u))(0),Link(At(u,0))]]],
        quiet:Eq[asked(w,nonneg(0),quiet_items(us)),nonneg(0)])->Answered[
        row_ground(w,k,thing,m),over(lambda f:held(f),over(lambda f:armed(f),g,quiet_items(us)),quiet_items(us)),
        raised(old,quiet_items(us)),nonneg(0),
        flag_hold_source(row_ground(w,k,thing,m),m,array,start,length(quiet_items(us)),spare+suc(length(quiet_items(us))))]:
    s=row_ground(w,k,thing,m)
    result=selection_held(s,g,old,array,start,us,spare,row,tracked,owners,apart,
        lambda o:fresh_raw_untouched(s,array,desk_node,desk_thing,lambda _:Refl(),o),
        initial_kept(s,g,old,states,counts))
    return subst(lambda code:Answered[s,over(lambda f:held(f),over(lambda f:armed(f),g,quiet_items(us)),quiet_items(us)),
        raised(old,quiet_items(us)),code,flag_hold_source(s,m,array,start,length(quiet_items(us)),spare+suc(length(quiet_items(us))))],quiet,result)
