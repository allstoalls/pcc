"""The original acquired holds pay for the actual combined release loop."""
from __future__ import annotations

from pcc.proof.arithmetic import zero_add
from pcc.proof.callback_hold_ownership import all_holds_accounted, consumed, owners, releases
from pcc.proof.callback_hold_ownership_source import Record, outcomes
from pcc.proof.collector_clear import Pays, drop, refs_to
from pcc.proof.collector_disposal_source import collect_release
from pcc.proof.collector_finish import All, Let, Lets, Owed, lets_go, size_of
from pcc.proof.collector_free import Named
from pcc.proof.collector_refinement import step
from pcc.proof.collector_yard import every
from pcc.proof.memory import At, Memory, World
from pcc.proof.prelude import Eq, List, Refl, sym
from pcc.proof.runtime import Bool, Fn, Nat, Pi, linear, nonneg, suc


def acquired_pays(records: List[Record],counts: Fn[Nat,Nat],
        held: Pi[Nat,lambda v:Eq[refs_to(v,owners(records))<=counts(v)+refs_to(v,consumed(outcomes(records))),True]]) -> Pays(
        lambda v:every(v),counts,releases(outcomes(records))):
    # Original holds minus those consumed with freed storage are covered
    # by the counts at release. This is true for dropped and normal survivors.
    return lambda v:lambda _:linear(held(v),all_holds_accounted(records,v))


def actual_callback_release(w: World,thing: Fn[Nat,Bool],base: Memory,m: Memory,counts: Fn[Nat,Nat],
        records: List[Record],bag: Nat,spare: Nat,
        named: Named[base,bag,0,0,releases(outcomes(records))],
        live: All(thing,releases(outcomes(records))),owed: Owed[thing,base,counts,m],
        no_bag: Eq[thing(bag),False],
        held: Pi[Nat,lambda v:Eq[refs_to(v,owners(records))<=counts(v)+refs_to(v,consumed(outcomes(records))),True]]) -> Let[
        thing,base,drop(lambda v:every(v),counts,releases(outcomes(records))),
        collect_release(spare+suc(size_of(releases(outcomes(records)))),w,m,
            nonneg(size_of(releases(outcomes(records)))),At(bag,0))]:
    """The combined actual release array gives up every surviving hold once.

    Private array storage and the live owner's counts at the release point
    are actual memory/ownership witnesses. The proof does not freeze
    concurrent mutators or model arbitrary callbacks within decref.
    """
    left=releases(outcomes(records))
    match lets_go(w,thing,base,counts,m,bag,0,0,size_of(left),left,spare,named,live,owed,no_bag,
        acquired_pays(records,counts,held),sym(zero_add(size_of(left)))):
        case Lets(after,ended,remaining):
            return Lets(after,step(ended,Refl()),remaining)
