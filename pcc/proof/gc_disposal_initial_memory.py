"""Initial disposal memory is the actual observed stopped snapshot.

Before any slot is cleared, the frame and global-name preservation fields
of Kept follow by reflexivity. There is no cleared slot. Type tags and
raw scratch arrays are untouched under the physical distinct-word
observations. No separate memory-transition postulate is needed.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Int,Fn,Pi,nonneg,impossible
from pcc.proof.prelude import Eq,Refl
from pcc.proof.memory import Memory,Count,State,Flags,Link,Null
from pcc.proof.collector_ground import Ground,Kept,Keeps,touched
from pcc.proof.collector_clear import cut,Tagged,Tags,second_false
from pcc.proof.collector_dispose import nothing
from pcc.proof.collector_refinement import both_false,and_left_false
from pcc.proof.arithmetic import band_right


def no_cleared_slot(s:Ground,b:Nat,o:Nat,yes:Eq[cut(s,lambda x:lambda y:nothing(x,y)).spot(b)(o),True])->Eq[
        s.base.heap(b)(o),Link(Null())]:
    contradiction:Eq[False,True]=band_right(s.spot(b)(o),False,yes)
    return impossible(contradiction)


def initial_kept(s:Ground,g:Fn[Nat,Flags],counts:Fn[Nat,Nat],
        states:Pi[Nat,lambda v:Fn[Eq[s.k.tracked(v),True],Eq[s.base.heap(s.k.node(v))(16),State(g(v))]]],
        counted:Pi[Nat,lambda v:Fn[Eq[s.thing(v),True],Eq[s.base.heap(v)(0),Count(nonneg(counts(v)))]]])->Kept[
            cut(s,lambda x:lambda y:nothing(x,y)),g,counts,s.base]:
    return Keeps(states,counted,lambda b:lambda o:lambda _:Refl(),lambda _:Refl(),Refl(),
        lambda b:lambda o:lambda yes:no_cleared_slot(s,b,o,yes))


def tag_untouched(s:Ground,v:Nat,not_slot:Eq[s.spot(v)(8),False])->Eq[touched(s,v,8),False]:
    return both_false(s.k.is_node(v) and 8==16,(s.thing(v) and 8==0) or s.spot(v)(8),
        second_false(s.k.is_node(v),8==16,Refl()),
        both_false(s.thing(v) and 8==0,s.spot(v)(8),second_false(s.thing(v),8==0,Refl()),not_slot))


def tags_from_words(s:Ground,kind:Fn[Nat,Int],
        words:Pi[Nat,lambda v:Fn[Eq[s.thing(v),True],Eq[s.base.heap(v)(8),Count(kind(v))]]],
        no_tag_slot:Pi[Nat,lambda v:Fn[Eq[s.thing(v),True],Eq[s.spot(v)(8),False]]])->Tagged[s,kind]:
    return Tags(words,lambda v:lambda thing:tag_untouched(s,v,no_tag_slot(v)(thing)))


def fresh_raw_untouched(s:Ground,b:Nat,no_node:Eq[s.k.is_node(b),False],no_thing:Eq[s.thing(b),False],
        no_spot:Pi[Nat,lambda o:Eq[s.spot(b)(o),False]],o:Nat)->Eq[touched(s,b,o),False]:
    return both_false(s.k.is_node(b) and o==16,(s.thing(b) and o==0) or s.spot(b)(o),
        and_left_false(s.k.is_node(b),o==16,no_node),
        both_false(s.thing(b) and o==0,s.spot(b)(o),and_left_false(s.thing(b),o==0,no_thing),no_spot(o)))
