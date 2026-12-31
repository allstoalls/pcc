"""Direct class calls retain owners through collection-capable callbacks."""
from __future__ import annotations
from pcc.proof.numeric_constructor_roots_source import F,Open,HoldMethod,Allocator,Result,Publish,DropMethod,Classify,Initializer,InitReturn,MoveResult,SaveError,DropResult,Clean,RestoreError,Leave,Value,Instance,Fill,LookupInit,empty,run,foreign_result,initialized,no_initializer,destination_error,decline,allocator_error,publication_error,initializer_error,bad_initializer_return,container,empty_container,container_value_error,container_instance_error,container_fill_error,container_reselected,container_inherits_again
from pcc.proof.prelude import Eq,Just,Nothing,Refl
from pcc.proof.runtime import Bool


def decline_consumes_no_owner(output:Bool)->Eq[run(True,empty(output),decline()),Just(empty(output))]:
    return Refl()

def foreign_result_keeps_return_owner()->Eq[run(True,empty(False),foreign_result()),Just(empty(True))]:
    return Refl()

def initialized_result_keeps_return_owner()->Eq[run(True,empty(False),initialized()),Just(empty(True))]:
    return Refl()

def no_initializer_keeps_return_owner()->Eq[run(True,empty(False),no_initializer()),Just(empty(True))]:
    return Refl()

def allocator_error_releases_temporary_roots(output:Bool)->Eq[run(True,empty(output),allocator_error()),Just(empty(output))]:
    return Refl()

def publication_error_releases_fresh_result(output:Bool)->Eq[run(True,empty(output),publication_error()),Just(empty(output))]:
    return Refl()

def initializer_error_releases_fresh_result(output:Bool)->Eq[run(True,empty(output),initializer_error()),Just(empty(output))]:
    return Refl()

def bad_initializer_result_is_cleaned(output:Bool)->Eq[run(True,empty(output),bad_initializer_return()),Just(empty(output))]:
    return Refl()

def no_transfer_into_occupied_destination()->Eq[run(True,empty(True),initialized()),Nothing()]:
    return Refl()

def no_allocator_without_live_method()->Eq[run(True,empty(False),[Open(),Allocator()]),Nothing()]:
    return Refl()

def no_initializer_without_result_owner()->Eq[run(True,empty(False),[Open(),HoldMethod(),Initializer()]),Nothing()]:
    return Refl()

def no_source_ownership_no_admission()->Eq[run(False,empty(False),initialized()),Nothing()]:
    return Refl()

def failure_cannot_drop_result_before_preserving_error()->Eq[run(True,empty(False),[Open(),HoldMethod(),Allocator(),Result(),DropResult()]),Nothing()]:
    return Refl()

def occupied_destination_error_preserves_caller_root()->Eq[run(True,empty(True),destination_error()),Just(empty(True))]:
    return Refl()

def container_keeps_return_owner()->Eq[run(True,empty(False),container()),Just(empty(True))]:
    return Refl()

def empty_container_keeps_return_owner()->Eq[run(True,empty(False),empty_container()),Just(empty(True))]:
    return Refl()

def container_reselected_keeps_return_owner()->Eq[run(True,empty(False),container_reselected()),Just(empty(True))]:
    return Refl()

def container_inherits_again_keeps_return_owner()->Eq[run(True,empty(False),container_inherits_again()),Just(empty(True))]:
    return Refl()

def container_value_error_leaves_no_root(output:Bool)->Eq[run(True,empty(output),container_value_error()),Just(empty(output))]:
    return Refl()

def container_instance_error_releases_the_value(output:Bool)->Eq[run(True,empty(output),container_instance_error()),Just(empty(output))]:
    return Refl()

def container_fill_error_releases_both(output:Bool)->Eq[run(True,empty(output),container_fill_error()),Just(empty(output))]:
    return Refl()

def no_fill_before_the_instance_owns_the_value()->Eq[run(True,empty(False),[Open(),Value(),Fill()]),Nothing()]:
    return Refl()

def no_initializer_result_over_the_value()->Eq[run(True,empty(False),[Open(),Value(),Instance(),LookupInit(),HoldMethod(),Initializer(),InitReturn()]),Nothing()]:
    return Refl()
