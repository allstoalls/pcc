"""A cleared physical slot stays null through the actual free/drain prefix.

The clear-stage Kept witness supplies the concrete null store. A slot
in surviving storage cannot be an ended allocation, a count header,
or either collector work array. The verified free/drain frames then
carry that same word to the actual pre-release memory.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool
from pcc.proof.prelude import Eq,trans
from pcc.proof.memory import Memory,Link,Null
from pcc.proof.arithmetic import both
from pcc.proof.collector_refinement import both_false
from pcc.proof.collector_ground import Kept
from pcc.proof.collector_clear import cut
from pcc.proof.collector_yard import Standing
from pcc.proof.collector_plan import yard
from pcc.proof.collector_finish import Wiped
from pcc.proof.collector_dispose import Deal,Ready,now,once_less,twice_less,empty_nodes,final_freed


def cleared_slot(d:Deal,r:Ready[d],m1:Memory,m2:Memory,m3:Memory,
        kept:Kept[cut(d.j.s,d.j.cleared),now(d),once_less(d),m1],
        standing:Standing[yard(d.j,m1),d.final,d.final,twice_less(d),m2],
        wiped:Wiped[m2,empty_nodes(d),m3],b:Nat,o:Nat,
        live:Eq[d.j.freed(b),False],not_node:Eq[empty_nodes(d)(b),False],
        apart:Eq[(d.j.s.thing(b) and o==0) or (b==d.j.desk or b==d.j.bag),False],
        slot:Eq[d.j.s.spot(b)(o),True],done:Eq[d.j.cleared(b)(o),True])->Eq[m3.heap(b)(o),Link(Null())]:
    return trans(wiped.same(b)(o)(not_node),trans(standing.same(b)(o)(both_false(
        d.final(b),(d.j.s.thing(b) and o==0) or (b==d.j.desk or b==d.j.bag),trans(final_freed(d,r,b),live),apart)),
        kept.empty(b)(o)(both(slot,done))))
