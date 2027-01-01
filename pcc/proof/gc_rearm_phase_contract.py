"""The old rearm premise forbade an occupied future disposal slot.

Actual final inline rearm precedes the slot-clearing loop. The corrected early
site has no already-cleared slots and its own post-recheck base image.
This theorem is a negative control for the former premise, not a runtime
memory-corruption claim.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg
from pcc.proof.prelude import Eq,Refl,And,Both,Empty,cong,sym,trans,absurd
from pcc.proof.memory import Cell,Memory,Flags,Count,State,Link,At,Null,is_null
from pcc.proof.collector_ground import Kept
from pcc.proof.collector_dispose import Deal
from pcc.proof.collector_refinement import true_is_false
from pcc.proof.collector_end_to_end import rearm_site,rearm_initial_memory


def empty_link(c:Cell)->Bool:
    match c:
        case Link(p):return is_null(p)
        case _:return False


def old_premise_excludes_occupied_slot(d:Deal,m:Memory,g:Fn[Nat,Flags],
        old:Kept[d.j.s,g,d.counts,m],b:Nat,o:Nat,v:Nat,
        planned:Eq[d.j.s.spot(b)(o),True],actual:Eq[m.heap(b)(o),Link(At(v,0))])->Empty:
    same=trans(sym(actual),old.empty(b)(o)(planned))
    impossible_bit:Eq[False,True]=cong(empty_link,same)
    return true_is_false(False,impossible_bit,Refl())


def early_accepts_occupied_slot(d:Deal,m:Memory,g:Fn[Nat,Flags],b:Nat,o:Nat,v:Nat,
        planned:Eq[d.j.s.spot(b)(o),True],actual:Eq[m.heap(b)(o),Link(At(v,0))],
        states:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[m.heap(d.j.s.k.node(v))(16),State(g(v))]]],
        counted:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[m.heap(v)(0),Count(nonneg(d.counts(v)))]]])->And[
        Kept[rearm_site(d,m),g,d.counts,m],And[Eq[rearm_site(d,m).spot(b)(o),False],Eq[m.heap(b)(o),Link(At(v,0))]]]:
    return Both(rearm_initial_memory(d,m,g,states,counted),Both(Refl(),actual))
