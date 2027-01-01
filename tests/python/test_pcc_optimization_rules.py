"""Check the boundary from the observed Python workload to a native trial."""

import argparse
from copy import deepcopy
import json

import pytest

from pcc.ir.eqsat.certificate import check, certificate
from pcc.ir.structured.interpreter import execute
from scripts import pcc_expression_trials as timing
from scripts import pcc_optimization_plan as plan
from scripts import pcc_optimization_rules as rules
from scripts import pcc_optimization_trials as trials


@pytest.fixture(scope="module")
def example():
    return rules.project(rules.EXAMPLE.read_text(), "delta"), rules.read_rules(rules.RULES)


def test_observed_workload():
    profile = rules.observe(rules.EXAMPLE, "sweep")
    assert profile["answer"] == 47972352
    assert [(r["function"], r["calls"]) for r in profile["functions"]] == [
        ("delta", 65536), ("span", 256),
    ]


def test_checked_winner_and_replay(example):
    fn, proposals = example
    report, result = rules.search(fn, proposals)
    assert [r["cost"] for r in report["trials"]] == [3, 2, 2]
    assert report["selected"] == 1
    assert check(fn, result, certificate(fn))
    assert rules.search(fn, proposals, replay=json.loads(json.dumps(report)))[1] == result
    for args in ((0, 0, 1, -2), (-1, 3, 7, 0), ((1 << 63) - 1, -(1 << 63), 7, -3)):
        assert execute(fn, args) == execute(result, args)
    changed = deepcopy(report)
    changed["trials"][2]["cost"] = 1
    with pytest.raises(ValueError, match="mismatch"):
        rules.search(fn, proposals, replay=changed)


def test_reversed_sign_and_malformed_proposals_cannot_reach_emitter(example, monkeypatch):
    fn, proposals = example
    monkeypatch.setattr(plan, "_emit", lambda _: pytest.fail("emitted unproved code"))
    args = argparse.Namespace(function="delta", rounds=timing.GRID)
    for rhs, error in [
        (["mul", ["sub", "j", "i"], "stride"], "rule proof"),
        (["call", "i", "j"], "binary arithmetic"),
        (["sub", "i", "other"], "unbound"),
        ("__import__('os')", "invalid name"),
    ]:
        bad = dict(proposals[0], replace=rhs)
        with pytest.raises(ValueError, match=error):
            rules.search(fn, [proposals[0], bad])
    if timing.sys.platform == "darwin" and timing.platform.machine() == "arm64":
        with pytest.raises(ValueError, match="rule proof"):
            timing.prepare(args, "", fn, [dict(proposals[0], replace="i")])


def test_rule_is_parametric_and_matches_inside_a_return(example):
    _, proposals = example
    prefix = "import pcc\ndef f(a: pcc.i64, b: pcc.i64, c: pcc.i64, d: pcc.i64) -> pcc.i64:\n    return "
    fn = rules.project(prefix + "d * ((a + b) - (a + c))\n", "f")
    result = rules.substitute(fn, proposals[1])
    assert [op.opcode for op in result.operations[4:]] == ["sub", "mul"]
    other = rules.project(prefix + "(a + b) - (d + c)\n", "f")
    assert rules.substitute(other, proposals[1]) == other
    with pytest.raises(ValueError, match="rule proof"):
        rules.substitute(other, dict(proposals[1], replace="base"))


def test_structural_limits_and_ordinary_python_are_preserved(example):
    fn, proposals = example
    with pytest.raises(ValueError, match="ordinary int|pcc.i64"):
        rules.project("def f(x: int) -> int:\n    return x + x\n", "f")
    tree = "i"
    for _ in range(9):
        tree = ["sub", tree, "i"]
    with pytest.raises(ValueError, match="too deep"):
        rules.substitute(fn, dict(proposals[0], replace=tree))
    with pytest.raises(ValueError, match="one to eight"):
        rules.search(fn, proposals * 5)


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_rebuild_and_replay_measured_inputs(example):
    fn, proposals = example
    text = rules.EXAMPLE.read_text()
    args = argparse.Namespace(function="delta", rounds=timing.GRID, pairs=5)
    inputs, binaries = timing.prepare(args, text, fn, proposals)
    for arm in trials.ARMS:
        for image in binaries[arm].values():
            assert plan._execute(image)["returncode"] == 0
    assert inputs["answers"]["elapsed_ns_n"] == 47972352 - 256 * 2048
    # Synthetic observations exercise selection only. The images above ran.
    config = dict(inputs, case="expression", rounds=args.rounds, pairs=5, metrics=list(timing.SIZES))
    attempts = []
    for pair in range(5):
        order = trials.order("expression", pair)
        rows = {arm: dict.fromkeys(timing.SIZES, 80 if arm == "trial" else 100) for arm in order}
        for arm in rows:
            rows[arm].update(answers=inputs["answers"], images=inputs["arms"][arm], exit_codes=[0]*3)
        attempts.append(dict(pair=pair, order=order, rows=rows, preflight=[1, 2, 3],
                             load=[dict(case=arm, background_percent=4) for arm in order]))
    report = dict(schema=trials.SCHEMA, plan=config, attempts=attempts,
                  evidence_sha256=trials.digest([config, attempts]),
                  result=trials.evaluate(config, attempts))
    assert timing.replay(args, text, fn, proposals, report)["selected"] == "trial"
    with pytest.raises(ValueError, match="source_sha256"):
        timing.replay(args, text + "\n", fn, proposals, report)
    with pytest.raises(ValueError, match="selection differs"):
        trials.audit(dict(report, result={"selected": "base"}))
    attempts[0]["rows"]["trial"]["exit_codes"][0] = 1
    with pytest.raises(ValueError, match="expression work"):
        trials.evaluate(config, attempts)
