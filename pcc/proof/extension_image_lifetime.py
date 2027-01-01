"""A successfully opened native image retains its owner after failure."""
from __future__ import annotations
from pcc.proof.runtime import Bool,Nat,rewrite,linear
from pcc.proof.prelude import Eq,Refl
from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collection import or_right
from pcc.proof.extension_image_lifetime_source import NoOpen,FailedOpen,Owner,acquire_owner,after_lookup,retained,publish_list,module_search_visible,live_image_references

def no_metadata_no_open(opened:Bool,handle:Nat)->Eq[
        acquire_owner(False,False,opened,handle),NoOpen()]:
    return Refl()

def open_failure_private_only(handle:Nat)->Eq[
        acquire_owner(False,True,False,handle),FailedOpen()]:
    return Refl()

def successful_open_retained(handle:Nat,found:Bool)->Eq[
        retained(after_lookup(acquire_owner(False,True,True,handle),found)),True]:
    return Refl()

def retry_retains_same_handle(handle:Nat,found:Bool)->Eq[
        after_lookup(acquire_owner(True,False,False,handle),found),Owner(handle)]:
    return Refl()

def contains_handle(handles:list[Nat],h:Nat)->Bool:
    match handles:
        case []:return False
        case [head,*rest]:return head==h or contains_handle(rest,h)

def published_handle_present(handle:Nat,old:list[Nat])->Eq[contains_handle(publish_list(handle,old),handle),True]:
    return rewrite(nat_eq_refl(handle),Refl())

def old_handle_still_present(handle:Nat,old:list[Nat],prior:Nat,member:Eq[contains_handle(old,prior),True])->Eq[
        contains_handle(publish_list(handle,old),prior),True]:
    return or_right(handle==prior,contains_handle(old,prior),member)

def failed_symbol_not_search_site(prepared:Bool)->Eq[module_search_visible(False,prepared),False]:
    return Refl()

def failed_code_owner_not_search_site()->Eq[module_search_visible(True,False),False]:
    return Refl()

def image_mapping_not_retired(other:Nat)->Eq[0<live_image_references(other),True]:
    return linear()

def balanced_external_closes_preserve_image(other:Nat,closed:Nat,bounded:Eq[closed<=other,True])->Eq[
        0<live_image_references(other)-closed,True]:
    return linear(bounded)

def balanced_external_closes_preserve_reference_accounting(other:Nat,closed:Nat,bounded:Eq[closed<=other,True])->Eq[
        live_image_references(other)-closed,live_image_references(other-closed)]:
    return linear(bounded)
