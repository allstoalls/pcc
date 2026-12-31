"""No GC close claim with an admitted borrower; one deferred retirement."""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,linear
from pcc.proof.prelude import And,Both,Eq,Refl,List,Cons,Nil,trans
from pcc.proof.collector_refinement import differ
from pcc.proof.file_io_lease_source import (
    FileLease,F,initial,roots,admitted,begin_leave,finish_leave,ready,gc_close,
    claims,total,Move,Admit,BeginLeave,FinishLeave,Close,advance,run,
)

def active_defers(a:Nat,r:Nat,p:Bool,n:Nat)->Eq[
       gc_close(F(a+1,r,p,False,n)),F(a+1,r,True,False,n)]:
    return Refl()

def no_admission_after_request(a:Nat,r:Nat,c:Bool,n:Nat)->Eq[
       admitted(F(a,r,True,c,n)),F(a,r,True,c,n)]:
    return Refl()

def one_admission(a:Nat,r:Nat,c:Bool,n:Nat)->Eq[
       roots(admitted(F(a,r,False,c,n))),roots(F(a,r,False,c,n))+1]:
    return linear()

def start_retirement_keeps_roots(a:Nat,r:Nat,p:Bool,c:Bool,n:Nat)->Eq[
       roots(begin_leave(F(a+1,r,p,c,n))),roots(F(a+1,r,p,c,n))]:
    return linear()

def actual_drop_releases_one(a:Nat,r:Nat,p:Bool,c:Bool,n:Nat)->Eq[
       roots(F(a,r+1,p,c,n)),roots(finish_leave(F(a,r+1,p,c,n)))+1]:
    return linear()

def last_leave_ready(r:Nat,n:Nat)->Eq[
       ready(begin_leave(F(1,r,True,False,n))),True]:
    return Refl()

def other_borrower_still_busy(a:Nat,r:Nat,n:Nat)->Eq[
       ready(begin_leave(F(a+2,r,True,False,n))),False]:
    return Refl()

def last_leave_no_new_admission(r:Nat,n:Nat)->Eq[
       admitted(begin_leave(F(1,r,True,False,n))),F(0,r+1,True,False,n)]:
    return Refl()

def last_borrower_claims_close(r:Nat,n:Nat)->Eq[
       gc_close(begin_leave(F(1,r,True,False,n))),F(0,r+1,False,True,n+1)]:
    return Refl()

def retired_close_is_idempotent(a:Nat,r:Nat,p:Bool,n:Nat)->Eq[
       gc_close(F(a,r,p,True,n)),F(a,r,p,True,n)]:
    return Refl()

def claim_and_owner_release(r:Nat,n:Nat)->Eq[
       finish_leave(gc_close(begin_leave(F(1,r,True,False,n)))),F(0,r,False,True,n+1)]:
    return Refl()

def admission_total(s:FileLease)->Eq[total(admitted(s)),total(s)]:
    match s:
        case F(a,r,p,c,n):
            match p:
                case True: return Refl()
                case False: return Refl()

def begin_total(s:FileLease)->Eq[total(begin_leave(s)),total(s)]:
    match s:
        case F(a,r,p,c,n):
            match a:
                case 0: return Refl()
                case _: return Refl()

def finish_total(s:FileLease)->Eq[total(finish_leave(s)),total(s)]:
    match s:
        case F(a,r,p,c,n):
            match r:
                case 0: return Refl()
                case _: return Refl()

def close_total(s:FileLease)->Eq[total(gc_close(s)),total(s)]:
    match s:
        case F(a,r,p,c,n):
            match c:
                case True: return Refl()
                case False:
                    match a:
                        case 0: return linear()
                        case _: return Refl()

def step_total(s:FileLease,m:Move)->Eq[total(advance(s,m)),total(s)]:
    match m:
        case Admit(): return admission_total(s)
        case BeginLeave(): return begin_total(s)
        case FinishLeave(): return finish_total(s)
        case Close(): return close_total(s)

def history_total(s:FileLease,moves:List[Move])->Eq[total(run(s,moves)),total(s)]:
    match moves:
        case Nil(): return Refl()
        case Cons(m,rest): return trans(history_total(advance(s,m),rest),step_total(s,m))

def one_close_right(moves:List[Move])->Eq[total(run(initial(),moves)),1]:
    return history_total(initial(),moves)

def at_most_one_claim(s:FileLease,one:Eq[total(s),1])->Eq[claims(s)<=1,True]:
    match s:
        case F(a,r,p,c,n):
            match c:
                case True: return linear(one)
                case False: return linear(one)

def history_at_most_one_claim(moves:List[Move])->Eq[claims(run(initial(),moves))<=1,True]:
    return at_most_one_claim(run(initial(),moves),one_close_right(moves))

# The same stopped-view root and exact-count verdict used for the original
# blocked reader now applies to each retained snapshot slot independently.
from pcc.proof.collection import Edge,Exact,reclaimed
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.collector_roots import in_groups
from pcc.proof.collector_safety import Marked
from pcc.proof.memory import Flags
from pcc.proof.file_blocking_roots import ThisFile,registered_file_chain_survives,counted_file_chain_survives
from pcc.proof.runtime import Fn

def registered_active_resource_survives(
        batch:Fn[Nat,Bool],edges:List[Edge],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],r:Roots,own:Fn[Nat,Flags],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        exact:Exact(edges,owners,counts,held),
        verdict:Marked[batch,edges,counts,held,lambda v:is_root(r,own,v),finalized,marked],
        file:Nat,present:Eq[in_groups(file,r.frames),True],
        active:Nat,retiring:Nat,pending:Bool,n:Nat)->And[
        Eq[reclaimed(batch,marked,file),False],
        Eq[gc_close(F(active+1,retiring,pending,False,n)),F(active+1,retiring,True,False,n)]]:
    return Both(registered_file_chain_survives(batch,edges,owners,counts,held,r,own,finalized,marked,
        exact,verdict,file,file,ThisFile(),present),active_defers(active,retiring,pending,n))

def counted_active_resource_survives(
        batch:Fn[Nat,Bool],edges:List[Edge],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        exact:Exact(edges,owners,counts,held),
        verdict:Marked[batch,edges,counts,held,rooted,finalized,marked],
        file:Nat,retained:Eq[1<=owners(file),True],
        active:Nat,retiring:Nat,pending:Bool,n:Nat)->And[
        Eq[reclaimed(batch,marked,file),False],
        Eq[gc_close(F(active+1,retiring,pending,False,n)),F(active+1,retiring,True,False,n)]]:
    return Both(counted_file_chain_survives(batch,edges,owners,counts,held,rooted,finalized,marked,
        exact,verdict,file,file,ThisFile(),retained),active_defers(active,retiring,pending,n))
