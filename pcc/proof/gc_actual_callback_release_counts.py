"""The actual combined callback release loop, including dropped identities.

The stable direct disposal model's normal-survivor prefix is not a second
release operation. The physical array used by the source contains that
prefix followed by saved-but-no-longer-current holds. The actual loop gives
up both exactly once. This establishes its count frame under the source
release projection; callback-driven later reclamation needs the actual
intervening mutator history, not a memory-free claim here.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,nonneg,suc
from pcc.proof.prelude import Eq,List,Refl,subst,trans,sym,cong,monus
from pcc.proof.memory import At,Memory,Count
from pcc.proof.collector_dispose import Deal,twice_less,after,doomed,chosen
from pcc.proof.collector_dispose import remains
from pcc.proof.collector_settle import left_of,after_all,settled_counts,Once
from pcc.proof.collector_clear import drop,refs_to,live_counts
from pcc.proof.collector_yard import every
from pcc.proof.collection import inside
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_free import Named
from pcc.proof.collector_finish import All,Owed,Let,Lets,Owes,size_of
from pcc.proof.collector_disposal_source import collect_release
from pcc.proof.callback_hold_ownership_source import Record,outcomes
from pcc.proof.callback_hold_ownership import owners,consumed,dropped,releases
from pcc.proof.callback_hold_release import actual_callback_release
from pcc.proof.gc_callback_release_suffix import ActualVerdicts,actual_suffix_count
from pcc.proof.gc_revalidated_batch_once import revalidated_objects


def normal_counts(d:Deal)->Fn[Nat,Nat]:
    return after_all(lambda v:doomed(d,v),d.j.freed,d.counts,d.owned,d.j.bases,d.items)


def combined_counts(d:Deal,records:List[Record])->Fn[Nat,Nat]:
    return drop(lambda v:every(v),normal_counts(d),dropped(outcomes(records)))


def actual_combined_counts(d:Deal,records:List[Record],actual:ActualVerdicts[d.j.freed,records],
        same:Eq[d.items,revalidated_objects(records)],base:Memory,m:Memory,spare:Nat,
        named:Named[base,d.j.bag,0,0,releases(outcomes(records))],
        live:All(lambda v:remains(d.j.s.thing,d.j.freed,v),releases(outcomes(records))),
        owed:Owed[lambda v:remains(d.j.s.thing,d.j.freed,v),base,twice_less(d),m],
        no_bag:Eq[remains(d.j.s.thing,d.j.freed,d.j.bag),False],
        held:Pi[Nat,lambda v:Eq[refs_to(v,owners(records))<=twice_less(d)(v)+refs_to(v,consumed(outcomes(records))),True]])->Let[
        lambda v:remains(d.j.s.thing,d.j.freed,v),base,combined_counts(d,records),
        collect_release(spare+suc(size_of(releases(outcomes(records)))),d.j.s.w,m,
            nonneg(size_of(releases(outcomes(records)))),At(d.j.bag,0))]:
    source=actual_callback_release(d.j.s.w,lambda v:remains(d.j.s.thing,d.j.freed,v),base,m,twice_less(d),
        records,d.j.bag,spare,named,live,owed,no_bag,held)
    split=actual_suffix_count(d.j.freed,records,actual,twice_less(d))
    exact=trans(split,cong(lambda xs:drop(lambda v:every(v),
        drop(lambda v:every(v),twice_less(d),left_of(d.j.freed,xs)),dropped(outcomes(records))),sym(same)))
    return subst(lambda counts:Let[lambda v:remains(d.j.s.thing,d.j.freed,v),base,counts,
        collect_release(spare+suc(size_of(releases(outcomes(records)))),d.j.s.w,m,
            nonneg(size_of(releases(outcomes(records)))),At(d.j.bag,0))],exact,source)


def model_combined_count(d:Deal,records:List[Record],v:Nat,
        less:Pi[Nat,lambda u:Fn[Eq[d.j.freed(u),True],Eq[doomed(d,u),True]]],
        none:Pi[Nat,lambda u:Eq[inside(lambda q:listed(q,d.items),d.others,u),0]],once:Once(d.items),
        stays:Eq[d.j.freed(v),False])->Eq[combined_counts(d,records)(v),
        drop(lambda q:every(q),after(d).counts,dropped(outcomes(records)))(v)]:
    suffix=dropped(outcomes(records))
    prefix=settled_counts(d.live,d.owners,d.counts,d.rooted,lambda q:doomed(d,q),d.j.freed,
        d.refs,d.owned,d.j.bases,d.items,d.others,less,lambda q:lambda gone:chosen(d,q,gone),none,once,v,stays)
    return trans(live_counts(lambda q:every(q),normal_counts(d),suffix,v,Refl()),trans(
        cong(lambda n:monus(n,refs_to(v,suffix)),prefix),sym(live_counts(lambda q:every(q),after(d).counts,suffix,v,Refl()))))
