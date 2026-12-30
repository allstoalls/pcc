"""A raw external buffer root or a single authenticated internal edge.

The source collector's finite callback count and forward suffix scan give
a termination measure, not a wall-clock bound. Completeness of arbitrary
extension ownership graphs is not inferred from this local algebra.
"""
from __future__ import annotations
from pcc.proof.internal_buffer_lease_source import adopted, external_root, protected, budget, reachable_through_owner, ordered_dependency
from pcc.proof.runtime import Bool,Nat,linear
from pcc.proof.prelude import Eq,Refl,And,Both,monus

def foreign_pointer_is_never_adopted(owner:Bool,edge:Bool)->Eq[adopted(False,owner,edge),False]:
    return Refl()

def wrong_returned_owner_is_never_adopted(edge:Bool)->Eq[adopted(True,False,edge),False]:
    return Refl()

def authenticated_promotion_keeps_graph()->And[
    Eq[external_root(True,False),True],
    Eq[protected(True,adopted(True,True,True),True),True]]:
    return Both(Refl(),Refl())

def detach_first_keeps_root()->And[
    Eq[protected(True,False,True),True],
    Eq[protected(True,False,False),True]]:
    return Both(Refl(),Refl())

def newly_acquired_external_lease_is_root()->Eq[external_root(True,False),True]:
    return Refl()

def internal_is_not_external()->Eq[external_root(True,True),False]:
    return Refl()

def blocked_row_progress(count:Nat,attempts:Nat,index:Nat,
        bound:Eq[index<count,True])->Eq[budget(count,attempts,index+1)<budget(count,attempts,index),True]:
    return linear(bound)

# The measure resets the scan after a successful callback but consumes an
# entire row of its finite budget (count+1 physical positions).
def successful_callback_progress(remaining:Nat,count:Nat,index:Nat,
        inside:Eq[index<count,True])->Eq[
        remaining*(count+1)+count < (remaining+1)*(count+1)+monus(count,index),True]:
    return linear(inside)


def live_manager_keeps_returned_view()->Eq[reachable_through_owner(True,True),True]:
    return Refl()


def dependency_points_to_earlier_view(inner:Nat,resource:Nat,outer:Nat,
        order:Eq[ordered_dependency(inner,resource,outer),True])->Eq[inner<outer,True]:
    return linear(order)
