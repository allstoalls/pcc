"""Offline selection and the separation between teacher, policy and checker."""

from copy import deepcopy
import json

import pytest

from pcc.ir.eqsat.certificate import certificate, check
from pcc.ir.structured.interpreter import execute
from scripts import pcc_optimization_plan as plan, pcc_tune
from scripts.tune_evolution import campaign, corpus, engine, learn, native


def program(expr):
    return corpus.parse("case.py", corpus.HEADER + expr + "\n", plan.TARGET)


@pytest.fixture(scope="module")
def cases(tmp_path_factory):
    directory = tmp_path_factory.mktemp("fixtures") / "dev"
    corpus.generate(directory, 321, 10)
    return corpus.load(directory, plan.TARGET)


def test_counterfactual_forks_and_rollback(cases):
    scorer = engine.compile_score(engine.FIXED)
    case = next(task for task in cases if len(engine.plan(task.state, scorer)[1]["trace"]) > 0)
    state = case.state
    before = deepcopy(state)
    result, record = engine.plan(state, scorer)
    assert check(state.original, result, state.proof)
    for factor, features, score in record["trace"][0]["options"]:
        alternative, evidence = engine.plan(state, scorer, force_first=factor)
        assert check(state.original, alternative, state.proof)
        assert evidence["trace"][0]["choice"] == factor
        assert len(evidence["trace"]) <= engine.PARTITIONS
        assert engine.score(scorer, features) == score
    assert state == before
    assert engine.plan(state, scorer) == (result, record)
    with pytest.raises(ValueError, match="counterfactual"):
        engine.plan(state, scorer, force_first=99)
    with pytest.raises(ValueError, match="whole-expression"):
        state.verify_choice(program("a").state.original)


@pytest.mark.parametrize("expr", [
    "a-a", "b-(a+b)", "a*b + a*c - (a*b + a*c)", "a*b*b*b + b*a - b*b*b + d",
    "(a-b)*(b-c)*(c-d)", "a*9223372036854775807+a", "a+a+a+a - 7", "0",
])
def test_reconstruction_on_boundaries(expr):
    case = program(expr)
    for tree in ("uses", "negative", ["sub", "degree", "pairs"]):
        selected, _ = engine.plan(case.state, engine.compile_score(tree))
        assert check(case.state.original, selected, case.state.proof)
        for inputs in corpus.EDGES:
            assert execute(case.state.original, inputs) == execute(selected, inputs)


def test_the_policy_can_optimize_its_own_successor():
    tree = ["sub", ["mul", "uses", "degree"], ["mul", "degree", "uses"]]
    raw = engine.compile_score(tree)
    result, receipt = engine.improve_scorer(tree, engine.compile_score("degree"), plan.TARGET)
    assert check(raw, result, certificate(raw))
    assert receipt["raw"] > receipt["final"] == 0
    assert engine.score(result, tuple(range(8))) == 0
    for bad in ("case_id", ["eval", "uses", "negative"], 47, None):
        with pytest.raises(ValueError):
            engine.compile_score(bad)
    nested = "uses"
    for _ in range(engine.MAX_POLICY_OPS + 1):
        nested = ["add", nested, "uses"]
    with pytest.raises(ValueError, match="oversized"):
        engine.compile_score(nested)


def test_both_policies_can_choose_either_sign_under_the_same_budget(cases):
    state = program("d-a*b-a*c").state
    for policy in (engine.SECOND, ["sub", "uses", "negative"]):
        scorer = engine.compile_score(policy)
        for action in (0, ~0):
            result, info = engine.choose(state, scorer, force_first=action)
            assert check(state.original, result, state.proof)
            assert info["trace"][0]["choice"] == action
            assert {item[0] for item in info["trace"][0]["options"]} == {0, ~0}
        for case in cases:
            selected, info = engine.choose(case.state, scorer)
            assert info["cost"] == min(info["first_cost"], info["second_cost"])
            assert info["cost"] == native.loop_work(selected)
            assert info["cost"] <= native.loop_work(case.state.incumbent)
            assert max(len(info["first_trace"]), len(info["trace"])) <= engine.PARTITIONS
            assert info["selected"] == int(info["second_cost"] < info["first_cost"])


def test_loop_cost_is_bound_to_a_single_straight_line_iteration():
    assembly = ("_work_0:\n  mov x1, #0\nL_work_0_loop:\n  add x1, x1, #1\n  cmp x1, #3\n"
                "  b.eq L_work_0_done\n  b L_work_0_loop\nL_work_0_done:\n  ret\n")
    assert native._hot_length(assembly) == 4
    for bad in (assembly * 2, assembly.replace("b.eq", "b.ne"),
                assembly.replace("cmp", "bl helper\n  cmp"),
                assembly.replace("cmp", "L_extra:\n  cmp")):
        with pytest.raises(ValueError, match="loop"):
            native._hot_length(bad)


def test_learning_is_driven_by_observations_and_replay_includes_losers(cases):
    history, scorer = learn.learn(cases, plan.TARGET, 4)
    first = history["learning"][0]
    assert first["observations"] and first["proposals"]
    assert all(item["original"] >= min(n for _, _, n in item["options"])
               for item in first["observations"])
    search = history["search"]
    assert search["selected"] > 0
    assert search["trials"][search["selected"]]["cost"] < search["trials"][0]["cost"]
    assert learn.learn(cases, plan.TARGET, 4, replay=json.loads(json.dumps(history)))[1] == scorer
    rejected = next(i for i in range(1, len(search["trials"])) if i != search["selected"])
    search["trials"][rejected]["cost"] += 1
    with pytest.raises(ValueError, match="mismatch"):
        learn.learn(cases, plan.TARGET, 4, replay=history)


def test_no_observed_opportunity_keeps_the_incumbent():
    result, winner = learn.learn([program("a+b")], plan.TARGET, 6)
    assert result["search"]["stop"] == "exhausted"
    assert winner == engine.compile_score(engine.SECOND)


@pytest.mark.parametrize("expr", ["a/b", "a&b", "a+b; print(0)", "a.__class__", "f(a)", "1.0", "z"])
def test_untrusted_expression_never_runs(expr):
    with pytest.raises(ValueError):
        program(expr)


def test_disjoint_programs_even_after_permutations_and_distributing_a_product(tmp_path):
    task = program("a*(b+c)")
    for expression in ("(c+d)*a", "c*a + d*a"):
        (tmp_path / "equivalent.py").write_text(corpus.HEADER + expression)
        with pytest.raises(ValueError, match="equivalent"):
            corpus.load(tmp_path, plan.TARGET, exclude=[task])
    alternative = ("import pcc\ndef area(w:pcc.i64,h:pcc.i64,i:pcc.i64,j:pcc.i64)->pcc.i64:\n"
                   "    return (w-i)*(h-j)\n")
    assert corpus.parse("area.py", alternative, plan.TARGET).shape != task.shape
    with pytest.raises(ValueError, match="pcc.i64"):
        corpus.parse("area.py", alternative.replace("pcc.i64", "int"), plan.TARGET)


def test_freeze_before_judgment_and_no_second_look(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(campaign, "implementation", lambda: {"test": "one"})
    folder = tmp_path / "run"
    pcc_tune.main(["evolve", "train", str(folder), "--count", "3", "--rounds", "2"])
    result = json.loads(capsys.readouterr().out)
    seal = result["seal"]
    assert not (folder / "holdout").exists()
    with pytest.raises(ValueError, match="digest"):
        campaign.judge(folder, "changed", count=2)
    assert not (folder / "opened.json").exists()
    external = tmp_path / "fresh"
    external.mkdir()
    (external / "blind.py").write_text(corpus.HEADER + "c*d+d*d")
    campaign.judge(folder, seal, count=1, source=external)
    with pytest.raises(FileExistsError):
        campaign.judge(folder, seal, count=1, source=external)
    assert len(campaign.replay(folder, seal)["holdout"][0]) == 1
    code = tmp_path / "translated.ll"
    pcc_tune.main(["evolve", "apply", str(folder), "--seal", seal,
                   str(external / "blind.py"), "--emit-ir", str(code)])
    assert "evaluate" in code.read_text()
    parent = campaign.train(tmp_path / "next", count=2, rounds=1, parent=folder, parent_seal=seal)
    assert parent["seal"] != seal
    assert json.loads((tmp_path / "next/frozen.json").read_text())["initial"] == result["policy"]
    (folder / "holdout/blind.py").write_text(corpus.HEADER + "b-c")
    with pytest.raises(ValueError, match="holdout"):
        campaign.replay(folder, seal)
    (folder / "rank.py").write_text("raise Exception()")
    with pytest.raises(ValueError, match="scorer changed"):
        campaign.frozen(folder, seal)


def test_independent_controls_and_small_size_veto():
    rows = [dict(order=native.order(i), counts={k: 90 if k == "learned" else 100
                                               for k in native.ARMS}) for i in range(-1, 5)]
    samples = {f"{label}-{n}": deepcopy(rows) for label in ("training", "holdout")
               for n in native.SCALES}
    assert native.verdict(samples, 5)["instruction_transfer"]
    small = deepcopy(samples)
    for row in small["holdout-16"]:
        row["counts"] = {arm: 991 if arm == "learned" else 1000 for arm in native.ARMS}
    assert not native.verdict(small, 5)["instruction_transfer"]
    assert native.verdict(small, 5, None)["instruction_transfer"]  # sealed before there was a minimum
    for row in samples["holdout-1"]:
        row["counts"]["fixed"] = row["counts"]["fixed_control"] = 75
    assert not native.verdict(samples, 5)["instruction_transfer"]
    samples["holdout-1"][2]["counts"].pop("fixed_control")
    with pytest.raises(ValueError, match="order"):
        native.verdict(samples, 5)


def test_reproduction_is_bound_to_both_batches(tmp_path, monkeypatch):
    monkeypatch.setattr(campaign, "implementation", lambda: {"test": "one"})
    seeds = iter(["a" * 32, "b" * 32])
    monkeypatch.setattr(campaign.secrets, "token_hex", lambda _: next(seeds))
    folder = tmp_path / "run"
    result = campaign.train(folder, count=3, rounds=2)
    assert not (folder / "opened.json").exists()
    expected = campaign.judge(folder, result["seal"], count=3)
    recipe = json.loads((folder / "recipe.json").read_text())
    second = tmp_path / "replay"
    assert campaign.reproduce(second, result["seal"], recipe) == expected
    recipe["holdout_sha256"] = "changed"
    with pytest.raises(ValueError, match="generated experiment"):
        campaign.reproduce(tmp_path / "wrong", result["seal"], recipe)


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_native_batch_independently_checks_every_result(cases):
    policy = engine.compile_score(["sub", "degree", "partners"])
    _, outputs = learn.compare(cases, policy)
    cohort = {"dev": (cases, outputs)}
    report, rank_image = native.scorer_image(cohort, policy)
    assert report["vectors"] > 0 and plan._execute(rank_image)["returncode"] == 0
    for exprs in outputs.values():
        _, image = plan._emit(native.program(cases, exprs, 256))
        assert plan._execute(image)["returncode"] == 0
    wrong = list(outputs["learned"])
    wrong[0] = program("1").state.original
    _, image = plan._emit(native.program(cases, wrong, 256))
    with pytest.raises(ValueError, match="exited"):
        plan._execute(image)
