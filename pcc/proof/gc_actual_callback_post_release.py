"""Physical count frame and abstract heap after the complete callback roster.

The base retirement theorem covers the still-valid candidate holds.
Dropped identities are reclassified before that stable cut and are
ordinary private owner credits. The production array gives up the normal
prefix and dropped suffix only once. The final heap is Sound and every
surviving physical count matches it under the source decrement
projection. Later deallocation/callback mutations must still be modeled.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.runtime import Nat,Bool,Fn,Pi,Data,nonneg,suc
from pcc.proof.prelude import Eq,Refl,List,Maybe,Unit,Tt,cong,trans,sym
from pcc.proof.memory import At,Memory,Count,Out,Done
from pcc.proof.arithmetic import band_right,not_true
from pcc.proof.heap_safety import Heap,Sound
from pcc.proof.collection import inside
from pcc.proof.collector_dispose import Deal,Retired,after,doomed,remains,twice_less
from pcc.proof.collector_settle import Once
from pcc.proof.collector_verdict import listed
from pcc.proof.collector_clear import refs_to
from pcc.proof.collector_free import Named
from pcc.proof.collector_finish import All,Owed,Lets,Owes,size_of
from pcc.proof.collector_disposal_source import collect_release
from pcc.proof.callback_hold_ownership_source import Record,outcomes
from pcc.proof.callback_hold_ownership import owners,consumed,dropped,releases
from pcc.proof.gc_callback_release_suffix import ActualVerdicts
from pcc.proof.gc_revalidated_batch_once import original_objects,revalidated_objects
from pcc.proof.gc_actual_callback_release_counts import actual_combined_counts,model_combined_count
from pcc.proof.gc_dropped_credit_budget import dropped_private_budget
from pcc.proof.gc_drop_owner_rows import drop_owners,drop_owner_matches_source,drop_owner_sound


def final_model(d:Deal,records:List[Record])->Heap:
    return drop_owners(after(d),dropped(outcomes(records)))


class PostRelease[thing:Fn[Nat,Bool],h:Heap,out:Out[Unit]](Data):pass


@dataclass(frozen=True)
class Released[thing:Fn[Nat,Bool],h:Heap,out:Out[Unit]](PostRelease[thing,h,out]):
    image:Memory
    ended:Eq[out,Done(image,Tt())]
    counted:Pi[Nat,lambda v:Fn[Eq[thing(v),True],Eq[image.heap(v)(0),Count(nonneg(h.counts(v)))]]]
    sound:Sound[h]


def actual_callback_post_release(d:Deal,records:List[Record],actual:ActualVerdicts[d.j.freed,records],
        same:Eq[d.items,revalidated_objects(records)],normal_out:Out[Unit],
        retired:Retired[d.j,d.g,d.items,after(d),normal_out],
        original_once:Once(original_objects(records)),current_once:Once(d.items),
        less:Pi[Nat,lambda u:Fn[Eq[d.j.freed(u),True],Eq[doomed(d,u),True]]],
        none:Pi[Nat,lambda u:Eq[inside(lambda q:listed(q,d.items),d.others,u),0]],
        credits:Pi[Nat,lambda q:Fn[Eq[1<=refs_to(q,dropped(outcomes(records))),True],Eq[1<=after(d).owners(q),True]]],
        base:Memory,m:Memory,spare:Nat,named:Named[base,d.j.bag,0,0,releases(outcomes(records))],
        live:All(lambda v:remains(d.j.s.thing,d.j.freed,v),releases(outcomes(records))),
        owed:Owed[lambda v:remains(d.j.s.thing,d.j.freed,v),base,twice_less(d),m],
        no_bag:Eq[remains(d.j.s.thing,d.j.freed,d.j.bag),False],
        held:Pi[Nat,lambda v:Eq[refs_to(v,owners(records))<=twice_less(d)(v)+refs_to(v,consumed(outcomes(records))),True]])->PostRelease[
        lambda v:remains(d.j.s.thing,d.j.freed,v),final_model(d,records),
        collect_release(spare+suc(size_of(releases(outcomes(records)))),d.j.s.w,m,
            nonneg(size_of(releases(outcomes(records)))),At(d.j.bag,0))]:
    source=actual_combined_counts(d,records,actual,same,base,m,spare,named,live,owed,no_bag,held)
    model=drop_owner_sound(after(d),dropped(outcomes(records)),
        dropped_private_budget(after(d),records,original_once,credits),retired.sound)
    match source:
        case Lets(image,ended,Owes(counted,_,_,_)):
            return Released(image,ended,lambda v:lambda t:trans(counted(v)(t),cong(lambda n:Count(nonneg(n)),
                trans(model_combined_count(d,records,v,less,none,current_once,
                    not_true(d.j.freed(v),band_right(d.j.s.thing(v),not d.j.freed(v),t))),
                    sym(drop_owner_matches_source(after(d),dropped(outcomes(records)),v))))),model)
