"""ABI guardrails for source-level linear-scan experiments."""

import itertools

import pytest

from scripts.tune_scan import algorithms as alg, check


def test_every_generated_scan_agrees_with_the_production_allocator():
    answers = check.references(check.edges())
    hashes = set()
    for choices in itertools.product(*alg.CHOICES.values()):
        scan = alg.Scan(*choices)
        if alg.legal(scan):
            check.validate(alg.materialize(scan), answers)
            hashes.add(alg.source(scan))
    assert len(hashes) == 216
    assert alg.source(alg.Scan()) == alg.SOURCE
    with pytest.raises(ValueError, match="unsupported"):
        alg.materialize(alg.Scan(free="injected()"))


def test_reject_an_unavailable_register_and_an_unsafe_same_position_rule():
    def broken(kernel, tasks, hints, pool):
        saved = alg.ORIGINAL(kernel, tasks, hints, pool)
        if tasks:
            kernel.set_value_register(tasks[0][2], 18)
        return saved

    with pytest.raises(ValueError, match="differs"):
        check.validate(broken, check.references(check.edges()))
    case = check.Job([(0, 4, 0, False), (4, 9, 1, False)], {0: 0, 1: 0}, ())
    assert case.evaluate(alg.ORIGINAL)[1] == [0, 0]
    with pytest.raises(ValueError, match="distinct"):
        check.Job(case.intervals * 2, {}, ()).evaluate(alg.ORIGINAL)
