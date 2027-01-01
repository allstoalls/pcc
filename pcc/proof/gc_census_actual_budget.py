"""The nested ordinary census's actual examined and returned bounds."""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,linear,rewrite,impossible
from pcc.proof.prelude import Eq,Refl,And,Both,Inl,Inr,trans,sym,cong
from pcc.proof.collector_refinement import look,and_left_false,and_false
from pcc.proof.arithmetic import both
from pcc.proof.gc_census_actual_budget_source import Census,Counts,cells,table


def cell_bounds(row:list[Bool],examined:Nat,found:Nat,budget:Nat,capacity:Nat,
        paid:Eq[examined<=budget,True],room:Eq[found<=capacity,True])->And[
            Eq[cells(row,examined,found,budget,capacity).examined<=budget,True],
            Eq[cells(row,examined,found,budget,capacity).found<=capacity,True]]:
    match look(examined<budget),look(found<capacity):
        case Inl(work),Inl(space):
            match row:
                case []:return rewrite(both(work,space),Both(paid,room))
                case [first,*rest]:
                    match first:
                        case True:return rewrite(both(work,space),cell_bounds(rest,examined+1,found+1,budget,capacity,linear(work),linear(space)))
                        case False:return rewrite(both(work,space),cell_bounds(rest,examined+1,found,budget,capacity,linear(work),room))
        case Inr(stop),_:return rewrite(stop,Both(paid,room))
        case Inl(work),Inr(full):return rewrite(work,rewrite(full,Both(paid,room)))


def nonempty(row:list[Bool])->Bool:
    match row:
        case []:return False
        case [_,*rest]:return True


def has_remaining(c:Census)->Bool:
    return nonempty(c.remaining)


def can_continue(c:Census,budget:Nat,capacity:Nat)->Bool:
    return c.examined<budget and c.found<capacity


def stopped_with_cells(row:list[Bool],examined:Nat,found:Nat,budget:Nat,capacity:Nat,
        unfinished:Eq[nonempty(cells(row,examined,found,budget,capacity).remaining),True])->Eq[
            cells(row,examined,found,budget,capacity).examined<budget and
            cells(row,examined,found,budget,capacity).found<capacity,False]:
    match look(examined<budget),look(found<capacity):
        case Inr(stop),_:
            guard=and_left_false(examined<budget,found<capacity,stop)
            same:Eq[cells(row,examined,found,budget,capacity),Counts(examined,found,row)]=rewrite(guard,Refl())
            return trans(cong(lambda c:can_continue(c,budget,capacity),same),guard)
        case Inl(work),Inr(full):
            guard=trans(cong(lambda b:(examined<budget) and b,full),and_false(examined<budget))
            same:Eq[cells(row,examined,found,budget,capacity),Counts(examined,found,row)]=rewrite(guard,Refl())
            return trans(cong(lambda c:can_continue(c,budget,capacity),same),guard)
        case Inl(work),Inl(space):
            match row:
                case []:
                    reduced:Eq[nonempty(cells([],examined,found,budget,capacity).remaining),False]=rewrite(both(work,space),Refl())
                    contradiction=trans(sym(reduced),unfinished)
                    return impossible(contradiction)
                case [first,*rest]:
                    match first:
                        case True:
                            same:Eq[cells([True,*rest],examined,found,budget,capacity),cells(rest,examined+1,found+1,budget,capacity)]=rewrite(both(work,space),Refl())
                            tail=stopped_with_cells(rest,examined+1,found+1,budget,capacity,trans(sym(cong(has_remaining,same)),unfinished))
                            return trans(cong(lambda c:can_continue(c,budget,capacity),same),tail)
                        case False:
                            same:Eq[cells([False,*rest],examined,found,budget,capacity),cells(rest,examined+1,found,budget,capacity)]=rewrite(both(work,space),Refl())
                            tail=stopped_with_cells(rest,examined+1,found,budget,capacity,trans(sym(cong(has_remaining,same)),unfinished))
                            return trans(cong(lambda c:can_continue(c,budget,capacity),same),tail)


def table_bounds(rows:list[list[Bool]],examined:Nat,found:Nat,budget:Nat,capacity:Nat,
        paid:Eq[examined<=budget+1,True],room:Eq[found<=capacity,True])->And[
            Eq[table(rows,examined,found,budget,capacity).examined<=budget+1,True],
            Eq[table(rows,examined,found,budget,capacity).found<=capacity,True]]:
    match look(examined<budget),look(found<capacity):
        case Inr(stop),_:return rewrite(stop,Both(paid,room))
        case Inl(work),Inr(full):return rewrite(work,rewrite(full,Both(paid,room)))
        case Inl(work),Inl(space):
            match rows:
                case []:return rewrite(both(work,space),Both(paid,room))
                case [row,*rest]:
                    scan=cells(row,examined,found,budget,capacity)
                    bound=cell_bounds(row,examined,found,budget,capacity,linear(work),room)
                    tail=table_bounds(rest,scan.examined+1,scan.found,budget,capacity,linear(bound.left),bound.right)
                    return rewrite(both(work,space),tail)


def actual_build_bound(rows:list[list[Bool]])->And[
        Eq[table(rows,0,0,512,64).examined<=513,True],
        Eq[table(rows,0,0,512,64).found<=64,True]]:
    return table_bounds(rows,0,0,512,64,Refl(),Refl())
