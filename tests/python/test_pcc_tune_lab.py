"""Interactive forks, model-authored policies and checked optimizer self-application."""

from copy import deepcopy
import json

import pytest

from scripts import pcc_optimization_plan as plan, pcc_tune
from scripts.tune_evolution import campaign, corpus, engine, lab, learn


def rank(tree):
    return learn.policy_text(engine.compile_score(tree))


def test_immutable_inspection_records_real_use_sites_and_both_signs():
    case = corpus.parse("p.py", corpus.HEADER + "d-a*b-a*c", plan.TARGET)
    before = deepcopy(case.state)
    scorer = engine.compile_score(["sub", "degree", "negative"])
    report = lab.inspect(case.state, scorer)
    assert case.state == before
    assert len(report["original"]["uses"][0]) == 2
    assert report["original"]["resources"] == []
    assert len(report["stock"]["blocks"]) == 1
    assert {fork["action"] for fork in report["forks"]} == {0, ~0}
    assert report["winner"]["cost"] <= report["stock"]["cost"]
    assert report["winner"]["identity"] in {fork["output"] for fork in report["forks"]}
    assert report["proof"]["terms"] == case.state.proof.terms


def test_treat_initial_rank_as_data():
    tree = ["sub", "uses", ["mul", "negative", "linear"]]
    source = rank(tree)
    assert lab.read_policy(source) == tree
    for invalid in (source.replace("pcc.i64", "int"), source.replace("import pcc", "import os"),
                    source.replace("uses:", "filename:"), source.replace("return ", "return f() + "),
                    source.replace(" * ", " / "), source.replace("def ", "@call\ndef "),
                    source + "print(1)\n"):
        with pytest.raises(ValueError):
            lab.read_policy(invalid)


def test_compile_a_successor_and_reproduce_an_authored_start(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(campaign, "implementation", lambda: {"host": "test"})
    seeds = iter(["4" * 32, "5" * 32])
    monkeypatch.setattr(campaign.secrets, "token_hex", lambda _: next(seeds))
    folder = tmp_path / "run"
    path = tmp_path / "rank.py"
    tree = ["sub", "degree", "negative"]
    path.write_text(rank(tree))
    pcc_tune.main(["evolve", "train", str(folder), "--count", "3", "--rounds", "1",
                   "--initial-rank", str(path)])
    seal = json.loads(capsys.readouterr().out)["seal"]
    assert json.loads((folder / "frozen.json").read_text())["initial"] == tree
    result = campaign.judge(folder, seal, count=3)
    recipe = json.loads((folder / "recipe.json").read_text())
    assert recipe["initial"] == tree
    assert campaign.reproduce(tmp_path / "copy", seal, recipe) == result
    with pytest.raises(ValueError, match="either"):
        campaign.train(tmp_path / "invalid", count=3, rounds=1, parent=folder, parent_seal=seal,
                       initial_rank=path.read_text())
    path.write_text(rank(["sub", ["add", ["add", "uses", "degree"], "pairs"], "degree"]))
    output = tmp_path / "simplified.py"
    pcc_tune.main(["evolve", "refine", str(folder), "--seal", seal, str(path),
                   "--output", str(output)])
    receipt = json.loads(capsys.readouterr().out)
    assert receipt["emitted"] == receipt["final"] < receipt["stock"]
    assert engine.score(engine.compile_score(lab.read_policy(output.read_text())),
                        tuple(range(8))) == 7
    pcc_tune.main(["evolve", "apply", str(folder), "--seal", seal,
                   str(folder / "training/program_000.py"), "--inspect"])
    report = json.loads(capsys.readouterr().out)
    assert report["inspection"]["winner"]["cost"] == report["cost"]
