"""A quiet collection needs no recheck when the selected isolate is exact.

The whole verdict has no roots, owners or incoming references from outside
its reclaimed isolate. The unchanged strong graph and exact post-hold
counts therefore prove the held disposal batch has no seed. This connects
the whole verdict to the same disposal theorem used by the callback path.
Actual selection, the hold memory effects, quiet weak processing and graph
identity across that phase remain source-bound premises.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_right, nat_eq_true, not_true
from pcc.proof.candidate_revalidation import counted, exact_residue, retain
from pcc.proof.collection import Edge, Exact, First, Later, Member, Ref, inside, kept, outside, reclaimed, regroup
from pcc.proof.collector_dispose import Deal, Retired, after, before, disposes_batch, exact_of, run_of
from pcc.proof.collector_batch import Whole, held_flag, turned
from pcc.proof.collector_disposal_source import collect_select_loop2
from pcc.proof.collector_recheck import Judged, finalizer_ran
from pcc.proof.collector_select import Picked, picked
from pcc.proof.collector_selection import among, selected_are_reclaimed, tests
from pcc.proof.collector_source import recompute_reachability
from pcc.proof.memory import At, Flags, Memory, Ptr
from pcc.proof.collector_end_to_end import Prepared, complete_ready
from pcc.proof.collector_progress import seen
from pcc.proof.collector_refinement import and_false, look, no_flags, true_is_false
from pcc.proof.collector_safety import Marked, Marks, closed, unowned, unrooted
from pcc.proof.collector_verdict import graph, listed
from pcc.proof.prelude import Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Refl, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, rewrite, linear, nonneg


def no_incoming(batch: Fn[Nat,Bool],edges: List[Edge],v: Nat,
        closure: Pi[Nat,lambda u:Fn[Member[Ref(u,v),edges],Eq[batch(u),True]]]) -> Eq[outside(batch,edges,v),0]:
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(u,t),rest):
            tail=no_incoming(batch,rest,v,lambda q:lambda edge:closure(q)(Later(edge)))
            match look(t==v):
                case Inl(same):
                    member: Member[Ref(u,v),edges]=subst(lambda target:Member[Ref(u,target),edges],
                        nat_eq_true(t,v,same),First())
                    return rewrite(closure(u)(member),tail)
                case Inr(other):
                    return rewrite(other,rewrite(and_false(not batch(u)),tail))


def held_without_seed(n: Nat,f: Bool) -> Eq[retain(True,counted(0,n,True),n,True,False,f),False]:
    return rewrite(exact_residue(0,n,True),Refl())


def quiet_no_seed(d: Deal,old_batch: Fn[Nat,Bool],old_counts: Fn[Nat,Nat],
        old_held: Fn[Nat,Bool],old_marks: Fn[Nat,Bool],old_final: Fn[Nat,Bool],
        old_exact: Exact(graph(d.refs,d.items,d.others),d.owners,old_counts,old_held),
        verdict: Marked[old_batch,graph(d.refs,d.items,d.others),old_counts,old_held,d.rooted,old_final,old_marks],
        selected: Pi[Nat,lambda v:Eq[listed(v,d.items),reclaimed(old_batch,old_marks,v)]],
        prep: Prepared[d],v: Nat,here: Eq[listed(v,d.items),True]) -> Eq[
        kept(lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,
            lambda q:listed(q,d.items),d.rooted,d.finalized,v),False]:
    gone=trans(sym(selected(v)),here)
    owner_zero=unowned(old_batch,graph(d.refs,d.items,d.others),d.owners,old_counts,old_held,
        d.rooted,old_final,old_marks,old_exact,verdict,v,gone)
    root_zero=unrooted(old_batch,graph(d.refs,d.items,d.others),old_counts,old_held,
        d.rooted,old_final,old_marks,verdict,v,gone)
    outside_zero=no_incoming(lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),v,
        lambda u:lambda edge:trans(selected(u),closed(old_batch,graph(d.refs,d.items,d.others),d.owners,
            old_counts,old_held,d.rooted,old_final,old_marks,old_exact,verdict,u,v,edge,gone)))
    internal=inside(lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),v)
    grouped=trans(exact_of(before(d),prep.good)(v),
        regroup(lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.owners(v),listed(v,d.items),v))
    empty: Eq[d.owners(v)+outside(lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),v),0] = linear(owner_zero,outside_zero)
    count: Eq[d.counts(v),counted(0,internal,True)]=trans(grouped,rewrite(empty,rewrite(here,Refl())))
    return rewrite(here,rewrite(root_zero,rewrite(count,held_without_seed(internal,d.finalized(v)))))


def quiet_marked(d: Deal,old_batch: Fn[Nat,Bool],old_counts: Fn[Nat,Nat],
        old_held: Fn[Nat,Bool],old_marks: Fn[Nat,Bool],old_final: Fn[Nat,Bool],
        old_exact: Exact(graph(d.refs,d.items,d.others),d.owners,old_counts,old_held),
        verdict: Marked[old_batch,graph(d.refs,d.items,d.others),old_counts,old_held,d.rooted,old_final,old_marks],
        selected: Pi[Nat,lambda v:Eq[listed(v,d.items),reclaimed(old_batch,old_marks,v)]],
        same_mark: Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[seen(d.g(v)),old_marks(v)]]],
        prep: Prepared[d]) -> Marked[
        lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,
        lambda q:listed(q,d.items),d.rooted,d.finalized,lambda q:seen(d.g(q))]:
    return Marks(lambda v:lambda here:lambda seed:absurd(true_is_false(
        kept(lambda q:listed(q,d.items),graph(d.refs,d.items,d.others),d.counts,
            lambda q:listed(q,d.items),d.rooted,d.finalized,v),seed,
        quiet_no_seed(d,old_batch,old_counts,old_held,old_marks,old_final,old_exact,verdict,selected,prep,v,here))),
        lambda u:lambda v:lambda edge:lambda a:lambda b:lambda lit:absurd(true_is_false(seen(d.g(u)),lit,
            trans(same_mark(u)(a),not_true(old_marks(u),band_right(old_batch(u),not old_marks(u),trans(sym(selected(u)),a)))))))


def quiet_disposal(d: Deal,old_batch: Fn[Nat,Bool],old_counts: Fn[Nat,Nat],
        old_held: Fn[Nat,Bool],old_marks: Fn[Nat,Bool],old_final: Fn[Nat,Bool],
        old_exact: Exact(graph(d.refs,d.items,d.others),d.owners,old_counts,old_held),
        verdict: Marked[old_batch,graph(d.refs,d.items,d.others),old_counts,old_held,d.rooted,old_final,old_marks],
        selected: Pi[Nat,lambda v:Eq[listed(v,d.items),reclaimed(old_batch,old_marks,v)]],
        same_mark: Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[seen(d.g(v)),old_marks(v)]]],
        prep: Prepared[d]) -> Retired[d.j,d.g,d.items,after(d),run_of(d)]:
    return disposes_batch(d,complete_ready(d,prep,
        quiet_marked(d,old_batch,old_counts,old_held,old_marks,old_final,old_exact,verdict,selected,same_mark,prep)))

def quiet_items(us: List[Nat]) -> List[Maybe[Nat]]:
    match us:
        case Nil():
            return Nil()
        case Cons(u,rest):
            return Cons(Just(u),quiet_items(rest))


def quiet_members(us: List[Nat],v: Nat) -> Eq[listed(v,quiet_items(us)),among(v,us)]:
    match us:
        case Nil():
            return Refl()
        case Cons(u,rest):
            return cong(lambda b:v==u or b,quiet_members(rest,v))


def quiet_source(d: Deal,initial: Memory,fuel: Nat,head: Ptr,select_fuel: Nat,
        flags: Fn[Nat,Flags],old_counts: Fn[Nat,Nat],all_items: List[Maybe[Nat]],
        verdict: Judged[d.j.s.k,initial,lambda v:listed(v,all_items),graph(d.refs,d.items,d.others),
            old_counts,lambda v:held_flag(flags(v)),d.rooted,lambda v:finalizer_ran(flags(v)),
            lambda v:turned(Whole(),flags(v)),recompute_reachability(fuel,d.j.s.w,initial)],
        chosen: Picked[d.j.s.k,verdict.after,d.j.desk,d.j.start,0,
            picked(tests(Whole()),verdict.g,old_counts,all_items),
            collect_select_loop2(select_fuel,d.j.s.w,verdict.after,At(d.j.desk,d.j.start),nonneg(0),head)],
        same_items: Eq[d.items,quiet_items(picked(tests(Whole()),verdict.g,old_counts,all_items))],
        calm: Pi[Nat,lambda v:Fn[Eq[listed(v,all_items),True],Eq[turned(Whole(),flags(v)),no_flags()]]],
        old_exact: Exact(graph(d.refs,d.items,d.others),d.owners,old_counts,lambda v:held_flag(flags(v))),
        same_mark: Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[seen(d.g(v)),seen(verdict.g(v))]]],
        prep: Prepared[d]) -> Retired[d.j,d.g,d.items,after(d),run_of(d)]:
    """Selection is the actual source's completed fresh array.

    In the quiet branch the flag/hold/weak-target operations do not admit
    mutators. The selected array identities and strong graph must survive
    those operations, and the exact hold counts belong to Prepared.
    """
    return quiet_disposal(d,lambda v:listed(v,all_items),old_counts,lambda v:held_flag(flags(v)),
        lambda v:seen(verdict.g(v)),lambda v:finalizer_ran(flags(v)),old_exact,verdict.done,
        lambda v:trans(cong(lambda items:listed(v,items),same_items),trans(
            quiet_members(picked(tests(Whole()),verdict.g,old_counts,all_items),v),
            selected_are_reclaimed(Whole(),flags,verdict.g,old_counts,all_items,
                graph(d.refs,d.items,d.others),lambda q:held_flag(flags(q)),d.rooted,calm,verdict.words,verdict.done,v))),
        same_mark,prep)
