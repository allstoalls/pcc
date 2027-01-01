"""The pre-release heap is the actual clear/retire model, before unholding.

Use the very same Ready verdict and ownership split as the existing
four-loop theorem. The model does not remove survivor collector holds
until the combined release array is drained. Counts surviving the
physical free/drain prefix equal this model's counts, and its heap is
sound independently of the eventual normal release.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi
from pcc.proof.prelude import Eq,Refl,trans,cong,monus,absurd
from pcc.proof.heap_safety import Heap,Sound,retire,retire_good,released
from pcc.proof.collection import inside
from pcc.proof.collector_verdict import listed,graph
from pcc.proof.collector_progress import seen
from pcc.proof.collector_dispose import Deal,Ready,before,doomed,chosen,twice_less,once_less,exact_of
from pcc.proof.collector_clear import drop,kids_of,refs_to
from pcc.proof.collector_settle import Cleared,cleared_good,nobody_names,live_counts,lives_on,freed_graph,inside_fewer,left_with
from pcc.proof.collector_safety import unowned,unrooted,closed
from pcc.proof.collector_yard import every


def cleared_model(d:Deal)->Heap:
    return Cleared(d.live,d.owners,d.counts,lambda v:listed(v,d.items),d.rooted,lambda v:doomed(d,v),
        d.refs,d.owned,d.j.bases,d.items,d.others)


def pre_release_model(d:Deal)->Heap:
    return retire(cleared_model(d),d.j.freed)


def pre_release_good(d:Deal,r:Ready[d])->Sound[pre_release_model(d)]:
    return retire_good(cleared_model(d),d.j.freed,
        cleared_good(d.live,d.owners,d.counts,lambda v:listed(v,d.items),d.rooted,lambda v:doomed(d,v),
            d.refs,d.owned,d.j.bases,d.items,d.others,r.good,r.split,r.fewer),
        lambda v:lambda gone:unowned(lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.owners,d.counts,
            lambda q:listed(q,d.items),d.rooted,d.finalized,lambda q:seen(d.g(q)),exact_of(before(d),r.good),r.done,v,r.less(v)(gone)),
        lambda v:lambda gone:unrooted(lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,lambda q:listed(q,d.items),d.rooted,
            d.finalized,lambda q:seen(d.g(q)),r.done,v,r.less(v)(gone)),
        lambda s:lambda v:lambda member:lambda gone:absurd(nobody_names(
            lambda q:doomed(d,q),d.j.freed,d.refs,d.j.bases,d.items,d.others,r.less,
            lambda q:lambda dead:chosen(d,q,dead),r.none,r.fewer,r.spares,
            lambda u:lambda q:lambda edge:lambda dead:closed(lambda x:listed(x,d.items),graph(d.refs,d.items,d.others),d.owners,d.counts,
                lambda x:listed(x,d.items),d.rooted,d.finalized,lambda x:seen(d.g(x)),exact_of(before(d),r.good),r.done,u,q,edge,dead),
            s,v,member,gone)))


def pre_release_count(d:Deal,r:Ready[d],v:Nat,stays:Eq[d.j.freed(v),False])->Eq[twice_less(d)(v),pre_release_model(d).counts(v)]:
    dead:Fn[Nat,Bool]=lambda q:doomed(d,q)
    cleared=kids_of(dead,d.owned,d.items)
    bases=kids_of(d.j.freed,d.j.bases,d.items)
    return trans(live_counts(lambda q:every(q),once_less(d),bases,v,Refl()),
        trans(cong(lambda n:monus(n,refs_to(v,bases)),live_counts(d.j.freed,d.counts,cleared,v,stays)),
            lives_on(d.j.freed(v),monus(d.counts(v),refs_to(v,cleared)),
                inside(d.j.freed,graph(lambda u:left_with(dead,d.j.bases,d.refs,u),d.items,d.others),v),
                refs_to(v,bases),freed_graph(dead,d.j.freed,d.refs,d.j.bases,d.items,d.others,r.less,v,
                    inside_fewer(d.j.freed,lambda u:listed(u,d.items),d.others,v,
                        lambda u:lambda gone:chosen(d,u,r.less(u)(gone)),r.none(v))),stays)))
