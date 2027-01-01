"""Transfer a proved counted-program heap to its observed disposal snapshot.

Agreement is not a new proof of all runtime field operations. It states the
physical observations which must match the maintained abstract heap, and
derives count coverage and liveness rather than assuming them once more.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Bool,Fn,Pi,impossible,linear,rewrite
from pcc.proof.prelude import Eq,Refl,List,Nil,Cons,Inl,Inr,subst,sym,trans,cong
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collection import Edge,Ref,Member,First,Later,into
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collector_refinement import look,otherwise
from pcc.proof.heap_safety import Heap,Sound,Good,Run,run_good,empty_heap,empty_good
from pcc.proof.collector_dispose import Deal,before
from pcc.proof.collector_verdict import listed
from pcc.proof.gc_observed_heap_sound import required
from pcc.proof.gc_deal_observed_owners import snapshot_edges,observed_deal,observed_deal_sound,observed_deal_covers_external


def incoming_live(edges:List[Edge],v:Nat,live:Fn[Nat,Bool],
        targets:Pi[Nat,lambda s:Pi[Nat,lambda t:Fn[Member[Ref(s,t),edges],Eq[live(t),True]]]],
        positive:Eq[1<=into(edges,v),True])->Eq[live(v),True]:
    match edges:
        case Nil():
            return impossible(positive)
        case Cons(Ref(s,t),rest):
            match look(t==v):
                case Inl(yes):
                    return subst(lambda q:Eq[live(q),True],nat_eq_true(t,v,yes),targets(s)(t)(First()))
                case Inr(no):
                    same:Eq[into(Cons(Ref(s,t),rest),v),into(rest,v)]=otherwise(no,Refl())
                    rest_positive:Eq[1<=into(rest,v),True]=trans(sym(cong(lambda n:1<=n,same)),positive)
                    return incoming_live(rest,v,live,lambda s:lambda t:lambda m:targets(s)(t)(Later(m)),rest_positive)


def counted_live(h:Heap,q:Nat,good:Sound[h],positive:Eq[1<=h.counts(q),True])->Eq[h.live(q),True]:
    match good:
        case Good(exact,_,targets,owned,_,holds):
            match look(h.held(q)):
                case Inl(yes):
                    return holds(q)(yes)
                case Inr(no):
                    match look(1<=h.owners(q)):
                        case Inl(some):
                            return owned(q)(some)
                        case Inr(none):
                            total:Eq[h.counts(q),h.owners(q)+into(h.edges,q)]=trans(exact(q),otherwise(no,Refl()))
                            incoming:Eq[1<=into(h.edges,q),True]=linear(positive,total,none)
                            return incoming_live(h.edges,q,h.live,targets,incoming)


def count_covers(count:Nat,owns:Nat,internal:Nat,held:Bool,
        exact:Eq[count,counted(owns,internal,held)])->Eq[required(internal,held)<=count,True]:
    match held:
        case True:return linear(exact)
        case False:return linear(exact)


def observed_total(d:Deal,h:Heap,q:Nat,good:Sound[h],
        counts:Eq[d.counts(q),h.counts(q)],incoming:Eq[into(snapshot_edges(d),q),into(h.edges,q)],
        holds:Eq[listed(q,d.items),h.held(q)])->Eq[
            d.counts(q),counted(h.owners(q),into(snapshot_edges(d),q),listed(q,d.items))]:
    match good:
        case Good(exact,_,_,_,_,_):
            return trans(counts,trans(exact(q),trans(
                cong(lambda n:counted(h.owners(q),n,h.held(q)),sym(incoming)),
                cong(lambda held:counted(h.owners(q),into(snapshot_edges(d),q),held),sym(holds)))))


def agreement_sound(d:Deal,h:Heap,good:Sound[h],
        counts:Pi[Nat,lambda q:Eq[d.counts(q),h.counts(q)]],
        lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]],
        incoming:Pi[Nat,lambda q:Eq[into(snapshot_edges(d),q),into(h.edges,q)]],
        hold_bits:Pi[Nat,lambda q:Eq[listed(q,d.items),h.held(q)]],
        root_bits:Pi[Nat,lambda q:Eq[d.rooted(q),h.rooted(q)]],
        edge_map:Pi[Nat,lambda s:Pi[Nat,lambda t:Fn[Member[Ref(s,t),snapshot_edges(d)],Member[Ref(s,t),h.edges]]]])->Sound[before(observed_deal(d))]:
    match good:
        case Good(exact,sources,targets,owned,borrowed,holds):
            return observed_deal_sound(d,
                lambda q:count_covers(d.counts(q),h.owners(q),into(snapshot_edges(d),q),listed(q,d.items),
                    observed_total(d,h,q,good,counts(q),incoming(q),hold_bits(q))),
                lambda s:lambda t:lambda e:trans(lives(s),sources(s)(t)(edge_map(s)(t)(e))),
                lambda s:lambda t:lambda e:trans(lives(t),targets(s)(t)(edge_map(s)(t)(e))),
                lambda q:lambda p:trans(lives(q),counted_live(h,q,good,trans(sym(cong(lambda n:1<=n,counts(q))),p))),
                lambda q:lambda p:trans(lives(q),borrowed(q)(trans(sym(root_bits(q)),p))),
                lambda q:lambda p:trans(lives(q),holds(q)(trans(sym(hold_bits(q)),p))))


def agreement_covers_external(d:Deal,h:Heap,q:Nat,good:Sound[h],
        counts:Eq[d.counts(q),h.counts(q)],incoming:Eq[into(snapshot_edges(d),q),into(h.edges,q)],
        holds:Eq[listed(q,d.items),h.held(q)])->Eq[h.owners(q)<=observed_deal(d).owners(q),True]:
    exact=observed_total(d,h,q,good,counts,incoming,holds)
    return observed_deal_covers_external(d,q,h.owners(q),linear(exact))


def run_agreement_sound(d:Deal,h:Heap,run:Run[empty_heap(),h],
        counts:Pi[Nat,lambda q:Eq[d.counts(q),h.counts(q)]],
        lives:Pi[Nat,lambda q:Eq[d.live(q),h.live(q)]],
        incoming:Pi[Nat,lambda q:Eq[into(snapshot_edges(d),q),into(h.edges,q)]],
        hold_bits:Pi[Nat,lambda q:Eq[listed(q,d.items),h.held(q)]],
        root_bits:Pi[Nat,lambda q:Eq[d.rooted(q),h.rooted(q)]],
        edge_map:Pi[Nat,lambda s:Pi[Nat,lambda t:Fn[Member[Ref(s,t),snapshot_edges(d)],Member[Ref(s,t),h.edges]]]])->Sound[before(observed_deal(d))]:
    return agreement_sound(d,h,run_good(empty_heap(),h,run,empty_good()),counts,lives,incoming,hold_bits,root_bits,edge_map)
