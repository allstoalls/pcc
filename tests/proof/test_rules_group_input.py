"""Whole rows for each target, with indices after every constructor binder."""
from __future__ import annotations

from pcc.proof import rules_group_input as gi
from pcc.proof.prelude import Just, No, Nothing, Yes
from pcc.proof.rules_mutual import Build, Family, Mutual, count
from pcc.proof.rules_record_equal import width
from pcc.proof.session import Session
from tests.proof.test_rules import A, L, N, P, S, V
from tests.proof.test_rules_mutual import AT_ZERO, PARITY, PLAIN, SIBLING, typed
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Dec, Eq, Maybe
from pcc.proof.rules_group_input import AllPositive, Inputs, Names, Params, Permitted, check_all, derive, enabled, flag, permission
from pcc.proof.rules_mutual import Group, Results
from pcc.proof.rules_observe import Library
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_equal import width
from pcc.proof.runtime import Nat


def inputs(n: Nat, outer: Terms, lib: Library, g: Group, rs: Results(width(g.params), g.headers, g.constructors)) -> Maybe[Inputs[outer, lib, g]]:
    return derive(n, n, outer, lib, g, rs)


def members(outer: Terms, lib: Library, g: Group, n: Nat, i: Nat, rs: Names[outer, lib, g, n, i]) -> Dec[AllPositive(outer, lib, g, n, i, rs)]:
    return check_all(outer, lib, g, n, i, rs)


def evidence(outer: Terms, lib: Library, g: Group, n: Nat, i: Nat, rs: Params[outer, lib, g, n, i], j: Nat, h: Eq[flag(outer, lib, g, n, i, rs, j), True]) -> Permitted(outer, lib, g, n, i, rs, j):
    return permission(outer, lib, g, n, i, rs, j, h)


def use(outer: Terms, lib: Library, g: Group, n: Nat, i: Nat, rs: Params[outer, lib, g, n, i], j: Nat, h: Permitted(outer, lib, g, n, i, rs, j)) -> Eq[flag(outer, lib, g, n, i, rs, j), True]:
    return enabled(outer, lib, g, n, i, rs, j, h)
'''


def test_checked_tables():
    Session()._check_source("<tables>", "tables", CLAIMS)


def check(g, verdict=Yes):
    d = typed(g)
    assert isinstance(d, Just)
    results = gi.derive(5, 4, row(), row(), g, d.value.right)
    assert isinstance(results, Just)
    inputs = results.value
    assert isinstance(gi.check_all(row(), row(), g, count(g.headers), 0, inputs.names), verdict)
    p = width(g.params)
    return tuple(gi.flag(row(), row(), g, p, 0, inputs.parameters, i) for i in range(p))


def test_indexed_and_mutual_witnesses():
    assert check(AT_ZERO) == check(PARITY) == ()
    assert check(SIBLING, No) == ()
    h = SIBLING.headers
    assert check(Mutual(row(), h, row(Build(0, row(N()), A(V(1), V(2))))), No) == ()
    assert check(Mutual(row(), h, row(Build(0, row(A(V(0), V(1))), A(V(1), N())))), No) == ()


def test_permissions_cover_later_domains_and_result_indices():
    assert check(Mutual(row(S(0), V(0)), row(PLAIN), row())) == (False, True)
    assert check(Mutual(row(S(0)), row(PLAIN, Family(row(V(0)), 0)), row())) == (False,)
    assert check(Mutual(row(S(0)), row(Family(row(S(0)), 1)), row(
        Build(0, row(), A(A(V(1), V(0)), V(0))),
    ))) == (False,)
    assert check(Mutual(row(S(0), A(L(S(0), N()), V(0))), row(PLAIN), row())) == (True, True)


def test_one_negative_sibling_blocks_the_shared_position():
    good = Build(0, row(V(0)), A(V(2), V(1)))
    bad = Build(1, row(P(V(0), N())), A(V(3), V(1)))
    assert check(Mutual(row(S(0)), row(PLAIN, PLAIN), row(good))) == (True,)
    assert check(Mutual(row(S(0)), row(PLAIN, PLAIN), row(good, bad))) == (False,)


def test_depth_failure_has_no_verdict():
    assert gi.derive(0, 3, row(), row(), AT_ZERO, typed(AT_ZERO).value.right) == Nothing()
