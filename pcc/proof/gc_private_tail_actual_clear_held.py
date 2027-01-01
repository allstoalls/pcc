"""Bind the zero held-bit roster to the actual clear stage's physical node word."""
from __future__ import annotations
from pcc.proof.runtime import Nat
from pcc.proof.prelude import Eq,trans,cong
from pcc.proof.collector_dispose import Deal,Ready,clear_stage
from pcc.proof.collector_verdict import listed
from pcc.proof.gc_private_tail_clear_held import held_word,roster_clear


def actual_held_cleared(d:Deal,ready:Ready[d],q:Nat,tracked:Eq[d.j.s.k.tracked(q),True],member:Eq[listed(q,d.items),True])->Eq[
        held_word(clear_stage(d,ready).after.heap(d.j.s.k.node(q))(16)),False]:
    observed=clear_stage(d,ready)
    return trans(cong(held_word,observed.kept.states(q)(tracked)),roster_clear(d.g,d.items,q,member))
