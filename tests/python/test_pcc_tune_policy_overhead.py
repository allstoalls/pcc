"""Tie compilation overhead to the functions and images actually measured."""
import json

import pytest

from benchmarks import bench_pcc_tune_policy as profile
from scripts import pcc_optimization_plan as plan
from scripts.tune_evolution import corpus, engine, learn, native


def test_compiler_produces_the_measured_arm():
    programs = [corpus.parse("p.py", corpus.HEADER + "d-a*b-a*c", plan.TARGET)]
    rank = engine.compile_score(["sub", "degree", "negative"])
    _, outputs = learn.compare(programs, rank)
    job = dict(sources=[c.source for c in programs], iterations=256,
               totals=[sum(c.answers[:256]) for c in programs], rank=learn.policy_text(rank))
    for key in profile.ARMS:
        result = profile.compile_batch(job, key)
        text = native.program(programs, outputs[key], 256)
        size, image = plan._emit(text)
        assert result["image"] == dict(text_bytes=size, sha256=plan._sha(image),
                                        ir_sha256=plan._sha(text.encode()))
        assert result["cpu_ns"] > 0 and result["elapsed_ns"] > 0


def test_reject_a_different_image_before_reporting(tmp_path, monkeypatch):
    case = corpus.parse("p.py", corpus.HEADER + "a*b-c*d", plan.TARGET)
    (tmp_path / "rank.py").write_text(learn.policy_text(engine.compile_score("degree")))
    counts = dict(iterations=256, images={"training-16": {"stock": {"sha256": "expected"}}})
    monkeypatch.setattr(profile, "_inputs", lambda *_: (counts, {"training": [case]}))

    def sample(path, arm, directory):
        assert json.loads(path.read_bytes())["sources"] == [case.source]
        return {"image": {"sha256": "different"}}

    monkeypatch.setattr(profile, "_sample", sample)
    out = tmp_path / "profile"
    with pytest.raises(ValueError, match="another image"):
        profile.profile(tmp_path, "seal", "counts", out)
    assert not (out / "overhead.json").exists()
