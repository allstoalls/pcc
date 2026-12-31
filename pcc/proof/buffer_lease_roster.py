"""Partition and conserve actual C buffer lease identities at stopped cuts.

The list proof is independent of the number of views or forwarded records.
The marker does not change the original Py_buffer count. A removed row's
delayed decrement is charged to its own outstanding release obligation.
The roster marking theorem is abstract over the real mark worklist, whose
monotonicity and direct seed guarantee are the existing collector premises.
"""
from pcc.proof.runtime import Bool,Nat,Fn,Pi,Data,linear,rewrite,impossible
from dataclasses import dataclass
from pcc.proof.prelude import Eq,Refl,List,Cons,Nil,Inl,Inr,Just,Nothing,sym,trans,absurd
from pcc.proof.collection import Member,First,Later,Ref,Edge,Exact,look,or_left,or_right,or_cases,clash,reclaimed,tally
from pcc.proof.arithmetic import nat_eq_refl,nat_eq_true,band_left,band_right,both
from pcc.proof.buffer_lease_roster_source import (
    Lease,Row,names_view,external_hit,internal_hit,view_count,external_count,
    internal_count,external_seen,mark_from_roster,reclassify,managed_edge,exports,scan_marks,join_rows,row_address,first_row,authenticated,release_owners,
)

def view_partition(rows:List[Lease],v:Nat)->Eq[
        view_count(rows,v),external_count(rows,v)+internal_count(rows,v)]:
    match rows:
        case Nil(): return Refl()
        case Cons(Row(address,owner,view,manager),rest):
            match view,owner==v,manager==0:
                case (True,True,True): return linear(view_partition(rest,v))
                case (True,True,False): return linear(view_partition(rest,v))
                case (True,False,True): return view_partition(rest,v)
                case (True,False,False): return view_partition(rest,v)
                case (False,True,True): return view_partition(rest,v)
                case (False,True,False): return view_partition(rest,v)
                case (False,False,True): return view_partition(rest,v)
                case (False,False,False): return view_partition(rest,v)

def reclass_names(row:Lease,v:Nat,new:Nat)->Eq[names_view(reclassify(row,new),v),names_view(row,v)]:
    match row:
        case Row(_,_,_,_): return Refl()

def selected_reclass_keeps_count(prefix:List[Lease],r:Lease,rest:List[Lease],v:Nat,new:Nat)->Eq[
        view_count(join_rows(prefix,Cons(reclassify(r,new),rest)),v),
        view_count(join_rows(prefix,Cons(r,rest)),v)]:
    match prefix:
        case Nil(): return rewrite(reclass_names(r,v,new),Refl())
        case Cons(head,more):
            match names_view(head,v):
                case True: return linear(selected_reclass_keeps_count(more,r,rest,v,new))
                case False: return selected_reclass_keeps_count(more,r,rest,v,new)

def tally_as_add(hit:Bool,n:Nat)->Eq[tally(hit,n),tally(hit,0)+n]:
    match hit:
        case True:return linear()
        case False:return linear()

def tally_true(hit:Bool,n:Nat,present:Eq[hit,True])->Eq[tally(hit,n),n+1]:
    match present:
        case Refl():return linear()

def count_join(prefix:List[Lease],rest:List[Lease],v:Nat)->Eq[
        view_count(join_rows(prefix,rest),v),view_count(prefix,v)+view_count(rest,v)]:
    match prefix:
        case Nil():return linear()
        case Cons(head,more):
            return linear(count_join(more,rest,v),
                tally_as_add(names_view(head,v),view_count(join_rows(more,rest),v)),
                tally_as_add(names_view(head,v),view_count(more,v)))

def selected_unlink_count(prefix:List[Lease],r:Lease,rest:List[Lease],v:Nat)->Eq[
        view_count(join_rows(prefix,Cons(r,rest)),v),
        tally(names_view(r,v),view_count(join_rows(prefix,rest),v))]:
    return linear(count_join(prefix,Cons(r,rest),v),count_join(prefix,rest,v),
        tally_as_add(names_view(r,v),view_count(rest,v)),
        tally_as_add(names_view(r,v),view_count(join_rows(prefix,rest),v)))

def unlink_transfers_decrement(prefix:List[Lease],r:Lease,rest:List[Lease],v:Nat,pending:Nat,
        hit:Eq[names_view(r,v),True])->Eq[
        exports(join_rows(prefix,Cons(r,rest)),v,pending),
        exports(join_rows(prefix,rest),v,pending+1)]:
    return linear(selected_unlink_count(prefix,r,rest,v),tally_true(names_view(r,v),view_count(join_rows(prefix,rest),v),hit))

def completed_release_debits_once(rows:List[Lease],v:Nat,pending:Nat)->Eq[
        exports(rows,v,pending+1),exports(rows,v,pending)+1]:
    return linear()

def reclass_preserves_exports(prefix:List[Lease],r:Lease,rest:List[Lease],v:Nat,pending:Nat,new:Nat)->Eq[
        exports(join_rows(prefix,Cons(reclassify(r,new),rest)),v,pending),
        exports(join_rows(prefix,Cons(r,rest)),v,pending)]:
    return linear(selected_reclass_keeps_count(prefix,r,rest,v,new))

def count_conservative(rows:List[Lease],v:Nat,pending:Nat)->Eq[
        view_count(rows,v)<=exports(rows,v,pending),True]:
    return linear()

def roster_direct_marks(rows:List[Lease],v:Nat,before:Bool)->Eq[
        mark_from_roster(rows,v,before),before or external_seen(rows,v)]:
    match rows:
        case Nil():
            match before:
                case True:return Refl()
                case False:return Refl()
        case Cons(row,rest):
            match before,external_hit(row,v):
                case (True,True): return roster_direct_marks(rest,v,True)
                case (True,False): return roster_direct_marks(rest,v,True)
                case (False,True): return roster_direct_marks(rest,v,True)
                case (False,False): return roster_direct_marks(rest,v,False)

def member_external_seeds(rows:List[Lease],r:Lease,v:Nat,
        present:Member[r,rows],hit:Eq[external_hit(r,v),True])->Eq[external_seen(rows,v),True]:
    match rows:
        case Nil(): return impossible(present)
        case Cons(head,rest):
            match present:
                case First(): return or_left(external_hit(r,v),external_seen(rest,v),hit)
                case Later(below): return or_right(external_hit(head,v),external_seen(rest,v),
                    member_external_seeds(rest,r,v,below,hit))

# Mark is the actual collector's abstract reachability expansion. Every
# invocation retains old marks and covers the matching chosen root;
# it may additionally mark arbitrary reachable objects.
def scan_preserves(rows:List[Lease],state:Fn[Nat,Bool],
        mark:Fn[Fn[Nat,Bool],Fn[Nat,Fn[Nat,Bool]]],v:Nat,
        mono:Pi[Fn[Nat,Bool],lambda s:Pi[Nat,lambda owner:Pi[Nat,lambda x:Fn[
             Eq[s(x),True],Eq[mark(s)(owner)(x),True]]]]],
        old:Eq[state(v),True])->Eq[scan_marks(rows,state,mark)(v),True]:
    match rows:
        case Nil(): return old
        case Cons(Row(_,owner,view,manager),rest):
            match view and manager==0:
                case True:return scan_preserves(rest,mark(state)(owner),mark,v,mono,mono(state)(owner)(v)(old))
                case False:return scan_preserves(rest,state,mark,v,mono,old)

def scan_external_seed(rows:List[Lease],state:Fn[Nat,Bool],
        mark:Fn[Fn[Nat,Bool],Fn[Nat,Fn[Nat,Bool]]],batch:Fn[Nat,Bool],v:Nat,
        mono:Pi[Fn[Nat,Bool],lambda s:Pi[Nat,lambda owner:Pi[Nat,lambda x:Fn[
             Eq[s(x),True],Eq[mark(s)(owner)(x),True]]]]],
        seed:Pi[Fn[Nat,Bool],lambda s:Pi[Nat,lambda owner:Pi[Nat,lambda x:Fn[
             Eq[owner==x,True],Eq[batch(x),True],Eq[mark(s)(owner)(x),True]]]]],
        external:Eq[external_seen(rows,v),True],chosen:Eq[batch(v),True])->Eq[scan_marks(rows,state,mark)(v),True]:
    match rows:
        case Nil(): return impossible(external)
        case Cons(Row(address,owner,view,manager),rest):
            match or_cases(external_hit(Row(address,owner,view,manager),v),external_seen(rest,v),external):
                case Inl(hit):
                    named=band_left(view and owner==v,manager==0,hit)
                    viewed=band_left(view,owner==v,named)
                    same=band_right(view,owner==v,named)
                    outside=band_right(view and owner==v,manager==0,hit)
                    return rewrite(both(viewed,outside),
                        scan_preserves(rest,mark(state)(owner),mark,v,mono,seed(state)(owner)(v)(same)(chosen)))
                case Inr(tail):
                    match view and manager==0:
                        case True:return scan_external_seed(rest,mark(state)(owner),mark,batch,v,mono,seed,tail,chosen)
                        case False:return scan_external_seed(rest,state,mark,batch,v,mono,seed,tail,chosen)

def external_roster_survives(rows:List[Lease],state:Fn[Nat,Bool],
        mark:Fn[Fn[Nat,Bool],Fn[Nat,Fn[Nat,Bool]]],batch:Fn[Nat,Bool],v:Nat,
        mono:Pi[Fn[Nat,Bool],lambda s:Pi[Nat,lambda owner:Pi[Nat,lambda x:Fn[
             Eq[s(x),True],Eq[mark(s)(owner)(x),True]]]]],
        seed:Pi[Fn[Nat,Bool],lambda s:Pi[Nat,lambda owner:Pi[Nat,lambda x:Fn[
             Eq[owner==x,True],Eq[batch(x),True],Eq[mark(s)(owner)(x),True]]]]],
        external:Eq[external_seen(rows,v),True])->Eq[reclaimed(batch,scan_marks(rows,state,mark),v),False]:
    match look(batch(v)):
        case Inr(out): return rewrite(out,Refl())
        case Inl(chosen): return rewrite(chosen,rewrite(scan_external_seed(rows,state,mark,batch,v,mono,seed,external,chosen),Refl()))

from pcc.proof.collector_safety import Marked,closed,unowned

def internal_roster_owner_survives(
        batch:Fn[Nat,Bool],edges:List[Edge],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        exact:Exact(edges,owners,counts,held),
        verdict:Marked[batch,edges,counts,held,rooted,finalized,marked],
        address:Nat,v:Nat,manager:Nat,
        edge:Member[managed_edge(Row(address,v,True,manager)),edges],
        manager_stays:Eq[reclaimed(batch,marked,manager),False])->Eq[reclaimed(batch,marked,v),False]:
    match look(reclaimed(batch,marked,v)):
        case Inr(stays):return stays
        case Inl(gone):return absurd(clash(reclaimed(batch,marked,manager),
            closed(batch,edges,owners,counts,held,rooted,finalized,marked,
                exact,verdict,manager,v,edge,gone),manager_stays))

# The source walks raw node addresses and stops on the first matching
# address; a matching address with a different returned owner is not a
# license to adopt a later record. Live allocator identities are unique.
def head_lookup(row:Lease,rest:List[Lease],address:Nat,hit:Eq[row_address(row)==address,True])->Eq[
        first_row(Cons(row,rest),address),Just(row)]:
    return rewrite(hit,Refl())

def head_miss(row:Lease,rest:List[Lease],address:Nat,miss:Eq[row_address(row)==address,False])->Eq[
        first_row(Cons(row,rest),address),first_row(rest,address)]:
    return rewrite(miss,Refl())

def fresh_head_lookup(row:Lease,rest:List[Lease])->Eq[
        first_row(Cons(row,rest),row_address(row)),Just(row)]:
    return head_lookup(row,rest,row_address(row),nat_eq_refl(row_address(row)))

def found_member(rows:List[Lease],address:Nat,r:Lease,
        found:Eq[first_row(rows,address),Just(r)])->Member[r,rows]:
    match rows:
        case Nil():return impossible(found)
        case Cons(head,rest):
            match look(row_address(head)==address):
                case Inl(hit):
                    match trans(sym(head_lookup(head,rest,address,hit)),found):
                        case Refl():return First()
                case Inr(miss):return Later(found_member(rest,address,r,
                    trans(sym(head_miss(head,rest,address,miss)),found)))

def found_exact_address(rows:List[Lease],address:Nat,r:Lease,
        found:Eq[first_row(rows,address),Just(r)])->Eq[row_address(r),address]:
    match rows:
        case Nil():return impossible(found)
        case Cons(head,rest):
            match look(row_address(head)==address):
                case Inl(hit):
                    match trans(sym(head_lookup(head,rest,address,hit)),found):
                        case Refl():return nat_eq_true(row_address(head),address,hit)
                case Inr(miss):return found_exact_address(rest,address,r,
                    trans(sym(head_miss(head,rest,address,miss)),found))

def absent_record_not_adopted(rows:List[Lease],address:Nat,returned:Nat,
        absent:Eq[first_row(rows,address),Nothing()])->Eq[authenticated(rows,address,returned),False]:
    return rewrite(absent,Refl())

def wrong_owner_not_adopted(rows:List[Lease],address:Nat,returned:Nat,owner:Nat,view:Bool,manager:Nat,
        found:Eq[first_row(rows,address),Just(Row(address,owner,view,manager))],
        wrong:Eq[owner==returned,False])->Eq[authenticated(rows,address,returned),False]:
    match view:
        case True:return rewrite(found,rewrite(wrong,Refl()))
        case False:return rewrite(found,Refl())

def external_row_matches(rows:List[Lease],address:Nat,owner:Nat,
        found:Eq[first_row(rows,address),Just(Row(address,owner,True,0))])->Eq[
        authenticated(rows,address,owner),True]:
    return rewrite(found,rewrite(nat_eq_refl(owner),Refl()))

def adopted_row_is_internal(address:Nat,owner:Nat,manager:Nat,
        nonzero:Eq[manager==0,False])->Eq[internal_hit(reclassify(Row(address,owner,True,0),manager),owner),True]:
    return rewrite(nat_eq_refl(owner),rewrite(nonzero,Refl()))

def detached_row_is_external(address:Nat,owner:Nat,manager:Nat)->Eq[
        external_hit(reclassify(Row(address,owner,True,manager),0),owner),True]:
    return rewrite(nat_eq_refl(owner),Refl())

def decrement_is_not_owner_drop(before_debit:Nat,before_drop:Nat)->Eq[
        release_owners(before_debit+1,before_drop),
        release_owners(before_debit,before_drop+1)]:
    return linear()

def final_drop_returns_one_owner(before_debit:Nat,before_drop:Nat)->Eq[
        release_owners(before_debit,before_drop+1),
        release_owners(before_debit,before_drop)+1]:
    return linear()

# An unlinked record still has its actual counted Py_buffer.obj owner.
# This exclusion is valid even though neither the lease roster nor the
# managed-buffer graph edge names it any more.
def pending_release_owner_survives(batch:Fn[Nat,Bool],edges:List[Edge],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        exact:Exact(edges,owners,counts,held),
        verdict:Marked[batch,edges,counts,held,rooted,finalized,marked],
        v:Nat,before_debit:Nat,before_drop:Nat,
        pending:Eq[1<=release_owners(before_debit,before_drop),True],
        real:Eq[release_owners(before_debit,before_drop)<=owners(v),True])->Eq[
        reclaimed(batch,marked,v),False]:
    match look(reclaimed(batch,marked,v)):
        case Inr(stays):return stays
        case Inl(gone):return absurd(linear(pending,real,
            unowned(batch,edges,owners,counts,held,rooted,finalized,marked,exact,verdict,v,gone)))

# At the acquisition/publication/classification cuts an external row
# names a live view for one of three source-backed reasons. Before the
# counted Py_buffer owner is handed off, its original registered root is
# still live. During adoption/detach the published graph edge may hold
# the count while the marker conservatively still labels it external.
from pcc.proof.heap_safety import Sound,State,Good

class LiveLease[
        edges:List[Edge],owners:Fn[Nat,Nat],rooted:Fn[Nat,Bool],v:Nat](Data): pass

@dataclass(frozen=True)
class CountedLease[
        edges:List[Edge],owners:Fn[Nat,Nat],rooted:Fn[Nat,Bool],v:Nat](LiveLease[edges,owners,rooted,v]):
    counted:Eq[1<=owners(v),True]

@dataclass(frozen=True)
class BorrowedLease[
        edges:List[Edge],owners:Fn[Nat,Nat],rooted:Fn[Nat,Bool],v:Nat](LiveLease[edges,owners,rooted,v]):
    present:Eq[rooted(v),True]

@dataclass(frozen=True)
class GraphLease[
        edges:List[Edge],owners:Fn[Nat,Nat],rooted:Fn[Nat,Bool],v:Nat](LiveLease[edges,owners,rooted,v]):
    source:Nat
    edge:Member[Ref(source,v),edges]

def lease_owner_live(live:Fn[Nat,Bool],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],held:Fn[Nat,Bool],
        rooted:Fn[Nat,Bool],edges:List[Edge],good:Sound[State(live,owners,counts,held,rooted,edges)],
        v:Nat,reason:LiveLease[edges,owners,rooted,v])->Eq[live(v),True]:
    match good,reason:
        case (Good(_,_,_,owned,_,_),CountedLease(counted)):return owned(v)(counted)
        case (Good(_,_,_,_,borrowed,_),BorrowedLease(present)):return borrowed(v)(present)
        case (Good(_,_,targets,_,_,_),GraphLease(source,edge)):return targets(source)(v)(edge)

def augment_borrow_live(rows:List[Lease],live:Fn[Nat,Bool],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],edges:List[Edge],good:Sound[State(live,owners,counts,held,rooted,edges)],
        witnesses:Pi[Nat,lambda v:Fn[Eq[external_seen(rows,v),True],LiveLease[edges,owners,rooted,v]]],
        v:Nat,marked:Eq[rooted(v) or external_seen(rows,v),True])->Eq[live(v),True]:
    match good:
        case Good(_,_,_,_,borrowed,_):
            match or_cases(rooted(v),external_seen(rows,v),marked):
                case Inl(old):return borrowed(v)(old)
                case Inr(new):return lease_owner_live(live,owners,counts,held,rooted,edges,good,v,witnesses(v)(new))

def augment_external_roots_sound(rows:List[Lease],live:Fn[Nat,Bool],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],edges:List[Edge],good:Sound[State(live,owners,counts,held,rooted,edges)],
        witnesses:Pi[Nat,lambda v:Fn[Eq[external_seen(rows,v),True],LiveLease[edges,owners,rooted,v]]])->Sound[
        State(live,owners,counts,held,lambda v:rooted(v) or external_seen(rows,v),edges)]:
    match good:
        case Good(exact,sources,targets,owned,_,holds):
            return Good(exact,sources,targets,owned,
                lambda v:lambda marked:augment_borrow_live(rows,live,owners,counts,held,rooted,edges,good,witnesses,v,marked),
                holds)
