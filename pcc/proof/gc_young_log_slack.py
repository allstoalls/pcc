"""What the dynamic young-log limit actually charges.

Allocated chunk capacity is not current occupied hint count. A chain
reset, compaction, exited carrier, or partial current chunk leaves
slack. A cap-triggered census is charged by actual hints plus that
explicit slack; failure to allocate before the cap is not admitted.
Likewise a later decline in tracked population does not shrink chunks
already allocated: an admitted allocation respects the historical
maximum of the sampled capacity limits.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,linear,rewrite
from pcc.proof.prelude import Eq,Refl,monus,Inl,Inr
from pcc.proof.arithmetic import band_left,band_right,monus_back
from pcc.proof.collector_refinement import look
from pcc.proof.lists import total,length
from pcc.proof.gc_incremental_cost_source import chunk_entries,chunk_count_floor,chunk_count_limit,young_log_capacity
from pcc.proof.gc_incremental_cost import each_at_most,full_log_pays_for_census,allocated_chunk_stays_below_limit


def slack(used:list[Nat])->Nat:
    match used:
        case []:return 0
        case [head,*rest]:return monus(chunk_entries(),head)+slack(rest)


def capacity_partition(used:list[Nat],bounded:Eq[each_at_most(used,chunk_entries()),True])->Eq[
        chunk_entries()*length(used),total(used)+slack(used)]:
    match used:
        case []:return Refl()
        case [head,*rest]:
            first=band_left(head<=chunk_entries(),each_at_most(rest,chunk_entries()),bounded)
            later=band_right(head<=chunk_entries(),each_at_most(rest,chunk_entries()),bounded)
            return linear(monus_back(chunk_entries(),head,first),capacity_partition(rest,later))


def cap_rejection_charge(tracked:Nat,quotient:Nat,used:list[Nat],
        bounded:Eq[each_at_most(used,chunk_entries()),True],
        quotient_rest:Eq[tracked<4*chunk_entries()*(quotient+1),True],
        cap_reached:Eq[chunk_count_limit(quotient)<=length(used),True])->Eq[
            tracked<4*(total(used)+slack(used)),True]:
    return linear(full_log_pays_for_census(tracked,quotient,quotient_rest),
        cap_reached,capacity_partition(used,bounded))


def limit_monotone(a:Nat,b:Nat,order:Eq[a<=b,True])->Eq[chunk_count_limit(a)<=chunk_count_limit(b),True]:
    match look(a+1<chunk_count_floor()),look(b+1<chunk_count_floor()):
        case Inl(lo),Inl(hi):return rewrite(lo,rewrite(hi,Refl()))
        case Inl(lo),Inr(hi):return rewrite(lo,rewrite(hi,linear(hi)))
        case Inr(lo),Inl(hi):return rewrite(lo,rewrite(hi,linear(lo,hi,order)))
        case Inr(lo),Inr(hi):return rewrite(lo,rewrite(hi,linear(order)))


def admitted_below_peak(quotient:Nat,peak:Nat,used:Nat,history:Eq[quotient<=peak,True],
        room:Eq[used<chunk_count_limit(quotient),True])->Eq[used+1<=chunk_count_limit(peak),True]:
    return linear(allocated_chunk_stays_below_limit(quotient,used,room),limit_monotone(quotient,peak,history))
