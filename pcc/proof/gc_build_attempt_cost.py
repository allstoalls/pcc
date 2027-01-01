"""Actual build row costs, including unsuccessful initialized attempts."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,linear
from pcc.proof.prelude import Eq,Refl,And,Both
from pcc.proof.gc_build_attempt_cost_source import Row,Attempt,build_units,work


def row_count(rows:list[Row])->Nat:
    match rows:
        case []:return 0
        case [_,*rest]:return row_count(rest)+1


def bit(b:Bool)->Nat:
    return 1 if b else 0


def bit_bound(b:Bool)->Eq[bit(b)<=1,True]:
    match b:
        case True:return Refl()
        case False:return Refl()


def dominated(a:Bool,b:Bool)->Eq[bit(a and b)<=bit(a),True]:
    match a,b:
        case True,True:return Refl()
        case True,False:return Refl()
        case False,True:return Refl()
        case False,False:return Refl()


def scratch_dominated(a:Bool,b:Bool)->Eq[(6 if a and b else 0)<=6*bit(a),True]:
    match a,b:
        case True,True:return Refl()
        case True,False:return Refl()
        case False,True:return Refl()
        case False,False:return Refl()


def admits_dominated(a:Bool,b:Bool,c:Bool)->Eq[bit((a and b) and c)<=bit(a),True]:
    match a,b,c:
        case False,False,False:return Refl()
        case False,False,True:return Refl()
        case False,True,False:return Refl()
        case False,True,True:return Refl()
        case True,False,True:return Refl()
        case True,False,False:return Refl()
        case True,True,True:return Refl()
        case True,True,False:return Refl()


def lock_bound(b:Bool)->Eq[(2 if b else 0)<=2,True]:
    match b:
        case True:return Refl()
        case False:return Refl()


def found_count(rows:list[Row],concurrent:Bool)->Eq[build_units(rows,concurrent).found,row_count(rows)]:
    match rows:
        case []:return Refl()
        case [Attempt(_,_,_,_),*rest]:return linear(found_count(rest,concurrent))


def bounded_rows(rows:list[Row],concurrent:Bool)->And[
        Eq[build_units(rows,concurrent).calls<=build_units(rows,concurrent).found,True],
        And[Eq[build_units(rows,concurrent).allocations<=build_units(rows,concurrent).calls,True],
        And[Eq[build_units(rows,concurrent).scratch<=6*build_units(rows,concurrent).calls,True],
        And[Eq[build_units(rows,concurrent).admits<=build_units(rows,concurrent).calls,True],
            Eq[build_units(rows,concurrent).lock_ops<=2*build_units(rows,concurrent).found,True]]]]]:
    match rows:
        case []:return Both(Refl(),Both(Refl(),Both(Refl(),Both(Refl(),Refl()))))
        case [Attempt(eligible,allocation,initialized,admitted),*rest]:
            called=eligible or not concurrent
            prior=bounded_rows(rest,concurrent)
            return Both(linear(prior.left,bit_bound(called)),
                Both(linear(prior.right.left,dominated(called,allocation)),
                    Both(linear(prior.right.right.left,scratch_dominated(called,initialized)),
                        Both(linear(prior.right.right.right.left,admits_dominated(called,initialized,admitted)),
                             linear(prior.right.right.right.right,lock_bound(concurrent))))))


def build_batch_bound(rows:list[Row],concurrent:Bool,returned:Eq[row_count(rows)<=64,True])->And[
        Eq[work(rows,concurrent)<=72,True],
        And[Eq[build_units(rows,concurrent).calls<=64,True],
        And[Eq[build_units(rows,concurrent).allocations<=64,True],
        And[Eq[build_units(rows,concurrent).scratch<=384,True],Eq[build_units(rows,concurrent).lock_ops<=128,True]]]]]:
    counts=found_count(rows,concurrent)
    bound=bounded_rows(rows,concurrent)
    return Both(linear(counts,returned),Both(linear(counts,returned,bound.left),
        Both(linear(counts,returned,bound.left,bound.right.left),
            Both(linear(counts,returned,bound.left,bound.right.right.left),linear(counts,returned,bound.right.right.right.right)))))
