"""Use identical de Bruijn groups for extraction and actual kernel admission."""
from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_extraction as ex
from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Kernel, KernelError
from pcc.proof.prelude import Cons, Just, No, Nothing, Yes
from pcc.proof.recheck import recheck
from pcc.proof.rules_extraction_examples import BAD, FAM, NEG, ROLL, TREE
from pcc.proof.rules_group_input import flag
from pcc.proof.rules_mutual import Build, Family, Mutual
from pcc.proof.session import CheckError, Session
from pcc.proof.terms import App, Const, Lam, Pi, Sort, Var
from tests.proof.kernel_dsl import C, data
from tests.proof.test_rules import A, L, N, P, S, V, Z, to_core
from tests.proof.test_rules_mutual import AT_ZERO, INDEXED, PARITY, PLAIN, SIBLING
from tests.proof.test_rules_record_check import row

CLAIMS = '''
from pcc.proof.prelude import Maybe
from pcc.proof.rules_extraction import Groups, Judgment, State, extract, replay
from pcc.proof.rules_mutual import Group
from pcc.proof.runtime import Nat


def previous(depth: Nat, fuel: Nat, gs: Groups) -> Maybe[State[gs]]:
    return replay(depth, fuel, gs)


def raw(depth: Nat, fuel: Nat, gs: Groups, g: Group) -> Maybe[Judgment[gs, g]]:
    return extract(depth, fuel, gs, g)
'''


def test_only_raw_declarations_and_search_limits_are_required():
    Session()._check_source("<raw>", "raw", CLAIMS)


def test_a_prior_permission_cannot_be_substituted_without_its_proof():
    text = Path(ex.__file__).read_text()
    old = "publish(s.ctx, s.library, g, inputs.parameters)"
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<forged>", "forged", text.replace(
            old, "extend(s.library, width(g.params), g.headers, lambda i: True)"
        ))


def entries(xs):
    while isinstance(xs, Cons):
        yield xs.head
        xs = xs.tail


def close(t, names, depth):
    """Turn signature slots into constants. Preserve all actual local binders."""
    match t:
        case Var(i) if i >= depth:
            return Const(names[i - depth])
        case App(f, x):
            return App(close(f, names, depth), close(x, names, depth))
        case Pi(name, a, b):
            return Pi(name, close(a, names, depth), close(b, names, depth + 1))
        case Lam(name, a, b):
            return Lam(name, close(a, names, depth), close(b, names, depth + 1))
        case _:
            return t


def wrap(ds, t, names, start):
    for i, a in reversed(list(enumerate(ds, start))):
        t = Pi("x", close(to_core(a), names, i), t)
    return t


def declare(k, previous, g, number):
    params = list(entries(g.params))
    heads = list(entries(g.headers))
    names = [f"G{number}_{i}" for i in range(len(heads))]
    cases = [[] for _ in heads]
    for i, c in enumerate(entries(g.constructors)):
        fields = list(entries(c.fields))
        signature = names + previous
        result = close(to_core(c.result), signature, len(params) + len(fields))
        body = wrap(fields, result, signature, len(params))
        cases[c.owner].append((f"mk{number}_{i}", wrap(params, body, previous, 0)))
    k.add_families([
        (name, wrap(params + list(entries(h.indices)), Sort(h.level), previous, 0), cs)
        for name, h, cs in zip(names, heads, cases, strict=True)
    ], len(params))
    return names + previous


def compare(g, expected, *history):
    prior = row(*reversed(history))
    answer = ex.extract(8, 4, prior, g)
    assert isinstance(answer, Just)
    judgment = answer.value
    assert isinstance(judgment.decision, Yes if expected else No)
    k = Kernel()
    data(k, "Nat", [], [], [("zero", [], []), ("suc", [("n", C("Nat"))], [])])
    names = []
    for i, older in enumerate(history):
        names = declare(k, names, older, i)
    before = list(k.accepted)
    if expected:
        names = declare(k, names, g, len(history))
        p = len(list(entries(g.params)))
        flags = tuple(flag(judgment.state.ctx, judgment.state.library, g, p, 0, judgment.inputs.parameters, i) for i in range(p))
        for name in names[:len(list(entries(g.headers)))]:
            assert k.sig.datas[name].positive == flags
    else:
        with pytest.raises(KernelError, match="positively|negatively|own index|changes a parameter"):
            declare(k, names, g, len(history))
        assert k.accepted == before
    second = recheck(certificate_lines(k)).checker
    for name in names:
        assert tuple(second.families[name].positive) == k.sig.datas[name].positive
    return judgment


BOX = Mutual(row(S(0)), row(PLAIN), row(Build(0, row(V(0)), A(V(2), V(1)))))
CONTRA = Mutual(row(S(0)), row(PLAIN), row(Build(0, row(P(V(0), N())), A(V(2), V(1)))))
DEPENDENT = Mutual(row(S(0), P(V(0), S(0))), row(PLAIN), row(
    Build(0, row(V(1), A(V(1), V(0))), A(A(V(4), V(3)), V(2))),
))


def nested(t):
    return Mutual(row(), row(PLAIN), row(Build(0, row(t), V(1))))


def test_original_contrasts_are_now_resolved():
    assert ROLL == AT_ZERO and BAD == SIBLING
    compare(ROLL, True)
    compare(BAD, False)


@pytest.mark.parametrize("g, expected", [
    (PARITY, True),
    (Mutual(row(), row(PLAIN, PLAIN), row(Build(1, row(P(V(0), N())), V(2)))), False),
    (Mutual(row(), SIBLING.headers, row(Build(0, row(), A(V(0), A(L(S(0), N()), V(1)))))), True),
    (Mutual(row(), SIBLING.headers, row(Build(0, row(A(V(0), V(1))), A(V(1), N())))), False),
    (Mutual(row(S(0)), row(PLAIN, PLAIN), row(Build(0, row(A(V(2), N())), A(V(2), V(1))))), False),
    (Mutual(row(S(0)), row(Family(row(V(0)), 0), PLAIN), row()), True),
    (Mutual(row(S(0)), row(Family(row(S(0)), 1)), row(Build(0, row(), A(A(V(1), V(0)), V(0))))), True),
    (Mutual(row(S(0), V(0)), row(PLAIN), row()), True),
    (Mutual(row(S(0)), row(PLAIN, PLAIN), row(
        Build(0, row(V(0)), A(V(2), V(1))), Build(1, row(P(V(0), N())), A(V(3), V(1))),
    )), True),
    (Mutual(row(), row(INDEXED), row()), True),
])
def test_declarations(g, expected):
    compare(g, expected)


@pytest.mark.parametrize("g, expected, history", [
    (TREE, True, (FAM,)), (NEG, False, (FAM,)),
    (nested(A(V(1), V(0))), True, (BOX,)),
    (nested(A(V(1), V(0))), False, (CONTRA,)),
    (nested(A(V(2), V(0))), False, (CONTRA, BOX)),
    (nested(A(V(1), A(V(2), V(0)))), True, (BOX, BOX)),
    (nested(A(A(V(1), N()), L(N(), V(1)))), True, (DEPENDENT,)),
    (nested(A(A(V(1), N()), L(N(), P(V(1), N())))), False, (DEPENDENT,)),
    (nested(A(A(V(1), V(0)), L(V(0), V(1)))), False, (DEPENDENT,)),
])
def test_older_permissions_come_from_their_declarations(g, expected, history):
    compare(g, expected, *history)


def test_no_decision_on_bad_formation_missing_history_or_resource_exhaustion():
    assert ex.extract(0, 4, row(), ROLL) == Nothing()
    assert ex.extract(4, 0, row(FAM), TREE) == Nothing()
    assert ex.extract(4, 4, row(), TREE) == Nothing()
    assert ex.extract(4, 4, row(BAD), ROLL) == Nothing()
    assert ex.extract(4, 4, row(), Mutual(row(), row(PLAIN), row(Build(0, row(), Z())))) == Nothing()
