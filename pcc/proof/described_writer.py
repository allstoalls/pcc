"""The v1 mutable retaining field write and its incremental reader share the stripe."""
from __future__ import annotations
from pcc.proof.runtime import Bool, Nat, rewrite
from pcc.proof.prelude import Eq, Refl, And, Both
from pcc.proof.orders import not_both
from pcc.proof.described_writer_source import store_route,conditional_route,worker_gate
from pcc.proof.gc_scan_boundary_source import route,takes_stripe
from pcc.proof.counts_word import Runtime,Words, stands,always,begun,run,Move

def worker_needs_container(atomic:Bool,threads:Bool)->Eq[worker_gate(atomic,False,threads),False]:
    match atomic:
        case False: return Refl()
        case True: return Refl()

def no_alone_word_when_thread_live(s:Runtime, valid:Eq[stands(s),True],
        more:Eq[s.one,False])->Eq[s.word,False]:
    match s:
        case Words(False,c,q,u,word):
            match word:
                case True: return not_both(False,valid,Refl())
                case False: return Refl()
        case Words(True,_,_,_,_):
            return not_both(True,Refl(),more)

def actual_counts_word_false(moves:list[Move],more:Eq[run(begun(),moves).one,False])->Eq[
        run(begun(),moves).word,False]:
    return no_alone_word_when_thread_live(run(begun(),moves),always(begun(),moves,Refl()),more)

def worker_uses_exactly_same_stripe(lone_success:Bool)->And[
        Eq[store_route(True,False,lone_success),3],
        And[Eq[conditional_route(True),3],Eq[takes_stripe(route(35,False,False,True,True,1)),True]]]:
    return Both(Refl(),Both(Refl(),Refl()))

def no_writer_fastpath_with_live_worker(moves:list[Move],more:Eq[run(begun(),moves).one,False],
        lone_success:Bool)->Eq[store_route(True,run(begun(),moves).word,lone_success),3]:
    return rewrite(actual_counts_word_false(moves,more),Refl())

def graph_when_not_container(lone_success:Bool)->And[
        Eq[store_route(False,False,lone_success),2],Eq[conditional_route(False),2]]:
    return Both(Refl(),Refl())

from pcc.proof.gc_scan_boundary import successful_concurrent_visit
from pcc.proof.gc_scan_boundary_source import visits,releases,stripe

def described_writer_and_scan(
        moves:list[Move],more:Eq[run(begun(),moves).one,False],lone_success:Bool)->And[
        Eq[store_route(True,run(begun(),moves).word,lone_success),3],
        And[Eq[visits(route(35,False,False,True,True,1)),True],
            And[Eq[takes_stripe(route(35,False,False,True,True,1)),stripe(35)],
                Eq[releases(route(35,False,False,True,True,1),1),1]]]]:
    return Both(no_writer_fastpath_with_live_worker(moves,more,lone_success),
                successful_concurrent_visit(35,False,False,Refl()))
