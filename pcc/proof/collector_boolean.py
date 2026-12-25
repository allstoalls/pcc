"""Shared Boolean proof facts without importing a collector traversal."""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool


def and_right_false(a: Bool, b: Bool, e: Eq[b, False]) -> Eq[a and b, False]:
    match a:
        case True:
            return e
        case False:
            return Refl()
