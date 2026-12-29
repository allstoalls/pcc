"""Prove the source-slot encoding used by Python keyword calls."""

from pathlib import Path

import pytest

from pcc.proof import eqsat_call as model
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively


PROOF = Path(model.__file__)


def test_keyword_vector_theorem():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))


def test_switching_names_and_values_is_not_a_proof():
    source = PROOF.read_text()
    ordered = "append(pos, append(named, names))"
    assert source.count(ordered) == 1
    changed = source.replace(ordered, "append(pos, append(names, named))")
    with pytest.raises(CheckError) as failure:
        Session()._check_source(str(PROOF), "pcc.proof.eqsat_call", changed)
    assert failure.value.line > source[:source.index("def same_call(")].count("\n")


def test_every_admitted_arity_recovers_the_original_call_and_rejects_substitutions():
    def observe(xs):
        return lambda ys: lambda zs: (xs, ys, zs)

    for n in range(10):
        for k in range(10):
            pos = list(range(n))
            named = list(range(n, n + k))
            names = list(range(n + k, n + k + k))
            words = pos + named + names
            counts = n + 256 * k
            assert model.accepts(pos, named, names, words, counts) == (k > 0 and n + k <= 8)
            assert model.slots(observe, words, counts) == (pos, named, names)
            assert not model.accepts(pos, named, names, words, counts + 1)
            assert not model.accepts(pos, named, names, words[:-1], counts)
            assert not model.accepts(pos, named, names, pos + names + named, counts)


def test_first_merge_cannot_discard_entries_or_change_the_call_target():
    for inputs in ([0], [0, 1]):
        order = [len(inputs), *inputs]
        assert model.accepts_first([], inputs, order)
        assert not model.accepts_first([9], inputs, order)
        assert not model.accepts_first([], inputs, inputs)
        assert not model.accepts_first([], inputs, list(reversed(order)))
        assert model.first_merge(lambda xs: lambda ys: (xs, ys), len(inputs), order) == ([], inputs)
    source = PROOF.read_text()
    check = "same(base, []) and same(order, [length(inputs), *inputs])"
    assert source.count(check) == 1
    changed = source.replace(check, "same(order, [length(inputs), *inputs])")
    with pytest.raises(CheckError) as failure:
        Session()._check_source(str(PROOF), "pcc.proof.eqsat_call", changed)
    assert failure.value.line > source[:source.index("def same_first_merge(")].count("\n")
