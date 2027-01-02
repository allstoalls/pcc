"""Selected actual list/tuple metadata retirement after handled slot visit.

If the actual tag is list (5) or tuple (7), the real routine writes the
length at byte 16 to zero then returns. The actual caller performs this
after the slot visitor reports handled. Other metadata branches (dict,
set, vthread channel) are not this projection.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,Int,nonneg
from pcc.proof.prelude import Unit
from pcc.proof.memory import Memory,At,Count,Out,store


def list_tuple_metadata(m:Memory,obj:Nat)->Out[Unit]:
    return store(m,At(obj,0),16,Count(nonneg(0)))
