"""Compose the actual post-finalizer recheck verdict with actual disposal.

Unlike the standalone disposal theorem, this cut does not take Marked as
an independent premise. The actual recheck output flows to the translated
rearm loop and then to late weak clearing and disposal. Rearming preserves
the mark bit for every node. The late weak pass must supply a successful
state transition and mark preservation; its directory and list effects
are not proved here. A missing observed hold bit is conservative; the actual owned hold
must still exist once per member, and
the heap/layout, references/counts/roots and disposal plan must be
witnessed in the same post-callback snapshot. The batch here is the
revalidated node array. Original callback holds dropped from that view
are retained and released by callback_hold_ownership/callback_hold_release.
This direct recheck-to-rearm cut is the completed, stable verdict branch:
late_finalizers proves each additional unlocked callback window and its
fresh recheck, and the monotone closed-mark fallback preserves Marked.
The latter uses the mark traversal contracts and does not assert that the
old recheck memory is the final memory if fallback added marks.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collection import Edge, Member, inside, or_right
from pcc.proof.candidate_revalidation import positive, residual, retain
from pcc.proof.collector_batch import Entries, Recheck, at, flags_after, held_flag, length, turned
from pcc.proof.collector_clear import Lists, Tagged, cut, frees, head_false, rest_false
from pcc.proof.collector_dispose import Deal, Ready, Readies, Retired, after, before, disposes, disposes_batch, doomed, fuel_of, nothing, run_of
from pcc.proof.collector_free import Room
from pcc.proof.collector_ground import Ground, Site, Kept, Keeps, Parted, Apart, node_is_node, touched
from pcc.proof.collector_hold import Goes, Spread, Went, held, over, rearmed, rearms_batch
from pcc.proof.collector_disposal_source import collect_rearm
from pcc.proof.collector_plan import Plan
from pcc.proof.collector_progress import room, seen
from pcc.proof.collector_recheck import Judged, finalizer_ran, recheck_marks, setting
from pcc.proof.collector_source import recheck_batch
from pcc.proof.collector_refinement import Clear, Indexed, Reads, Scratched, chosen, look, step, both_false, true_is_false
from pcc.proof.collector_runtime import Rooted, Roots, effort, is_root
from pcc.proof.collector_safety import Marked, Marks
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_settle import Fewer, Once, Spares, Split
from pcc.proof.collector_verdict import at_other, at_same, graph, listed
from pcc.proof.arithmetic import nat_eq_true, zero_add
from pcc.proof.heap_safety import Sound
from pcc.proof.late_weakref import Late, WeakCells, late_frame, late_program
from pcc.proof.late_weakref_source import late_scan
from pcc.proof.memory import At, Bits, Cell, Count, Done, Flags, Memory, Out, State, bind
from pcc.proof.prelude import Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, Tt, Unit, absurd, cong, monus, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, impossible, nonneg, rewrite, suc


class Prepared[d: Deal](Data):
    pass


@dataclass(frozen=True)
class Prepare[d: Deal](Prepared[d]):
    apart: Parted[d.j.s]
    index: Indexed[d.j.s.w, d.j.s.k]
    kept: Kept[cut(d.j.s, lambda b: lambda o: nothing(b, o)), d.g, d.counts, d.m]
    tags: Tagged[d.j.s, d.j.kind]
    subset: Eq[d.j.s.base.globals(0), State(d.active)]
    lists: Lists[d.j.s, d.owned, lambda v: unmarked(d.g(v)), lambda b: lambda o: nothing(b, o), d.items, d.j.cleared]
    plan: Plan[d.j, d.g, lambda _: False, 0, d.items, d.final]
    dies: Pi[Nat, lambda v: Eq[frees(d.j.s.k, d.active, d.g, d.j.kind, v), d.j.freed(v)]]
    less: Pi[Nat, lambda v: Fn[Eq[d.j.freed(v), True], Eq[doomed(d, v), True]]]
    desk: Pi[Nat, lambda o: Eq[touched(d.j.s, d.j.desk, o), False]]
    bag: Pi[Nat, lambda o: Eq[touched(d.j.s, d.j.bag, o), False]]
    no_desk: Eq[d.j.s.thing(d.j.desk), False]
    no_bag: Eq[d.j.s.thing(d.j.bag), False]
    two: Eq[d.j.desk == d.j.bag, False]
    room: Room(d.j.desk, d.j.start, length(d.items), d.j.s.base)
    space: Room(d.j.bag, 0, length(d.items), d.j.s.base)
    good: Sound[before(d)]
    split: Split(d.refs, d.owned, d.j.bases)
    fewer: Fewer(d.j.bases, d.refs)
    spares: Spares(d.j.bases, d.j.freed)
    none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, d.items), d.others, v), 0]]
    once: Once(d.items)


def positive_more(n: Nat,internal: Nat,p: Eq[positive(monus(n,internal)),True]) -> Eq[
        positive(monus(suc(n),internal)),True]:
    match internal:
        case 0:
            return Refl()
        case _:
            match n:
                case 0:
                    return impossible(p)
                case _:
                    return positive_more(n-1,internal-1,p)


def undiscounted(total: Nat,internal: Nat,p: Eq[positive(residual(total,internal,True)),True]) -> Eq[
        positive(residual(total,internal,False)),True]:
    match total:
        case 0:
            return p
        case _:
            return positive_more(total-1,internal,p)


def conservative_seed(total: Nat,internal: Nat,observed: Bool,root: Bool,final: Bool,
        seed: Eq[retain(True,total,internal,True,root,final),True]) -> Eq[
        retain(True,total,internal,observed,root,final),True]:
    match observed,root:
        case True,_:
            return seed
        case False,True:
            return Refl()
        case False,False:
            match look(positive(residual(total,internal,True))):
                case Inl(yes):
                    return rewrite(undiscounted(total,internal,yes),Refl())
                case Inr(no):
                    same: Eq[retain(True,total,internal,True,False,final),total==0 and not final] = rewrite(no,Refl())
                    return or_right(positive(residual(total,internal,False)),total==0 and not final,trans(sym(same),seed))


def observed_seed(d: Deal,held: Fn[Nat,Bool],v: Nat,here: Eq[listed(v,d.items),True],
        seed: Eq[retain(listed(v,d.items),d.counts(v),
            inside(lambda u:listed(u,d.items),graph(d.refs,d.items,d.others),v),
            listed(v,d.items),d.rooted(v),d.finalized(v)),True]) -> Eq[
        retain(listed(v,d.items),d.counts(v),inside(lambda u:listed(u,d.items),graph(d.refs,d.items,d.others),v),
            held(v),d.rooted(v),d.finalized(v)),True]:
    internal=inside(lambda u:listed(u,d.items),graph(d.refs,d.items,d.others),v)
    full=subst(lambda b:Eq[retain(b,d.counts(v),internal,b,d.rooted(v),d.finalized(v)),True],here,seed)
    return subst(lambda b:Eq[retain(b,d.counts(v),internal,held(v),d.rooted(v),d.finalized(v)),True],sym(here),
        conservative_seed(d.counts(v),internal,held(v),d.rooted(v),d.finalized(v),full))


def rebase_hold(d: Deal, held: Fn[Nat,Bool], good: Marked[
        lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
        d.rooted,d.finalized,lambda v:seen(d.g(v))]) -> Marked[
        lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,lambda v:listed(v,d.items),
        d.rooted,d.finalized,lambda v:seen(d.g(v))]:
    """A lost hold bit may retain extra objects; it cannot create a dead seed."""
    match good:
        case Marks(seeds, spreads):
            return Marks(lambda v:lambda here:lambda seed:seeds(v)(here)(observed_seed(d,held,v,here,seed)),
                spreads)


def complete_ready(d: Deal, prepare: Prepared[d], done: Marked[
        lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,lambda v:listed(v,d.items),
        d.rooted,d.finalized,lambda v:seen(d.g(v))]) -> Ready[d]:
    return Readies(prepare.apart,prepare.index,prepare.kept,prepare.tags,prepare.subset,
        prepare.lists,prepare.plan,prepare.dies,prepare.less,prepare.desk,prepare.bag,
        prepare.no_desk,prepare.no_bag,prepare.two,prepare.room,prepare.space,prepare.good,
        prepare.split,prepare.fewer,prepare.spares,prepare.none,prepare.once,done)


def subsequent(d: Deal,m: Memory) -> Out[Unit]:
    return disposes(fuel_of(d),d.j.s.w,m,nonneg(length(d.items)),At(d.j.desk,d.j.start),At(d.j.bag,0))


def empty_or(a: Bool) -> Eq[a,a or False]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def always_or(a: Bool) -> Eq[True,a or True]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def or_assoc(a: Bool,b: Bool,c: Bool) -> Eq[(a or b) or c,a or (b or c)]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def set_hold(f: Flags) -> Eq[held_flag(held(f)),True]:
    match f:
        case Bits(_,_,_,_,_,True,_):
            return Refl()
        case Bits(_,_,_,_,_,False,_):
            return Refl()


def hold_update(g: Fn[Nat,Flags],u: Nat,v: Nat) -> Eq[
        held_flag(at(u,held(g(u)),g)(v)),held_flag(g(v)) or v==u]:
    match look(v==u):
        case Inl(same):
            return trans(cong(lambda f:held_flag(f),at_same(u,held(g(u)),g,v,same)),trans(
                set_hold(g(u)),rewrite(same,always_or(held_flag(g(v))))))
        case Inr(other):
            return trans(cong(lambda f:held_flag(f),at_other(u,held(g(u)),g,v,other)),
                rewrite(other,empty_or(held_flag(g(v)))))


def holds_exact(g: Fn[Nat,Flags],items: List[Maybe[Nat]],v: Nat) -> Eq[
        held_flag(over(lambda f:held(f),g,items)(v)),held_flag(g(v)) or listed(v,items)]:
    match items:
        case Nil():
            return empty_or(held_flag(g(v)))
        case Cons(Nothing(),rest):
            return holds_exact(g,rest,v)
        case Cons(Just(u),rest):
            return trans(holds_exact(at(u,held(g(u)),g),rest,v),trans(
                cong(lambda b:b or listed(v,rest),hold_update(g,u,v)),
                or_assoc(held_flag(g(v)),v==u,listed(v,rest))))


def held_is_batch(g: Fn[Nat,Flags],items: List[Maybe[Nat]],v: Nat,
        clean: Eq[held_flag(g(v)),False]) -> Eq[
        held_flag(over(lambda f:held(f),g,items)(v)),listed(v,items)]:
    return trans(holds_exact(g,items,v),rewrite(clean,Refl()))


def rearm_preserves(f: Flags) -> Eq[seen(rearmed(f)),seen(f)]:
    match f:
        case Bits(True,_,_,_,_,_,_):
            return Refl()
        case Bits(False,_,_,_,_,_,_):
            return Refl()


def update_preserves(g: Fn[Nat,Flags],u: Nat,v: Nat) -> Eq[
        seen(at(u,rearmed(g(u)),g)(v)),seen(g(v))]:
    match look(v==u):
        case Inl(same):
            return trans(cong(lambda f:seen(f),at_same(u,rearmed(g(u)),g,v,same)),trans(
                rearm_preserves(g(u)),cong(lambda q:seen(g(q)),sym(nat_eq_true(v,u,same)))))
        case Inr(other):
            return cong(lambda f:seen(f),at_other(u,rearmed(g(u)),g,v,other))


def rearm_roster(g: Fn[Nat,Flags],items: List[Maybe[Nat]],v: Nat) -> Eq[
        seen(over(lambda f:rearmed(f),g,items)(v)),seen(g(v))]:
    match items:
        case Nil():
            return Refl()
        case Cons(Nothing(),rest):
            return rearm_roster(g,rest,v)
        case Cons(Just(u),rest):
            return trans(rearm_roster(at(u,rearmed(g(u)),g),rest,v),update_preserves(g,u,v))


def transport_marks(d: Deal, held: Fn[Nat,Bool],g: Fn[Nat,Flags],good: Marked[
        lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
        d.rooted,d.finalized,lambda v:seen(g(v))],
        same: Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[seen(g(v)),seen(d.g(v))]]]) -> Marked[
        lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,held,
        d.rooted,d.finalized,lambda v:seen(d.g(v))]:
    match good:
        case Marks(seeds,spreads):
            return Marks(lambda v:lambda here:lambda seed:trans(sym(same(v)(here)),seeds(v)(here)(seed)),
                lambda u:lambda v:lambda e:lambda a:lambda b:lambda lit:trans(sym(same(v)(b)),
                    spreads(u)(v)(e)(a)(b)(trans(same(u)(a),lit))))


def rearm_site(d: Deal,base: Memory) -> Ground:
    """This phase preserves its current memory; no slot is required already cleared."""
    return Site(d.j.s.w,d.j.s.k,d.j.s.thing,lambda b:lambda o:False,base)


def rearm_apart(d: Deal,base: Memory,apart: Parted[d.j.s]) -> Parted[rearm_site(d,base)]:
    match apart:
        case Apart(index,things,nodes,_,_):
            return Apart(index,things,nodes,lambda b:lambda o:lambda no:absurd(true_is_false(False,no,Refl())),
                lambda b:lambda o:lambda no:absurd(true_is_false(False,no,Refl())))


def rearm_desk(d: Deal,base: Memory,o: Nat,untouched: Eq[touched(d.j.s,d.j.desk,o),False]) -> Eq[touched(rearm_site(d,base),d.j.desk,o),False]:
    a=d.j.s.k.is_node(d.j.desk) and o==16
    b=d.j.s.thing(d.j.desk) and o==0
    c=d.j.s.spot(d.j.desk)(o)
    return both_false(a,b or False,head_false(a,b or c,untouched),
        both_false(b,False,head_false(b,c,rest_false(a,b or c,untouched)),Refl()))


def rearm_initial_memory(d: Deal,m: Memory,g: Fn[Nat,Flags],
        states:Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Eq[m.heap(d.j.s.k.node(v))(16),State(g(v))]]],
        counted:Pi[Nat,lambda v:Fn[Eq[d.j.s.thing(v),True],Eq[m.heap(v)(0),Count(nonneg(d.counts(v)))]]]) -> Kept[rearm_site(d,m),g,d.counts,m]:
    return Keeps(states,counted,lambda b:lambda o:lambda _:Refl(),lambda _:Refl(),
        Refl(),lambda b:lambda o:lambda no:absurd(true_is_false(False,no,Refl())))


def actual_rearm(d: Deal, g: Fn[Nat,Flags], m: Memory, apart: Parted[d.j.s],
        desk: Pi[Nat,lambda o:Eq[touched(d.j.s,d.j.desk,o),False]],
        cells: Spread[rearm_site(d,m),d.j.desk,d.j.start,0,d.items],
        kept: Kept[rearm_site(d,m),g,d.counts,m]) -> Went[
        rearm_site(d,m),over(lambda f:rearmed(f),g,d.items),d.counts,
        collect_rearm(fuel_of(d),d.j.s.w,m,nonneg(length(d.items)),At(d.j.desk,d.j.start))]:
    match rearms_batch(rearm_site(d,m),g,d.counts,m,d.j.desk,d.j.start,0,length(d.items),
        d.items,d.spare,rearm_apart(d,m,apart),lambda o:rearm_desk(d,m,o,desk(o)),cells,kept,sym(zero_add(length(d.items)))):
        case Goes(next,ended,kept_):
            return Goes(next,step(ended,Refl()),kept_)


def rearm_then_late(d: Deal,m: Memory,late: Fn[Memory,Out[Unit]]) -> Out[Unit]:
    return bind(collect_rearm(fuel_of(d),d.j.s.w,m,nonneg(length(d.items)),
        At(d.j.desk,d.j.start)),lambda next:lambda _:late(next))


def flag_word(a: Flags,b: Flags,same: Eq[State(a),State(b)]) -> Eq[a,b]:
    match same:
        case Refl():
            return Refl()


def marks_from_late_frame(d: Deal,base: Memory,g: Fn[Nat,Flags],m: Memory,
        prior: Kept[rearm_site(d,base),g,d.counts,m],prep: Prepared[d],
        frame: Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],
            Eq[d.m.heap(d.j.s.k.node(v))(16),m.heap(d.j.s.k.node(v))(16)]]],
        tracked: Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],
        v: Nat,here: Eq[listed(v,d.items),True]) -> Eq[seen(d.g(v)),seen(g(v))]:
    live=tracked(v)(here)
    return cong(lambda f:seen(f),flag_word(d.g(v),g(v),trans(
        sym(prep.kept.states(v)(live)),trans(frame(v)(live),prior.states(v)(live)))))


def node_word(m: Memory,b: Nat) -> Cell:
    return m.heap(b)(16)


def actual_recheck(d: Deal,fuel: Nat,initial: Memory) -> Out[Unit]:
    return recheck_batch(fuel,d.j.s.w,initial,At(d.j.desk,d.j.start),nonneg(length(d.items)))


def rechecked_disposal(d: Deal, fuel: Nat, initial: Memory, held: Fn[Nat,Bool], base: Fn[Nat,Flags],
        verdict: Judged[
            d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        rearm: Went[rearm_site(d,verdict.after),over(lambda f:rearmed(f),verdict.g,d.items),d.counts,
            collect_rearm(fuel_of(d),d.j.s.w,verdict.after,nonneg(length(d.items)),At(d.j.desk,d.j.start))],
        rows: list[Nat],hit: Fn[Nat,Bool],aux: Fn[Memory,Out[Unit]],
        late: Late[d.j.s.k,rearm.after,late_program(rearm.after,rows,hit,aux)],
        same_memory: Eq[late.after,d.m],
        tracked: Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]],
        prep: Prepared[d]) -> Retired[
        d.j,d.g,d.items,after(d),bind(actual_recheck(d,fuel,initial),lambda m:lambda _:bind(rearm_then_late(d,m,lambda next:late_program(next,rows,hit,aux)),
            lambda next:lambda _:subsequent(d,next)))]:
    late_frame_: Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],
        Eq[d.m.heap(d.j.s.k.node(v))(16),rearm.after.heap(d.j.s.k.node(v))(16)]]] = (
        lambda v:lambda live:trans(cong(lambda m:node_word(m,d.j.s.k.node(v)),sym(same_memory)),
            late.nodes(d.j.s.k.node(v))(16)(node_is_node(prep.index,v,live))))
    marks=transport_marks(d,held,verdict.g,verdict.done,lambda v:lambda here:sym(trans(
        marks_from_late_frame(d,verdict.after,over(lambda f:rearmed(f),verdict.g,d.items),rearm.after,rearm.kept,
            prep,late_frame_,tracked,v,here),rearm_roster(verdict.g,d.items,v))))
    result=disposes_batch(d,complete_ready(d,prep,rebase_hold(d,held,marks)))
    through_rearm: Eq[rearm_then_late(d,verdict.after,lambda next:late_program(next,rows,hit,aux)),Done(d.m,Tt())]=trans(
        cong(lambda o:bind(o,lambda m:lambda _:late_program(m,rows,hit,aux)),rearm.ended),
        trans(late.ended,cong(lambda m:Done(m,Tt()),same_memory)))
    ending: Eq[bind(actual_recheck(d,fuel,initial),lambda m:lambda _:bind(rearm_then_late(d,m,lambda next:late_program(next,rows,hit,aux)),
        lambda next:lambda _:subsequent(d,next))),run_of(d)] = trans(
        cong(lambda o:bind(o,lambda m:lambda _:bind(rearm_then_late(d,m,lambda next:late_program(next,rows,hit,aux)),
            lambda next:lambda _:subsequent(d,next))),verdict.ended),
        cong(lambda o:bind(o,lambda m:lambda _:subsequent(d,m)),through_rearm))
    return subst(lambda o:Retired[d.j,d.g,d.items,after(d),o],sym(ending),result)

def rearm_result(d: Deal,g: Fn[Nat,Flags],m: Memory,prep: Prepared[d],
        cells: Spread[rearm_site(d,m),d.j.desk,d.j.start,0,d.items],
        kept: Kept[rearm_site(d,m),g,d.counts,m]) -> Memory:
    return actual_rearm(d,g,m,prep.apart,prep.desk,cells,kept).after


def after_callbacks(d: Deal,fuel: Nat,initial: Memory,held: Fn[Nat,Bool],base: Fn[Nat,Flags],
        verdict: Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
            d.counts,held,d.rooted,d.finalized,base,actual_recheck(d,fuel,initial)],
        prep: Prepared[d],cells: Spread[rearm_site(d,verdict.after),d.j.desk,d.j.start,0,d.items],
        kept: Kept[rearm_site(d,verdict.after),verdict.g,d.counts,verdict.after],
        rows: list[Nat],hit: Fn[Nat,Bool],weak: WeakCells[d.j.s.k,rows],
        aux: Fn[Memory,Out[Unit]],
        auxiliary_ends: Eq[aux(late_scan(rearm_result(d,verdict.g,verdict.after,prep,cells,kept),rows,hit)),Done(d.m,Tt())],
        auxiliary_frame: Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],
            Eq[d.m.heap(b)(o),late_scan(rearm_result(d,verdict.g,verdict.after,prep,cells,kept),rows,hit).heap(b)(o)]]]],
        tracked: Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]]) -> Retired[
        d.j,d.g,d.items,after(d),bind(actual_recheck(d,fuel,initial),lambda m:lambda _:bind(
            rearm_then_late(d,m,lambda next:late_program(next,rows,hit,aux)),lambda next:lambda _:subsequent(d,next))) ]:
    rearm=actual_rearm(d,verdict.g,verdict.after,prep.apart,prep.desk,cells,kept)
    late=late_frame(d.j.s.k,rearm.after,rows,hit,weak,aux,d.m,auxiliary_ends,auxiliary_frame)
    return rechecked_disposal(d,fuel,initial,held,base,verdict,rearm,rows,hit,aux,late,Refl(),tracked,prep)

class RecheckInput[d: Deal,initial: Memory,flags: Fn[Nat,Flags],own: Fn[Nat,Flags],roots: Roots,
        left: Fn[Nat,Int],every: List[Nat]](Data):
    pass


@dataclass(frozen=True)
class RecheckSnapshot[d: Deal,initial: Memory,flags: Fn[Nat,Flags],own: Fn[Nat,Flags],roots: Roots,
        left: Fn[Nat,Int],every: List[Nat]](RecheckInput[d,initial,flags,own,roots,left,every]):
    index: Indexed[d.j.s.w,d.j.s.k]
    entries: Entries[d.j.s.w,d.j.s.k,initial,d.refs,d.counts,d.j.desk,d.j.start,0,d.items]
    scratch: Scratched[d.j.s.k,d.active,flags,initial,left]
    apart: Eq[d.j.s.k.is_node(d.j.desk),False]
    none: Pi[Nat,lambda v:Eq[inside(lambda u:listed(u,d.items),d.others,v),0]]
    reads: Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],
        Reads[d.j.s.k,initial,d.j.s.w.slots_of(At(v,0)),d.refs(v)]]]
    members: Pi[Nat,lambda v:Fn[Eq[d.j.s.k.tracked(v),True],Member[v,every]]]
    clear: Clear(d.j.s.k,initial)
    top: Eq[d.j.s.k.limit,initial.next]
    tracked: Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[d.j.s.k.tracked(v),True]]]
    selected: Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[chosen(d.active,turned(Recheck(),flags(v))),True]]]
    rooted: Rooted[setting(Recheck(),d.j.s.w,d.j.s.k,initial,d.refs,d.counts,flags,d.active,left,every,d.items),
        initial,own,roots]
    enough: Eq[room(d.j.s.k,d.active,flags_after(Recheck(),flags,d.items),every)
        +(length(d.items)+effort(roots))<fuel_of(d),True]
    roots_same: Eq[lambda v:is_root(roots,own,v),d.rooted]
    final_same: Eq[lambda v:finalizer_ran(flags(v)),d.finalized]


def source_recheck(d: Deal,initial: Memory,flags: Fn[Nat,Flags],own: Fn[Nat,Flags],roots: Roots,
        left: Fn[Nat,Int],every: List[Nat],snapshot: RecheckInput[d,initial,flags,own,roots,left,every]) -> Judged[
        d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),d.counts,
        lambda v:held_flag(flags(v)),d.rooted,d.finalized,lambda v:turned(Recheck(),flags(v)),
        actual_recheck(d,fuel_of(d),initial)]:
    actual=recheck_marks(fuel_of(d),d.j.s.w,d.j.s.k,initial,d.refs,d.counts,flags,d.active,left,every,
        d.others,d.j.desk,d.j.start,d.items,d.spare,own,roots,snapshot.index,snapshot.entries,snapshot.scratch,
        snapshot.apart,snapshot.none,snapshot.reads,snapshot.members,snapshot.clear,snapshot.top,snapshot.tracked,
        snapshot.selected,snapshot.rooted,Refl(),snapshot.enough)
    rooted=subst(lambda root:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
        d.counts,lambda v:held_flag(flags(v)),root,lambda v:finalizer_ran(flags(v)),lambda v:turned(Recheck(),flags(v)),
        actual_recheck(d,fuel_of(d),initial)],snapshot.roots_same,actual)
    return subst(lambda final:Judged[d.j.s.k,initial,lambda v:listed(v,d.items),graph(d.refs,d.items,d.others),
        d.counts,lambda v:held_flag(flags(v)),d.rooted,final,lambda v:turned(Recheck(),flags(v)),
        actual_recheck(d,fuel_of(d),initial)],snapshot.final_same,rooted)


def after_source_rearm(d: Deal,initial: Memory,flags: Fn[Nat,Flags],own: Fn[Nat,Flags],roots: Roots,
        left: Fn[Nat,Int],every: List[Nat],snapshot: RecheckInput[d,initial,flags,own,roots,left,every],
        prep: Prepared[d],cells: Spread[rearm_site(d,source_recheck(d,initial,flags,own,roots,left,every,snapshot).after),d.j.desk,d.j.start,0,d.items],
        kept: Kept[rearm_site(d,source_recheck(d,initial,flags,own,roots,left,every,snapshot).after),source_recheck(d,initial,flags,own,roots,left,every,snapshot).g,d.counts,
            source_recheck(d,initial,flags,own,roots,left,every,snapshot).after]) -> Memory:
    verdict=source_recheck(d,initial,flags,own,roots,left,every,snapshot)
    return rearm_result(d,verdict.g,verdict.after,prep,cells,kept)


def collect_rechecked(d: Deal,initial: Memory,flags: Fn[Nat,Flags],own: Fn[Nat,Flags],roots: Roots,
        left: Fn[Nat,Int],every: List[Nat],snapshot: RecheckInput[d,initial,flags,own,roots,left,every],
        prep: Prepared[d],cells: Spread[rearm_site(d,source_recheck(d,initial,flags,own,roots,left,every,snapshot).after),d.j.desk,d.j.start,0,d.items],
        kept: Kept[rearm_site(d,source_recheck(d,initial,flags,own,roots,left,every,snapshot).after),source_recheck(d,initial,flags,own,roots,left,every,snapshot).g,d.counts,
            source_recheck(d,initial,flags,own,roots,left,every,snapshot).after],
        rows: list[Nat],hit: Fn[Nat,Bool],weak: WeakCells[d.j.s.k,rows],aux: Fn[Memory,Out[Unit]],
        auxiliary_ends: Eq[aux(late_scan(
            after_source_rearm(d,initial,flags,own,roots,left,every,snapshot,prep,cells,kept),rows,hit)),Done(d.m,Tt())],
        auxiliary_frame: Pi[Nat,lambda b:Pi[Nat,lambda o:Fn[Eq[d.j.s.k.is_node(b),True],
            Eq[d.m.heap(b)(o),late_scan(
                after_source_rearm(d,initial,flags,own,roots,left,every,snapshot,prep,cells,kept),rows,hit).heap(b)(o)]]]],
        ) -> Retired[
        d.j,d.g,d.items,after(d),bind(actual_recheck(d,fuel_of(d),initial),lambda m:lambda _:bind(
            rearm_then_late(d,m,lambda next:late_program(next,rows,hit,aux)),lambda next:lambda _:subsequent(d,next))) ]:
    return after_callbacks(d,fuel_of(d),initial,lambda v:held_flag(flags(v)),lambda v:turned(Recheck(),flags(v)),
        source_recheck(d,initial,flags,own,roots,left,every,snapshot),prep,cells,kept,rows,hit,weak,
        aux,auxiliary_ends,auxiliary_frame,snapshot.tracked)
