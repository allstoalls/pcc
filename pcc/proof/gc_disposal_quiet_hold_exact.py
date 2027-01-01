"""Recover the pre-hold count equation from the actual fresh hold pass.

A unique candidate array raises each selected member's count exactly
once and leaves all other counts alone. In the quiet whole-view path,
where no prior collector hold was set, the exact observed post-hold
equation therefore yields the old equation used by quiet disposal.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,linear,rewrite,suc
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Maybe,Just,Nothing,Both,Inl,Inr,sym,trans,cong
from pcc.proof.arithmetic import nat_eq_true,nat_eq_refl
from pcc.proof.collector_refinement import look
from pcc.proof.collector_batch import at
from pcc.proof.collector_verdict import listed,at_same,at_other,graph
from pcc.proof.collector_hold import raised
from pcc.proof.collector_settle import Once
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import Exact,into,reclaimed
from pcc.proof.heap_safety import Sound
from pcc.proof.collector_dispose import Deal,Retired,after,before,run_of,exact_of
from pcc.proof.collector_safety import Marked
from pcc.proof.collector_progress import seen
from pcc.proof.collector_end_to_end import Prepared
from pcc.proof.collector_quiet_disposal import quiet_disposal


def plus_hold(n:Nat,held:Bool)->Nat:
    return suc(n) if held else n


def raised_once(counts:Fn[Nat,Nat],items:List[Maybe[Nat]],unique:Once(items),v:Nat)->Eq[
        raised(counts,items)(v),plus_hold(counts(v),listed(v,items))]:
    match items:
        case Nil():return Refl()
        case Cons(Nothing(),rest):return raised_once(counts,rest,unique,v)
        case Cons(Just(u),rest):
            match unique:
                case Both(not_again,once):
                    tail=raised_once(at(u,suc(counts(u)),counts),rest,once,v)
                    match look(v==u):
                        case Inl(yes):
                            match nat_eq_true(v,u,yes):
                                case Refl():
                                    answer=trans(tail,trans(cong(lambda b:plus_hold(at(u,suc(counts(u)),counts)(u),b),not_again),
                                        at_same(u,suc(counts(u)),counts,u,nat_eq_refl(u))))
                                    return rewrite(nat_eq_refl(u),answer)
                        case Inr(no):
                            answer=trans(tail,cong(lambda n:plus_hold(n,listed(v,rest)),at_other(u,suc(counts(u)),counts,v,no)))
                            return rewrite(no,answer)


def remove_one_hold(old:Nat,new:Nat,external:Nat,incoming:Nat,held:Bool,
        actual:Eq[new,plus_hold(old,held)],exact:Eq[new,counted(external,incoming,held)])->Eq[
            old,counted(external,incoming,False)]:
    match held:
        case False:return trans(sym(actual),exact)
        case True:return linear(actual,exact)


def old_exact_from_fresh_hold(d:Deal,old:Fn[Nat,Nat],good:Sound[before(d)],once:Once(d.items),
        observed:Pi[Nat,lambda v:Eq[d.counts(v),raised(old,d.items)(v)]])->Exact(
            graph(d.refs,d.items,d.others),d.owners,old,lambda _:False):
    return lambda v:remove_one_hold(old(v),d.counts(v),d.owners(v),into(graph(d.refs,d.items,d.others),v),
        listed(v,d.items),trans(observed(v),raised_once(old,d.items,once,v)),exact_of(before(d),good)(v))


def quiet_from_actual_raised_counts(d:Deal,old_batch:Fn[Nat,Bool],old:Fn[Nat,Nat],old_marks:Fn[Nat,Bool],old_final:Fn[Nat,Bool],
        verdict:Marked[old_batch,graph(d.refs,d.items,d.others),old,lambda _:False,d.rooted,old_final,old_marks],
        selected:Pi[Nat,lambda v:Eq[listed(v,d.items),reclaimed(old_batch,old_marks,v)]],
        same_mark:Pi[Nat,lambda v:Fn[Eq[listed(v,d.items),True],Eq[seen(d.g(v)),old_marks(v)]]],
        observed:Pi[Nat,lambda v:Eq[d.counts(v),raised(old,d.items)(v)]],prep:Prepared[d])->Retired[d.j,d.g,d.items,after(d),run_of(d)]:
    return quiet_disposal(d,old_batch,old,lambda _:False,old_marks,old_final,
        old_exact_from_fresh_hold(d,old,prep.good,prep.once,observed),verdict,selected,same_mark,prep)
