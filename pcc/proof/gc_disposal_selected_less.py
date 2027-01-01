"""A direct-free verdict is confined to the exact selected whole-view roster.

For the fresh stopped branch the initial mark / candidate theorem, and
the monotone export-filter theorem, supply exact membership in the
current unmarked census. That equality discharges the disposal rule
that a directly freed object's identity really is in the chosen batch.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Pi,Fn
from pcc.proof.prelude import Eq,sym,trans
from pcc.proof.arithmetic import band_left,band_right,both
from pcc.proof.collector_clear import dead,frees
from pcc.proof.collector_dispose import Deal,doomed,unseen
from pcc.proof.collector_disposal_kind import deferred_kind
from pcc.proof.collector_refinement import covered,chosen
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_progress import seen
from pcc.proof.collector_verdict import listed


def exact_selection_implies_less(d:Deal,whole:Fn[Nat,Bool],
        tracked:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[whole(v),True]]],
        selected:Pi[Nat,lambda v:Eq[listed(v,d.items),whole(v) and not seen(d.g(v))]],
        dies:Pi[Nat,lambda v:Eq[frees(d.j.s.k,d.active,d.g,d.j.kind,v),d.j.freed(v)]],
        v:Nat,gone:Eq[d.j.freed(v),True])->Eq[doomed(d,v),True]:
    frees_yes=trans(dies(v),gone)
    dead_yes=band_left(dead(d.j.s.k,d.active,d.g,v),not deferred_kind(d.j.kind(v)),frees_yes)
    cover_yes=band_left(covered(d.j.s.k,d.active,d.g,v),unmarked(d.g(v)),dead_yes)
    unmarked_yes=band_right(covered(d.j.s.k,d.active,d.g,v),unmarked(d.g(v)),dead_yes)
    tracked_yes=band_left(d.j.s.k.tracked(v),chosen(d.active,d.g(v)),cover_yes)
    mark_no=trans(sym(unseen(d.g(v))),unmarked_yes)
    member=trans(selected(v),both(tracked(v)(tracked_yes),mark_no))
    return both(member,mark_no)
