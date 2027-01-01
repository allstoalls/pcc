"""A tag-zero registered type token is not the singleton None."""
from __future__ import annotations
from pcc.proof.runtime import Bool
from pcc.proof.prelude import Eq,Refl
from pcc.proof.capi_type_weakref_admission_source import admits_zero_tag


def none_refused(static:Bool,compiled:Bool,registered:Bool)->Eq[
        admits_zero_tag(False,True,static,compiled,registered),False]:
    return Refl()


def tagged_refused(none:Bool,static:Bool,compiled:Bool,registered:Bool)->Eq[
        admits_zero_tag(True,none,static,compiled,registered),False]:
    return Refl()


def other_tag_zero_refused()->Eq[admits_zero_tag(False,False,False,False,False),False]:
    return Refl()


def registered_token_admitted()->Eq[admits_zero_tag(False,False,False,False,True),True]:
    return Refl()


def static_type_admitted(compiled:Bool,registered:Bool)->Eq[admits_zero_tag(False,False,True,compiled,registered),True]:
    return Refl()


def compiled_type_admitted(registered:Bool)->Eq[admits_zero_tag(False,False,False,True,registered),True]:
    return Refl()
