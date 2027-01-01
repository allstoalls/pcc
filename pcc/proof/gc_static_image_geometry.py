"""The exact ASCII image object's 48-byte extent lies in its global table.

The existing shared-text extraction validates the actual 129 six-word
headers and payloads. The caller must select an admitted place; the
runtime image must remain loaded. This is separate from collector-owned
dynamic storage and from unloadable compiler-library literals.
"""
from __future__ import annotations
from pcc.proof.runtime import Nat,linear
from pcc.proof.prelude import Eq

def image_extent(place: Nat,admitted: Eq[place<129,True])->Eq[
        place*48+48<=129*48,True]:
    return linear(admitted)

def disjoint_image_cells(a: Nat,b: Nat,ordered: Eq[a<b,True])->Eq[
        a*48+48<=b*48,True]:
    return linear(ordered)
