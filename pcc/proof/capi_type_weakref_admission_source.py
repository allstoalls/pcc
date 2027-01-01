"""Source-bound tag-zero weakref acceptance for live type objects."""
from __future__ import annotations
from pcc.proof.runtime import Bool


def is_type(null:Bool,tagged:Bool,static:Bool,compiled:Bool,registered:Bool)->Bool:
    return not (null or tagged) and (static or compiled or registered)


def admits_zero_tag(tagged:Bool,none:Bool,static:Bool,compiled:Bool,registered:Bool)->Bool:
    return not tagged and not none and is_type(False,tagged,static,compiled,registered)
