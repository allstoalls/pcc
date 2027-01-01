"""The formal parameters are present all the way to the old type's slot."""
from __future__ import annotations

from pcc.proof import rules_kind_prefix as prefix
from pcc.proof.prelude import Just, Tt
from pcc.proof.rules_check import lookup
from pcc.proof.rules_extraction import replay
from pcc.proof.rules_group_input import frame
from pcc.proof.rules_mutual import Mutual
from pcc.proof.rules_observe import Local, Prior, Sibling, role, under
from pcc.proof.session import Session
from tests.proof.test_rules import N, S
from tests.proof.test_rules_extraction import BOX, DEPENDENT
from tests.proof.test_rules_mutual import PLAIN
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.rules_extraction import Groups, State
from pcc.proof.rules_group_input import frame
from pcc.proof.rules_kind_prefix import Correct, enter, history, initial
from pcc.proof.rules_mutual import Group
from pcc.proof.rules_observe import under
from pcc.proof.rules_record import Terms
from pcc.proof.runtime import Nat


def covered(gs: Groups, s: State[gs], g: Group, i: Nat, more: Terms) -> Correct[under(frame(s.ctx, s.library, g, i), more)]:
    return enter(frame(s.ctx, s.library, g, i), initial(s.ctx, s.library, history(gs, s.ctx, s.library, s.history), g, i), more)
'''


def test_signature_proof():
    Session()._check_source("<prefix>", "prefix", CLAIMS)


def test_locate_after_multiple_groups_fields_and_parameters():
    gs = row(BOX, DEPENDENT)
    s = replay(5, 4, gs).value
    g = Mutual(row(S(0)), row(PLAIN, PLAIN), row())
    f = frame(s.ctx, s.library, g, 1)
    fresh = row(N(), N())
    inner = under(f, fresh)
    seen = prefix.history(gs, s.ctx, s.library, s.history)
    d = prefix.enter(f, prefix.initial(s.ctx, s.library, seen, g, 1), fresh)
    for i, expected in enumerate([Local, Local, Local, Sibling, Sibling, Prior, Prior]):
        at = lookup(inner.ctx, i)
        assert isinstance(at, Just)
        assert isinstance(role(inner, i), expected)
        assert d(i)(at.value.witness)(at.value.proof) == Tt()
    assert role(inner, 5).params == 1 and role(inner, 6).params == 2
