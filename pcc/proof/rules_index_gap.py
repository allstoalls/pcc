"""Why unindexed references and implicit constructor results do not suffice."""
from __future__ import annotations

from pcc.proof.prelude import Empty, Eq, Just, Nil, Refl, absurd
from pcc.proof.rules_inductive import PositiveFields
from pcc.proof.rules_inductive_ref import Positive, accepts_field
from pcc.proof.rules_normal import NeApp, NeVar, NfNeutral, NfZero
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_record_scan import contradiction
from pcc.proof.rules_terms import App, Var, Zero
from pcc.proof.runtime import Nat, impossible


def applied(h: Positive(0, 0, App(Var(0), Zero()))) -> Empty:
    """The old reference with no parameters is just D. It misses D zero."""
    return contradiction(accepts_field(0, 0, App(Var(0), Zero()), NfNeutral(NeApp(NeVar(), NfZero())), h))


def no_index(i: Nat, e: Eq[i < 0, True]) -> Empty:
    return impossible(e)


def empty_fields() -> PositiveFields[0, Nil()]:
    return lambda i: lambda lt: absurd(no_index(i, lt))


def in_result() -> Eq[occurrence(1, Just(App(Var(0), Var(1)))), True]:
    """B A mentions A even though the constructor has no fields."""
    return Refl()
