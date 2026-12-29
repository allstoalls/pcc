"""The actual selected array becomes the actual flag/hold loop input.

The selection theorem's Row supplies every array word. Live node identity
and owner words come from the held stopped-world snapshot, not guessed
from an array pointer. The resulting source execution publishes the flags
and actual extra counts that the following collection phases consume.
"""
from __future__ import annotations

from pcc.proof.arithmetic import zero_add
from pcc.proof.collection import First, Later, Member
from pcc.proof.collector_batch import length
from pcc.proof.collector_disposal_source import collect_flag, collect_hold
from pcc.proof.collector_ground import Ground, Kept, Parted, touched
from pcc.proof.collector_hold import (
    Answered, Answers, Goes, Spread, SpreadEnd, SpreadObject, armed, asked, flags_batch,
    held, holds_batch, over, raised,
)
from pcc.proof.collector_quiet_disposal import quiet_items
from pcc.proof.collector_refinement import step
from pcc.proof.collector_select import Row, RowEnd, RowNode
from pcc.proof.memory import At, Done, Flags, Link, Memory, Out, bind
from pcc.proof.prelude import Cons, Eq, List, Nil, Refl, Tt, sym
from pcc.proof.runtime import Fn, Int, Nat, Pi, nonneg, suc


def spread_from_row(s: Ground,array: Nat,start: Nat,i: Nat,us: List[Nat],
        row: Row[s.k,s.base,array,start,i,us],
        tracked: Pi[Nat,lambda u:Fn[Member[u,us],Eq[s.k.tracked(u),True]]],
        owner: Pi[Nat,lambda u:Fn[Member[u,us],Eq[s.base.heap(s.k.node(u))(0),Link(At(u,0))]]]) -> Spread[
        s,array,start,i,quiet_items(us)]:
    match us,row:
        case Nil(),RowEnd():
            return SpreadEnd()
        case Cons(u,rest),RowNode(word,more):
            return SpreadObject(tracked(u)(First()),word,owner(u)(First()),
                spread_from_row(s,array,start,suc(i),rest,more,
                    lambda q:lambda member:tracked(q)(Later(member)),
                    lambda q:lambda member:owner(q)(Later(member))))


def flag_hold_source(s: Ground,m: Memory,array: Nat,start: Nat,n: Nat,fuel: Nat) -> Out[Int]:
    return bind(collect_flag(fuel,s.w,m,nonneg(n),At(array,start)),lambda next:lambda _:
        collect_hold(fuel,s.w,next,nonneg(n),At(array,start)))


def selection_held(s: Ground,g: Fn[Nat,Flags],counts: Fn[Nat,Nat],array: Nat,start: Nat,us: List[Nat],spare: Nat,
        row: Row[s.k,s.base,array,start,0,us],
        tracked: Pi[Nat,lambda u:Fn[Member[u,us],Eq[s.k.tracked(u),True]]],
        owner: Pi[Nat,lambda u:Fn[Member[u,us],Eq[s.base.heap(s.k.node(u))(0),Link(At(u,0))]]],
        apart: Parted[s],desk: Pi[Nat,lambda o:Eq[touched(s,array,o),False]],
        kept: Kept[s,g,counts,s.base]) -> Answered[
        s,over(lambda f:held(f),over(lambda f:armed(f),g,quiet_items(us)),quiet_items(us)),
        raised(counts,quiet_items(us)),asked(s.w,nonneg(0),quiet_items(us)),
        flag_hold_source(s,s.base,array,start,length(quiet_items(us)),spare+suc(length(quiet_items(us))))]:
    items=quiet_items(us)
    cells=spread_from_row(s,array,start,0,us,row,tracked,owner)
    match flags_batch(s,g,counts,s.base,array,start,0,length(items),items,spare,apart,desk,cells,kept,
            sym(zero_add(length(items)))):
        case Goes(middle,flag_ended,flag_kept):
            match holds_batch(s,over(lambda f:armed(f),g,items),counts,middle,array,start,0,length(items),
                    nonneg(0),items,spare,apart,desk,cells,flag_kept,sym(zero_add(length(items)))):
                case Answers(final,hold_ended,hold_kept):
                    first: Eq[collect_flag(spare+suc(length(items)),s.w,s.base,nonneg(length(items)),At(array,start)),
                        Done(middle,Tt())]=step(flag_ended,Refl())
                    second: Eq[collect_hold(spare+suc(length(items)),s.w,middle,nonneg(length(items)),At(array,start)),
                        Done(final,asked(s.w,nonneg(0),items))]=step(hold_ended,Refl())
                    return Answers(final,step(first,second),hold_kept)
