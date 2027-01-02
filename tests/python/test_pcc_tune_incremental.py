"""Cross-check incremental policy evaluation against complete fresh traversals."""

from copy import deepcopy

from scripts import pcc_optimization_plan as plan
from scripts.tune_evolution import corpus, engine, learn


def test_reuse_is_per_program_and_requires_the_whole_path(tmp_path):
    directory = tmp_path / "dev"
    corpus.generate(directory, "incremental", 16)
    programs = corpus.load(directory, plan.TARGET)
    base, _ = learn._batch(programs, engine.compile_score("uses"))
    before = deepcopy(base)
    for tree in (["add", "uses", "uses"], ["sub", "uses", "negative"], "degree"):
        scorer = engine.compile_score(tree)
        partial, reused = learn._batch(programs, scorer, base)
        fresh, _ = learn._batch(programs, scorer)
        assert fresh == partial and before == base
        if tree[0] == "add":
            assert reused == len(programs)
        else:
            assert reused < len(programs)
    fork = dict(choice=0, options=[(0, (1, 2), 1), (1, (1, 1), 1)])
    changed = dict(choice=0, options=[(0, (1, 1), 1), (1, (1, 2), 1)])
    for node in (fork, changed):
        node["options"] = [(i, features + (0,) * 6, price) for i, features, price in node["options"]]
    assert learn._unchanged([fork, changed], engine.compile_score("degree")) is None


def test_prior_fingerprints_require_no_score_or_saved_programs(tmp_path):
    first = corpus.generate(None, "previous", 6)
    assert first == corpus.generate(tmp_path / "first", "previous", 6)
    second = corpus.generate(tmp_path / "next", "previous", 6, exclude=first)
    assert len({p.shape for p in first + second}) == 12
    assert len({p.polynomial for p in first + second}) == 12
    assert len(corpus.load(tmp_path / "next", plan.TARGET, exclude=first)) == 6
