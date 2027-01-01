"""The physical postcondition for pre- and post-collection reachable objects.

The source mark verdict, exact counted heap, actual selected/freed relation
and Retired witness suffice. A path from a root or counted owner at the
stable pre-disposal snapshot cannot end in a freed object. Its concrete
header is still present with the settled count. This is a stable-cut
result, not a statement that arbitrary concurrent mutator snapshots agree.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,rewrite,impossible,linear
from pcc.proof.prelude import Eq,Refl,Unit,Inl,Inr,absurd,sym,trans,cong
from pcc.proof.arithmetic import band_left,band_right,not_true
from pcc.proof.memory import Out,Count
from pcc.proof.heap_safety import Heap,Reach,Owned,Borrowed,Through,Sound,named_is_live
from pcc.proof.collector_dispose import Deal,Retired,after,before,doomed,exact_of
from pcc.proof.collector_safety import Marked,unowned,unrooted,closed
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_progress import seen
from pcc.proof.collector_refinement import look,true_is_false


def pre_reachable_kept(d:Deal,v:Nat,reach:Reach[before(d),v],good:Sound[before(d)],
        marked:Marked[lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,
            lambda q:listed(q,d.items),d.rooted,d.finalized,lambda q:seen(d.g(q))])->Eq[doomed(d,v),False]:
    batch:Fn[Nat,Bool]=lambda q:listed(q,d.items)
    flags:Fn[Nat,Bool]=lambda q:seen(d.g(q))
    match look(doomed(d,v)):
        case Inr(kept):return kept
        case Inl(gone):
            match reach:
                case Owned(some):
                    zero=unowned(batch,before(d).edges,d.owners,d.counts,batch,d.rooted,d.finalized,flags,exact_of(before(d),good),marked,v,gone)
                    return absurd(true_is_false(1<=d.owners(v),some,trans(cong(lambda n:1<=n,zero),Refl())))
                case Borrowed(root):
                    none=unrooted(batch,before(d).edges,d.counts,batch,d.rooted,d.finalized,flags,marked,v,gone)
                    return absurd(true_is_false(d.rooted(v),root,none))
                case Through(s,path,edge):
                    gone_source=closed(batch,before(d).edges,d.owners,d.counts,batch,d.rooted,d.finalized,flags,
                        exact_of(before(d),good),marked,s,v,edge,gone)
                    return absurd(true_is_false(doomed(d,s),gone_source,pre_reachable_kept(d,s,path,good,marked)))


def pre_reachable_not_freed(d:Deal,v:Nat,reach:Reach[before(d),v],good:Sound[before(d)],
        marked:Marked[lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,
            lambda q:listed(q,d.items),d.rooted,d.finalized,lambda q:seen(d.g(q))],
        less:Pi[Nat,lambda q:Fn[Eq[d.j.freed(q),True],Eq[doomed(d,q),True]]])->Eq[d.j.freed(v),False]:
    match look(d.j.freed(v)):
        case Inr(kept):return kept
        case Inl(gone):return absurd(true_is_false(doomed(d,v),less(v)(gone),pre_reachable_kept(d,v,reach,good,marked)))


def pre_reachable_header(d:Deal,out:Out[Unit],retired:Retired[d.j,d.g,d.items,after(d),out],
        v:Nat,reach:Reach[before(d),v],good:Sound[before(d)],
        marked:Marked[lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,
            lambda q:listed(q,d.items),d.rooted,d.finalized,lambda q:seen(d.g(q))],
        less:Pi[Nat,lambda q:Fn[Eq[d.j.freed(q),True],Eq[doomed(d,q),True]]],
        physical:Pi[Nat,lambda q:Fn[Eq[d.live(q),True],Eq[d.j.s.thing(q),True]]])->Eq[
        retired.after.heap(v)(0),Count(nonneg(after(d).counts(v)))]:
    return retired.counted(v)(physical(v)(named_is_live(before(d),v,reach,good)))(
        pre_reachable_not_freed(d,v,reach,good,marked,less))


def post_reachable_header(d:Deal,out:Out[Unit],retired:Retired[d.j,d.g,d.items,after(d),out],
        v:Nat,reach:Reach[after(d),v],physical:Pi[Nat,lambda q:Fn[Eq[d.live(q),True],Eq[d.j.s.thing(q),True]]])->Eq[
        retired.after.heap(v)(0),Count(nonneg(after(d).counts(v)))]:
    live=named_is_live(after(d),v,reach,retired.sound)
    prior=band_right(not d.j.freed(v),d.live(v),live)
    kept=not_true(d.j.freed(v),band_left(not d.j.freed(v),d.live(v),live))
    return retired.counted(v)(physical(v)(prior))(kept)
