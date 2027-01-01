"""Retirement transports the actual object identity roster to pre-release.

Freed object identities have gone storage. Surviving counted objects
have the actual Owed header; previously dead logical identities remain
absent because the prefix touches neither their storage nor a collector
array alias. The original physical ObjectLive observation and roster
geometry are retained; no new live bitmap is chosen after disposal.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,rewrite
from pcc.proof.prelude import Eq,Refl,And,Inl,Inr,trans,sym,cong
from pcc.proof.memory import Count,Gone,is_gone
from pcc.proof.arithmetic import band_left
from pcc.proof.collector_refinement import look,and_false,and_left_false,both_false
from pcc.proof.collector_ground import touched
from pcc.proof.collector_dispose import Deal,before,empty_nodes,two_true
from pcc.proof.gc_disposal_pre_release import BeforeRelease
from pcc.proof.gc_disposal_pre_release_model import pre_release_model
from pcc.proof.gc_raw_live_identity import ObjectLive


def old_header_untouched(d:Deal,v:Nat,not_thing:Eq[d.j.s.thing(v),False],
        not_slot:Eq[d.j.s.spot(v)(0),False])->Eq[touched(d.j.s,v,0),False]:
    return both_false(d.j.s.k.is_node(v) and 0==16,(d.j.s.thing(v) and 0==0) or d.j.s.spot(v)(0),
        and_false(d.j.s.k.is_node(v)),both_false(d.j.s.thing(v) and 0==0,d.j.s.spot(v)(0),
            and_left_false(d.j.s.thing(v),True,not_thing),not_slot))


def exact_live(d:Deal,prefix:BeforeRelease[d],objects:Fn[Nat,Bool],prior:ObjectLive(before(d),d.j.s.base,objects),
        roster:Pi[Nat,lambda v:Eq[d.j.s.thing(v),d.live(v)]],
        not_arrays:Pi[Nat,lambda v:Fn[Eq[objects(v),True],And[Eq[v==d.j.desk,False],Eq[v==d.j.bag,False]]]],
        not_nodes:Pi[Nat,lambda v:Fn[Eq[objects(v),True],Eq[empty_nodes(d)(v),False]]],
        header_not_slot:Pi[Nat,lambda v:Fn[Eq[objects(v),True],Eq[d.j.s.spot(v)(0),False]]],v:Nat)->Eq[
            pre_release_model(d).live(v),objects(v) and not is_gone(prefix.memory.heap(v)(0))]:
    match look(d.j.freed(v)):
        case Inl(gone):
            return rewrite(gone,rewrite(prefix.freed(v)(0)(gone),sym(and_false(objects(v)))))
        case Inr(kept):
            match look(d.live(v)):
                case Inl(live):
                    old_object=band_left(objects(v),not is_gone(d.j.s.base.heap(v)(0)),trans(sym(prior(v)),live))
                    thing=trans(roster(v),live)
                    word=prefix.owed.counted(v)(two_true(d.j.s.thing(v),d.j.freed(v),thing,kept))
                    return rewrite(kept,rewrite(live,rewrite(old_object,rewrite(word,Refl()))))
                case Inr(dead):
                    match look(objects(v)):
                        case Inr(not_object):return rewrite(kept,rewrite(dead,rewrite(not_object,Refl())))
                        case Inl(object_yes):
                            not_thing=trans(roster(v),dead)
                            arrays=not_arrays(v)(object_yes)
                            apart=both_false(d.j.s.thing(v) and 0==0,v==d.j.desk or v==d.j.bag,
                                and_left_false(d.j.s.thing(v),True,not_thing),both_false(v==d.j.desk,v==d.j.bag,arrays.left,arrays.right))
                            same=prefix.same(v)(0)(kept)(not_nodes(v)(object_yes))(apart)(
                                old_header_untouched(d,v,not_thing,header_not_slot(v)(object_yes)))
                            return rewrite(kept,trans(prior(v),sym(cong(lambda c:objects(v) and not is_gone(c),same))))
