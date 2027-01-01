"""Compare the judgments with callbacks captured from real kernel declarations."""
from __future__ import annotations

import pytest

from pcc.proof import rules_correspondence as bridge
from pcc.proof import rules_strict_group
from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Kernel
from pcc.proof.prelude import Just, Yes
from pcc.proof.recheck import recheck
from pcc.proof.rules_extraction import extract
from pcc.proof.rules_group_input import flag
from pcc.proof.rules_mutual import Build, Family, Mutual, count
from pcc.proof.rules_record_equal import width
from pcc.proof.session import Session
from tests.proof.kernel_dsl import C, data
from tests.proof.test_rules import A, L, N, P, S, V
from tests.proof.test_rules_extraction import BOX, DEPENDENT, declare, entries, nested
from tests.proof.test_rules_mutual import PARITY, PLAIN
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Eq, Just, bnot
from pcc.proof.rules_correspondence import Corresponding, SameDecisions, Tables, quoted_hit, simulation
from pcc.proof.rules_extraction import Groups, Judgment
from pcc.proof.rules_locations import address, clear
from pcc.proof.rules_mutual import Group
from pcc.proof.rules_normal import Normal
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_terms import Term
from pcc.proof.runtime import Nat


def agree(gs: Groups, g: Group, d: Judgment[gs, g], names: Tables, params: Tables,
          h: Corresponding[gs, g, d, names, params]) -> SameDecisions[gs, g, d, names, params]:
    return simulation(gs, g, d, names, params, h)


def primitive(d: Nat, i: Nat, t: Term, k: Term, v: Term, path: Pars[t, k], core: Normal[k], run: Pars[t, v], quoted: Normal[v]) -> Eq[
    occurrence(i, Just(k)), bnot(clear(d, address(d, i), v))
]:
    return quoted_hit(d, i, t, k, v, path, core, run, quoted)
'''


def test_proved_result_and_permission_equations():
    Session()._check_source("<machine>", "machine", CLAIMS)


class Capture(Kernel):
    def __init__(self):
        super().__init__()
        self.views = []

    def _check_constructor(self, *args):
        con, view = super()._check_constructor(*args)
        self.views.append(view)
        return con, view


@pytest.mark.parametrize("history,g", [
    ([], PARITY),
    ([], Mutual(row(), row(PLAIN), row(Build(0, row(P(N(), P(N(), V(2)))), V(1))))),
    ([], Mutual(row(S(0), V(0)), row(PLAIN, PLAIN), row())),
    ([], Mutual(row(S(0)), row(Family(row(V(0)), 0), PLAIN), row())),
    ([], Mutual(row(S(0)), row(PLAIN, PLAIN), row(
        Build(1, row(P(V(0), N())), A(V(3), V(1))), Build(0, row(V(0)), A(V(2), V(1))),
    ))),
    ([BOX, BOX], nested(A(V(1), A(V(2), V(0))))),
    ([DEPENDENT], nested(A(A(V(1), N()), L(N(), V(1))))),
])
def test_actual_tables(monkeypatch, history, g):
    k = Capture()
    data(k, "Nat", [], [], [("zero", [], []), ("suc", [("n", C("Nat"))], [])])
    names = []
    for i, group in enumerate(history):
        names = declare(k, names, group, i)
    k.views.clear()
    recorded = []
    native = rules_strict_group.parameter

    def capture(m, later, n, cs):
        recorded.append(bridge.Observed(n, cs, m, later))
        return native(m, later, n, cs)

    # Extraction also uses the checked parameter rule. Capture only the live run.
    with monkeypatch.context() as patch:
        patch.setattr(rules_strict_group, "parameter", capture)
        names = declare(k, names, g, len(history))
    result = extract(6, 4, row(*reversed(history)), g)
    assert isinstance(result, Just)
    d = result.value

    def table(i):
        return bridge.Observed(len(k.views), lambda j: k.views[j](names[i]), 0, lambda j: False)

    assert len(k.views) == len(list(entries(g.constructors)))
    assert bridge.accepted(count(g.headers), 0, table) == isinstance(d.decision, Yes)
    p = width(g.params)
    assert len(recorded) == p
    expected = tuple(flag(d.state.ctx, d.state.library, g, p, 0, d.inputs.parameters, i) for i in range(p))
    assert tuple(bridge.enabled(t) for t in recorded) == expected
    replay = recheck(certificate_lines(k)).checker
    for name in names[:count(g.headers)]:
        assert k.sig.datas[name].positive == tuple(replay.families[name].positive) == expected
