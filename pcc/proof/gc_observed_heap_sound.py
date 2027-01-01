"""Build the collector heap equation from observed header counts.

External ownership is a residual credit rather than a guessed separate
enumeration. Every actual counted internal edge and collector hold
must be covered by the header count. A lower bound for outstanding
external owners then ensures the residual is conservative.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,linear,suc
from pcc.proof.prelude import Eq,List,monus,trans
from pcc.proof.arithmetic import monus_back,monus_at_most
from pcc.proof.collection import Edge,Ref,Member,Exact,into
from pcc.proof.candidate_revalidation import counted
from pcc.proof.heap_safety import Heap,State,Sound,Good


def required(internal:Nat,held:Bool)->Nat:
    return suc(internal) if held else internal


def outside_credit(count:Nat,internal:Nat,held:Bool)->Nat:
    return monus(count,required(internal,held))


def exact_from_covered(count:Nat,internal:Nat,held:Bool,covered:Eq[required(internal,held)<=count,True])->Eq[
        count,counted(outside_credit(count,internal,held),internal,held)]:
    match held:
        case False:return monus_back(count,internal,covered)
        case True:return monus_back(count,suc(internal),covered)


def covers_actual_external(count:Nat,internal:Nat,held:Bool,actual_external:Nat,
        covered:Eq[counted(actual_external,internal,held)<=count,True])->Eq[
        actual_external<=outside_credit(count,internal,held),True]:
    match held:
        case False:
            bound:Eq[internal<=count,True]=linear(covered)
            return linear(covered,monus_back(count,internal,bound))
        case True:
            bound:Eq[suc(internal)<=count,True]=linear(covered)
            return linear(covered,monus_back(count,suc(internal),bound))


def owners_from_counts(edges:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool])->Fn[Nat,Nat]:
    return lambda q:outside_credit(counts(q),into(edges,q),held(q))


def exact_snapshot(edges:List[Edge],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],
        covered:Pi[Nat,lambda q:Eq[required(into(edges,q),held(q))<=counts(q),True]])->Exact(
        edges,owners_from_counts(edges,counts,held),counts,held):
    return lambda q:exact_from_covered(counts(q),into(edges,q),held(q),covered(q))


def observed_heap(live:Fn[Nat,Bool],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],edges:List[Edge])->Heap:
    return State(live,owners_from_counts(edges,counts,held),counts,held,rooted,edges)


def sound_from_observed_counts(live:Fn[Nat,Bool],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],edges:List[Edge],
        covered:Pi[Nat,lambda q:Eq[required(into(edges,q),held(q))<=counts(q),True]],
        edge_sources:Pi[Nat,lambda s:Pi[Nat,lambda v:Fn[Member[Ref(s,v),edges],Eq[live(s),True]]]],
        edge_targets:Pi[Nat,lambda s:Pi[Nat,lambda v:Fn[Member[Ref(s,v),edges],Eq[live(v),True]]]],
        counted_live:Pi[Nat,lambda q:Fn[Eq[1<=counts(q),True],Eq[live(q),True]]],
        root_live:Pi[Nat,lambda q:Fn[Eq[rooted(q),True],Eq[live(q),True]]],
        hold_live:Pi[Nat,lambda q:Fn[Eq[held(q),True],Eq[live(q),True]]])->Sound[observed_heap(live,counts,held,rooted,edges)]:
    return Good(exact_snapshot(edges,counts,held,covered),edge_sources,edge_targets,
        lambda q:lambda pos:counted_live(q)(linear(pos,monus_at_most(counts(q),required(into(edges,q),held(q))))),
        root_live,hold_live)
