"""Array and binder representations of field and group observations."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_simulation as sim
from pcc.proof.prelude import Refl
from pcc.proof.rules_strict import Other, Through, Unused, accepts
from pcc.proof.session import CheckError, Session

CLAIMS = '''
from pcc.proof.prelude import Eq, Refl
from pcc.proof.rules_simulation import Correspond, Domains, End, Missing, Open, Products, Related, group_result, permission, result
from pcc.proof.rules_strict import Through, Unused, View, accepts
from pcc.proof.rules_strict_group import Constructors, group, parameter
from pcc.proof.runtime import Bool, Fn, Nat


def simulate(a: View, b: View, h: Related[a, b]) -> Eq[accepts(a), accepts(b)]:
    return result(a, b, h)


def constructors(n: Nat, m: Nat, xs: Constructors, ys: Constructors, h: Correspond[n, m, xs, ys]) -> Eq[group(n, xs), group(m, ys)]:
    return group_result(n, m, xs, ys, h)


def shared(n: Nat, m: Nat, xs: Constructors, ys: Constructors, h: Correspond[n, m, xs, ys],
           i: Nat, j: Nat, a: Fn[Nat, Bool], b: Fn[Nat, Bool], later: Domains[i, j, a, b]) -> Eq[
    parameter(i, a, n, xs), parameter(j, b, m, ys)
]:
    return permission(n, m, xs, ys, h, i, j, a, b, later)


def second() -> Related[
    Through(1, lambda i: False, Through(1, lambda i: True, Unused())), Through(2, lambda i: i == 1, Unused())
]:
    return Products(Open(Refl(), Open(Refl(), End(Missing()))))
'''


def test_checked_simulation():
    Session()._check_source("<simulation>", "simulation", CLAIMS)


def test_skipping_the_first_domain_breaks_the_simulation():
    text = Path(sim.__file__).read_text()
    old = "domain: Eq[x(0), ds(0)]"
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<skip>", "skip", text.replace(old, "domain: Eq[x(0), ds(1)]"))


def test_all_positions_including_the_last_domain():
    for n in range(7):
        for hit in range(n + 1):
            for end, h in [(Unused(), sim.Missing()), (Other(), sim.Stuck())]:
                core = end
                steps = sim.End(h)
                for i in reversed(range(n)):
                    core = Through(1, lambda _, i=i: hit == i, core)
                    steps = sim.Open(Refl(), steps)
                machine = Through(n, lambda j: j == hit, end)
                assert accepts(core) == accepts(machine) == (hit == n and isinstance(end, Unused))
                assert sim.result(core, machine, sim.Products(steps)) == Refl()
