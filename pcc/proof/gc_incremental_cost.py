"""Checked conditional work bounds and the limit of the soft pause budget."""
from __future__ import annotations

from pcc.proof.arithmetic import monus_back,mul_mono_right,le_trans
from pcc.proof.gc_incremental_cost_source import (
    slot_limit,build_return_limit,build_examine_limit,ordinary_poll_units,demote_poll_units,
    piece_target,chunk_entries,chunk_count_floor,chunk_count_limit,chunk_bytes,block_nodes,block_bytes,
    pack_items,pack_bytes,scan_positions,metered_full,group_root_hops,group_hop_bound,
    successful_log_sweep,discarded_hints,young_log_capacity,young_log_bytes,
    piece_after_group,stop_work_time,observed_call_time,gated_slice_limit,gated_verdict_limit,
    pending_release_payload,late_retry_work,
)
from pcc.proof.prelude import And,Both,Eq,Refl,absurd
from pcc.proof.runtime import Bool,Nat,linear


def bounded_slot_slice(left: Nat,limit: Nat) -> And[
        Eq[scan_positions(left,limit)<=left,True],
        Eq[scan_positions(left,limit)<=limit,True]]:
    match left,limit:
        case 0,_:
            return Both(linear(),linear())
        case _,0:
            return Both(linear(),linear())
        case _,_:
            previous=bounded_slot_slice(left-1,limit-1)
            return Both(linear(previous.left),linear(previous.right))


def physical_position_limit(left: Nat) -> Eq[scan_positions(left,slot_limit())<=128,True]:
    return bounded_slot_slice(left,slot_limit()).right


def unfinished_slice_fills_limit(left: Nat,limit: Nat,room: Eq[limit<=left,True]) -> Eq[
        scan_positions(left,limit),limit]:
    match left,limit:
        case 0,0:
            return Refl()
        case 0,_:
            return absurd(linear(room))
        case _,0:
            return Refl()
        case _,_:
            return linear(unfinished_slice_fills_limit(left-1,limit-1,linear(room)))


def at_most_one_terminal_scan_per_node(nodes: Nat,finals: Nat,partial: Nat,tail_slots: Nat,
        scans: Nat,positions: Nat,
        final_bound: Eq[finals<=nodes,True],
        one_per_call: Eq[scans,finals+partial],
        physical: Eq[positions,128*partial+tail_slots]) -> Eq[
        128*scans<=128*nodes+positions,True]:
    """Nonfinal ordinary slots fill 128 positions; final scans pay one node."""
    return linear(final_bound,one_per_call,physical)


def metered_structure_bound(found: Nat,batches: Nat,sub: Nat,mark: Nat,group: Nat,
        sweep: Nat,pack: Nat,examined: Nat,nodes: Nat,
        sub_partial: Nat,mark_partial: Nat,group_partial: Nat,
        mark_extra: Nat,pack_blocks: Nat,
        build_rows: Eq[found<=examined,True],
        subtract_rows: Eq[sub<=nodes+sub_partial,True],
        mark_rows: Eq[mark<=2*nodes+mark_partial+mark_extra,True],
        group_rows: Eq[group<=nodes+group_partial,True],
        sweep_rows: Eq[sweep<=nodes,True],
        pack_rows: Eq[pack<=2*nodes+pack_blocks,True]) -> Eq[
        metered_full(found,batches,sub,mark,group,sweep,pack)<=
        examined+8*batches+7*nodes+sub_partial+mark_partial+group_partial+mark_extra+pack_blocks,True]:
    # The per-pass final-once and gray/group-ring identity invariants are
    # required; extra marks for root/phase/block checks remain explicit.
    return linear(build_rows,subtract_rows,mark_rows,group_rows,sweep_rows,pack_rows)


def path_halving_at_most_depth(depth: Nat) -> Eq[group_root_hops(depth)<=depth,True]:
    match depth:
        case 0:
            return Refl()
        case 1:
            return Refl()
        case _:
            return linear(path_halving_at_most_depth(depth-2))


def grouping_parent_hops(edges: Nat,nodes: Nat,max_depth: Nat,
        forest: Eq[max_depth<=nodes,True]) -> Eq[
        2*edges*group_root_hops(max_depth)<=group_hop_bound(edges,nodes),True]:
    hops=le_trans(group_root_hops(max_depth),max_depth,nodes,path_halving_at_most_depth(max_depth),forest)
    return mul_mono_right(2*edges,group_root_hops(max_depth),nodes,hops)


def geometric_scan(start: Nat,doubles: Nat) -> Nat:
    match doubles:
        case 0:
            return start
        case _:
            return start+geometric_scan(start*2,doubles-1)


def last_capacity(start: Nat,doubles: Nat) -> Nat:
    match doubles:
        case 0:
            return start
        case _:
            return last_capacity(start*2,doubles-1)


def doubling_restarts_paid(start: Nat,doubles: Nat) -> Eq[
        geometric_scan(start,doubles)+start,2*last_capacity(start,doubles)]:
    """For capacity slots across strictly doubled tables, not arbitrary cell churn."""
    match doubles:
        case 0:
            return linear()
        case _:
            return linear(doubling_restarts_paid(start*2,doubles-1))


def young_hint_compaction_amortized(entries: Nat,kept: Nat,
        success: Eq[successful_log_sweep(entries,kept),True]) -> Eq[
        entries<=2*discarded_hints(entries,kept),True]:
    return linear(success,monus_back(entries,kept,linear(success)))


def complete_young_admission(quotient: Nat,logged: Nat,handover: Nat,middle: Nat,visited: Nat,
        in_log: Eq[visited<=logged+handover+middle,True],
        capacity: Eq[logged<=young_log_capacity(quotient),True]) -> Eq[
        visited<=young_log_capacity(quotient)+handover+middle,True]:
    # The bounded chunk population is a bound on raw log entries only;
    # without the complete-log precondition, allocator census replaces it.
    return linear(in_log,capacity)


def stable_young_sieve_visit_bound(logged: Nat,middle: Nat,gathered: Nat,physical: Nat,
        gather: Eq[gathered<=logged+middle,True],sieve_count: Nat,
        passes: Eq[sieve_count<=6*gathered+2*physical,True]) -> Eq[
        sieve_count<=6*(logged+middle)+2*physical,True]:
    return linear(gather,passes)


def grouped_piece_bound(prefix: Nat,group: Nat,room: Eq[prefix<piece_target(),True]) -> Eq[
        piece_after_group(prefix,group)<=1023+group,True]:
    return linear(room)


def no_fixed_piece_cap(group: Nat,large: Eq[piece_target()<group,True]) -> Eq[
        piece_target()<piece_after_group(0,group),True]:
    return linear(large)


def conditional_soft_deadline(budget: Nat,before_poll: Nat,interval: Nat,tail: Nat,max_interval: Nat,
        last_on_time: Eq[before_poll<=budget,True],
        bounded_unit: Eq[interval<=max_interval,True]) -> Eq[
        stop_work_time(before_poll,interval,tail)<=budget+max_interval+tail,True]:
    return linear(last_on_time,bounded_unit)


def entering_stop_is_extra_time(rendezvous: Nat,stopped: Nat,resume: Nat) -> Eq[
        stopped<=observed_call_time(rendezvous,stopped,resume),True]:
    return linear()


def cannot_claim_hard_deadline(budget: Nat) -> Eq[
        budget<stop_work_time(0,budget+1,0),True]:
    # The source admits uninterruptible root/extension/young-graph costs.
    # Their elapsed clock time itself is not bounded here.
    return linear()


def source_check_periods() -> And[Eq[build_return_limit(),64],
        And[Eq[build_examine_limit(),513],
        And[Eq[ordinary_poll_units(),32],Eq[demote_poll_units(),64]]]]:
    return Both(Refl(),Both(Refl(),Both(Refl(),Refl())))


def source_gate_batch_caps() -> And[Eq[gated_slice_limit(),9],Eq[gated_verdict_limit(),4]]:
    return Both(Refl(),Refl())


# A constructive trace of a handled stable-layout scan, not merely a
# supplied count of partial calls. The loop fuel is an upper bound on calls;
# each nonfinal call advances a full 128 positions from the actual cursor.
from dataclasses import dataclass
from pcc.proof.arithmetic import band_left,band_right
from pcc.proof.collector_refinement import look
from pcc.proof.lists import length,total
from pcc.proof.prelude import Inl,Inr,monus
from pcc.proof.runtime import Data,rewrite


class ScanTotals(Data):
    pass


@dataclass(frozen=True)
class Scanned(ScanTotals):
    positions: Nat
    partials: Nat
    finals: Nat
    left: Nat


def regular_scan(left: Nat,fuel: Nat) -> ScanTotals:
    match fuel:
        case 0:
            return Scanned(0,0,0,left)
        case _:
            if left<=slot_limit():
                return Scanned(left,0,1,0)
            else:
                rest=regular_scan(monus(left,slot_limit()),fuel-1)
                return Scanned(slot_limit()+rest.positions,1+rest.partials,rest.finals,rest.left)


def regular_scan_conserves_positions(left: Nat,fuel: Nat) -> Eq[
        regular_scan(left,fuel).positions+regular_scan(left,fuel).left,left]:
    match fuel:
        case 0:
            return linear()
        case _:
            match look(left<=slot_limit()):
                case Inl(last):
                    return rewrite(last,linear())
                case Inr(more):
                    split=monus_back(left,slot_limit(),linear(more))
                    previous=regular_scan_conserves_positions(monus(left,slot_limit()),fuel-1)
                    return rewrite(more,linear(split,previous))


def each_partial_pays_positions(left: Nat,fuel: Nat) -> Eq[
        128*regular_scan(left,fuel).partials<=regular_scan(left,fuel).positions,True]:
    match fuel:
        case 0:
            return Refl()
        case _:
            match look(left<=slot_limit()):
                case Inl(last):
                    return rewrite(last,linear())
                case Inr(more):
                    prior=each_partial_pays_positions(monus(left,slot_limit()),fuel-1)
                    return rewrite(more,linear(prior))


def stable_scan_completes(left: Nat,fuel: Nat,room: Eq[left+1<=fuel,True]) -> And[
        Eq[regular_scan(left,fuel).left,0],Eq[regular_scan(left,fuel).finals,1]]:
    match fuel:
        case 0:
            return absurd(linear(room))
        case _:
            match look(left<=slot_limit()):
                case Inl(last):
                    return rewrite(last,Both(Refl(),Refl()))
                case Inr(more):
                    split=monus_back(left,slot_limit(),linear(more))
                    shorter: Eq[monus(left,slot_limit())+1<=fuel-1,True]=linear(room,split)
                    return rewrite(more,stable_scan_completes(monus(left,slot_limit()),fuel-1,shorter))


def stable_scan_call_bound(slots: Nat,fuel: Nat,room: Eq[slots+1<=fuel,True]) -> Eq[
        128*(regular_scan(slots,fuel).partials+regular_scan(slots,fuel).finals)<=128+slots,True]:
    closed=stable_scan_completes(slots,fuel,room)
    return linear(closed.left,closed.right,regular_scan_conserves_positions(slots,fuel),
        each_partial_pays_positions(slots,fuel))


def reached_pushes(already: Bool,attempts: Nat) -> Nat:
    match attempts:
        case 0:
            return 0
        case _:
            return (0 if already else 1)+reached_pushes(True,attempts-1)


def marked_flag_never_pushes_again(attempts: Nat) -> Eq[reached_pushes(True,attempts),0]:
    match attempts:
        case 0:
            return Refl()
        case _:
            return linear(marked_flag_never_pushes_again(attempts-1))


def at_most_one_gray_push(already: Bool,attempts: Nat) -> Eq[reached_pushes(already,attempts)<=1,True]:
    match already,attempts:
        case True,_:
            return linear(marked_flag_never_pushes_again(attempts))
        case False,0:
            return Refl()
        case False,_:
            return linear(marked_flag_never_pushes_again(attempts-1))


def each_at_most(values: list[Nat],maximum: Nat) -> Bool:
    match values:
        case []:
            return True
        case [value,*rest]:
            return value<=maximum and each_at_most(rest,maximum)


def bounded_cost_sum(values: list[Nat],maximum: Nat,each: Eq[each_at_most(values,maximum),True]) -> Eq[
        total(values)<=maximum*length(values),True]:
    match values:
        case []:
            return linear()
        case [value,*rest]:
            first=band_left(value<=maximum,each_at_most(rest,maximum),each)
            later=bounded_cost_sum(rest,maximum,band_right(value<=maximum,each_at_most(rest,maximum),each))
            return linear(first,later)


def ordinary_poll_elapsed(budget: Nat,before: Nat,tail: Nat,costs: list[Nat],max_unit: Nat,
        on_time: Eq[before<=budget,True],at_most: Eq[length(costs)<=ordinary_poll_units(),True],
        each: Eq[each_at_most(costs,max_unit),True]) -> Eq[
        stop_work_time(before,total(costs),tail)<=budget+max_unit*32+tail,True]:
    work=le_trans(total(costs),max_unit*length(costs),max_unit*32,
        bounded_cost_sum(costs,max_unit,each),mul_mono_right(max_unit,length(costs),32,at_most))
    return conditional_soft_deadline(budget,before,total(costs),tail,max_unit*32,on_time,work)


def build_slice_cost(rows: list[Nat],admissions: list[Nat],row_cost: Nat,admit_cost: Nat,wait: Nat,
        row_bound: Eq[length(rows)<=build_examine_limit(),True],
        admit_bound: Eq[length(admissions)<=build_return_limit(),True],
        rows_bounded: Eq[each_at_most(rows,row_cost),True],
        admits_bounded: Eq[each_at_most(admissions,admit_cost),True]) -> Eq[
        total(rows)+total(admissions)+wait<=row_cost*513+admit_cost*64+wait,True]:
    rows_cost=le_trans(total(rows),row_cost*length(rows),row_cost*513,
        bounded_cost_sum(rows,row_cost,rows_bounded),mul_mono_right(row_cost,length(rows),513,row_bound))
    admits_cost=le_trans(total(admissions),admit_cost*length(admissions),admit_cost*64,
        bounded_cost_sum(admissions,admit_cost,admits_bounded),mul_mono_right(admit_cost,length(admissions),64,admit_bound))
    return linear(rows_cost,admits_cost)


def finite_complete_young_log(quotient: Nat,small: Eq[quotient+1<=chunk_count_floor(),True]) -> And[
        Eq[young_log_capacity(quotient),130304],Eq[young_log_bytes(quotient),1048576]]:
    # A heap of fewer than 521,216 tracked objects has the fixed megabyte.
    match look(quotient+1<chunk_count_floor()):
        case Inl(below):
            return Both(rewrite(below,Refl()),rewrite(below,Refl()))
        case Inr(at):
            return Both(rewrite(at,linear(small,at)),rewrite(at,linear(small,at)))


def young_log_follows_population(tracked: Nat,quotient: Nat,
        whole: Eq[4*chunk_entries()*quotient<=tracked,True]) -> And[
        Eq[4*young_log_capacity(quotient)<=4*130304+4*chunk_entries()+tracked,True],
        Eq[4*chunk_entries()*young_log_bytes(quotient)<=chunk_bytes()*(4*130304+4*chunk_entries()+tracked),True]]:
    # Never more than the megabyte and a chunk, and about two bytes for each tracked object.
    match look(quotient+1<chunk_count_floor()):
        case Inl(below):
            return Both(rewrite(below,linear()),rewrite(below,linear()))
        case Inr(at):
            return Both(rewrite(at,linear(whole)),rewrite(at,linear(whole)))


def full_log_pays_for_census(tracked: Nat,quotient: Nat,
        rest: Eq[tracked<4*chunk_entries()*(quotient+1),True]) -> Eq[tracked<4*young_log_capacity(quotient),True]:
    # A log at its limit has room for more than a quarter as many hints as objects are tracked:
    # the walk over the heap that follows a full log meets fewer than four tracked objects for each hint.
    match look(quotient+1<chunk_count_floor()):
        case Inl(below):
            return rewrite(below,linear(rest,below))
        case Inr(at):
            return rewrite(at,linear(rest))


def complete_chunk_population(quotient: Nat,used: list[Nat],chunks: Eq[length(used)<=chunk_count_limit(quotient),True],
        bounds: Eq[each_at_most(used,chunk_entries()),True]) -> Eq[total(used)<=young_log_capacity(quotient),True]:
    return le_trans(total(used),chunk_entries()*length(used),young_log_capacity(quotient),
        bounded_cost_sum(used,chunk_entries(),bounds),
        mul_mono_right(chunk_entries(),length(used),chunk_count_limit(quotient),chunks))


def allocated_chunk_stays_below_limit(quotient: Nat,used: Nat,room: Eq[used<chunk_count_limit(quotient),True]) -> Eq[
        used+1<=chunk_count_limit(quotient),True]:
    return linear(room)


def native_block_geometry() -> And[Eq[block_bytes(),16+40*block_nodes()],Eq[pack_bytes(),24+8*pack_items()]]:
    return Both(Refl(),Refl())


def extra_terminal_record_cost(records: Nat) -> Eq[pending_release_payload(records+1),pending_release_payload(records)+16]:
    return linear()


def late_recheck_cost_bound(nodes: Nat,retries: Nat,max_recheck: Nat,finite: Eq[retries<=nodes,True]) -> Eq[
        late_retry_work(retries,max_recheck)<=max_recheck*nodes,True]:
    return mul_mono_right(max_recheck,retries,nodes,finite)

def metered_stop_request_bound(base:Nat,extensions:Nat,requests:Nat,actual:Nat,
        counted:Eq[actual,base+requests],bound:Eq[requests<=3*extensions,True])->Eq[
        actual<=base+3*extensions,True]:
    """Separate stopped requests from ordinary physical slot chunks."""
    return linear(counted,bound)
