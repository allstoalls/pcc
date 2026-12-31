"""One pending linked wrapper close and exclusive close callback admission."""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,linear,Fn,rewrite
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.prelude import And,Both,Eq,Refl,List,Cons,Nil,trans
from pcc.proof.loops import known
from pcc.proof.prelude import Inl,Inr
from pcc.proof.file_linked_io_source import (
    Action,A,Idle,Pending,Closing,Retired,initial,any_busy,layers,schedule,can_admit,
    finish,owners,dropped_owners,claims,right,Move,Request,Finish,advance,run,
)

def busy_defers(counts:List[Nat],wrapper:Nat,owner:Nat,busy:Eq[any_busy(counts),True])->Eq[
        schedule(initial(),counts,wrapper,owner),A(Pending(),wrapper,0,layers(counts),0)]:

    return rewrite(busy,Refl())

def pending_denies(w:Nat,r:Nat,n:Nat,identity:Nat)->Eq[can_admit(A(Pending(),w,0,r,n),identity),False]:
    return Refl()

def pending_same_call(w:Nat,r:Nat,n:Nat,counts:List[Nat],owner:Nat,busy:Eq[any_busy(counts),True])->Eq[
        schedule(A(Pending(),w,0,r,n),counts,w,owner),A(Pending(),w,0,r,n)]:


    return rewrite(nat_eq_refl(w),rewrite(busy,Refl()))

def no_busy_claim(w:Nat,r:Nat,n:Nat,counts:List[Nat],owner:Nat,idle:Eq[any_busy(counts),False])->Eq[
        schedule(A(Pending(),w,0,r,n),counts,w,owner),A(Closing(),w,owner,r,n+1)]:


    return rewrite(nat_eq_refl(w),rewrite(idle,Refl()))

def closing_is_not_claimed_twice(w:Nat,owner:Nat,r:Nat,n:Nat,counts:List[Nat],other:Nat)->Eq[
        schedule(A(Closing(),w,owner,r,n),counts,w,other),A(Closing(),w,owner,r,n)]:
    return Refl()

def only_claimed_identity(w:Nat,owner:Nat,r:Nat,n:Nat,identity:Nat)->Eq[
        can_admit(A(Closing(),w,owner,r,n),identity),identity==owner]:
    return Refl()

def owner_count_held_across_claim(w:Nat,r:Nat,n:Nat,counts:List[Nat],owner:Nat,idle:Eq[any_busy(counts),False])->Eq[
        owners(schedule(A(Pending(),w,0,r,n),counts,w,owner)),r]:

    return rewrite(no_busy_claim(w,r,n,counts,owner,idle),Refl())

def cleanup_clears_owners(w:Nat,owner:Nat,r:Nat,n:Nat)->Eq[
        finish(A(Closing(),w,owner,r,n)),A(Retired(),0,0,0,n)]:
    return Refl()

def reserve_total(s:Action,counts:List[Nat],wrapper:Nat,owner:Nat)->Eq[
        right(schedule(s,counts,wrapper,owner)),right(s)]:
    match s:
        case A(Idle(),w,o,r,n):
            match known(any_busy(counts)):
                case Inl(b):

                    return rewrite(b,Refl())
                case Inr(b):

                    return rewrite(b,Refl())
        case A(Pending(),w,o,r,n):
            match known(w!=wrapper or any_busy(counts)):
                case Inl(b):

                    return rewrite(b,Refl())
                case Inr(b):

                    return rewrite(b,Refl())
        case A(Closing(),w,o,r,n): return Refl()
        case A(Retired(),w,o,r,n): return Refl()

def finish_total(s:Action)->Eq[right(finish(s)),right(s)]:
    match s:
        case A(Idle(),w,o,r,n): return Refl()
        case A(Pending(),w,o,r,n): return Refl()
        case A(Closing(),w,o,r,n): return Refl()
        case A(Retired(),w,o,r,n): return Refl()

def step_total(s:Action,m:Move)->Eq[right(advance(s,m)),right(s)]:
    match m:
        case Request(counts,wrapper,owner): return reserve_total(s,counts,wrapper,owner)
        case Finish(): return finish_total(s)

def history_total(s:Action,moves:List[Move])->Eq[right(run(s,moves)),right(s)]:
    match moves:
        case Nil(): return Refl()
        case Cons(m,rest): return trans(history_total(advance(s,m),rest),step_total(s,m))

def one_linked_close_right(moves:List[Move])->Eq[right(run(initial(),moves)),1]:
    return history_total(initial(),moves)

def at_most_one_claim(s:Action,one:Eq[right(s),1])->Eq[claims(s)<=1,True]:
    match s:
        case A(Idle(),w,o,r,n): return linear(one)
        case A(Pending(),w,o,r,n): return linear(one)
        case A(Closing(),w,o,r,n): return linear(one)
        case A(Retired(),w,o,r,n): return linear(one)

def history_at_most_one(moves:List[Move])->Eq[claims(run(initial(),moves))<=1,True]:
    return at_most_one_claim(run(initial(),moves),one_linked_close_right(moves))

# Every pending layer contains the same counted wrapper edge at slot 72.
# A rooted active layer therefore preserves the wrapper even when the
# original native parent has been reclaimed. This binds the graph
# implication to the same actual collector verdict as the native lease.
from pcc.proof.collection import Edge,Exact,Member,Ref,reclaimed
from pcc.proof.collector_runtime import Roots,is_root
from pcc.proof.collector_roots import in_groups
from pcc.proof.collector_safety import Marked
from pcc.proof.memory import Flags
from pcc.proof.file_blocking_roots import ThisFile,ThroughLower,registered_file_chain_survives,counted_file_chain_survives
from pcc.proof.fixed_owner_slots import file_offset_contract
from pcc.proof.fixed_owner_slots_source import file_offset

def linked_wrapper_slot()->Eq[file_offset(2),72]:
    return file_offset_contract(2)

def linked_wrapper_of_rooted_layer_survives(
        batch:Fn[Nat,Bool],edges:List[Edge],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],r:Roots,own:Fn[Nat,Flags],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        exact:Exact(edges,owners,counts,held),
        verdict:Marked[batch,edges,counts,held,lambda v:is_root(r,own,v),finalized,marked],
        layer:Nat,wrapper:Nat,present:Eq[in_groups(layer,r.frames),True],
        edge:Member[Ref(layer,wrapper),edges])->Eq[reclaimed(batch,marked,wrapper),False]:
    return registered_file_chain_survives(batch,edges,owners,counts,held,r,own,finalized,marked,
        exact,verdict,layer,wrapper,ThroughLower(layer,ThisFile(),edge),present)

def linked_wrapper_of_counted_layer_survives(
        batch:Fn[Nat,Bool],edges:List[Edge],owners:Fn[Nat,Nat],counts:Fn[Nat,Nat],
        held:Fn[Nat,Bool],rooted:Fn[Nat,Bool],finalized:Fn[Nat,Bool],marked:Fn[Nat,Bool],
        exact:Exact(edges,owners,counts,held),
        verdict:Marked[batch,edges,counts,held,rooted,finalized,marked],
        layer:Nat,wrapper:Nat,retained:Eq[1<=owners(layer),True],
        edge:Member[Ref(layer,wrapper),edges])->Eq[reclaimed(batch,marked,wrapper),False]:
    return counted_file_chain_survives(batch,edges,owners,counts,held,rooted,finalized,marked,
        exact,verdict,layer,wrapper,ThroughLower(layer,ThisFile(),edge),retained)

def finish_owner_balance(s:Action)->Eq[owners(s),owners(finish(s))+dropped_owners(s)]:
    match s:
        case A(Idle(),w,o,r,n): return Refl()
        case A(Pending(),w,o,r,n): return Refl()
        case A(Closing(),w,o,r,n): return linear()
        case A(Retired(),w,o,r,n): return Refl()

# A direct open() fallback owns the wrapper's finalization, but shares the
# exact same pending action as the separately-owned native parent route.
from pcc.proof.file_linked_io_source import (
    SkipClose,OrdinaryClose,ReserveNative,finalizer_route,finalizer_request,marker_after_rebind,
)

def native_parent_destructor_skips(direct:Bool,usable:Bool,closed:Bool)->Eq[
        finalizer_route(True,direct,usable,closed),SkipClose()]:
    return Refl()

def direct_open_reservation()->Eq[
        finalizer_route(False,True,True,False),ReserveNative()]:
    return Refl()

def ordinary_wrapper_close()->Eq[
        finalizer_route(False,False,True,False),OrdinaryClose()]:
    return Refl()

def invalid_wrapper_skips(direct:Bool,closed:Bool)->Eq[
        finalizer_route(False,direct,False,closed),SkipClose()]:
    return Refl()

def closed_wrapper_skips(direct:Bool)->Eq[
        finalizer_route(False,direct,True,True),SkipClose()]:
    return Refl()

def direct_open_busy_defers(counts:List[Nat],wrapper:Nat,owner:Nat,
        busy:Eq[any_busy(counts),True])->Eq[
        finalizer_request(initial(),counts,wrapper,owner,False,True,True,False),
        A(Pending(),wrapper,0,layers(counts),0)]:
    return busy_defers(counts,wrapper,owner,busy)

def direct_open_idle_claim(counts:List[Nat],wrapper:Nat,owner:Nat,
        idle:Eq[any_busy(counts),False])->Eq[
        finalizer_request(initial(),counts,wrapper,owner,False,True,True,False),
        A(Closing(),wrapper,owner,layers(counts),1)]:
    return rewrite(idle,Refl())

def direct_open_no_second_claim(w:Nat,owner:Nat,r:Nat,n:Nat,counts:List[Nat],other:Nat)->Eq[
        finalizer_request(A(Closing(),w,owner,r,n),counts,w,other,False,True,True,False),
        A(Closing(),w,owner,r,n)]:
    return Refl()

def ordinary_wrapper_keeps_native_action(s:Action,counts:List[Nat],wrapper:Nat,owner:Nat)->Eq[
        finalizer_request(s,counts,wrapper,owner,False,False,True,False),s]:
    return Refl()

def recode_destructor_keeps_native_action(s:Action,counts:List[Nat],wrapper:Nat,owner:Nat,direct:Bool,
        usable:Bool,closed:Bool)->Eq[
        finalizer_request(s,counts,wrapper,owner,True,direct,usable,closed),s]:
    return Refl()

def same_buffer_keeps_marker(previous:Bool)->Eq[marker_after_rebind(previous,True),previous]:
    return Refl()

def different_buffer_drops_marker(previous:Bool)->Eq[marker_after_rebind(previous,False),False]:
    return Refl()

def reinitialized_other_buffer_closes_normally(previous:Bool)->Eq[
        finalizer_route(False,marker_after_rebind(previous,False),True,False),OrdinaryClose()]:
    return Refl()
