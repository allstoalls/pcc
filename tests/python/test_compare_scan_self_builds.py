"""A module win and a complete, matched compiler observation are different evidence."""

from copy import deepcopy
from dataclasses import asdict

import pytest

from scripts.research import compare_scan_self_builds as compare
from scripts.tune_scan import algorithms


def _runtime():
    return dict(source=dict(common="common"), inputs=dict(runtime={"": "lib"}),
                identity=dict(target="darwin", modules=5, routes=["host", "native"],
                              logical_cpus=12, image="fixed"),
                observation=dict(eligible=True),
                counters={"fallback_records": {"stage1": 0, "stage2": 0}},
                matching_ir_counts=5,
                stages={name: dict(image_sha256="fixed", modules=5, wall_ms=600, compile_ms=580,
                                   compile_cpu_ms=3400, compile_tree_rss_bytes=1400)
                        for name in compare.STAGES})


def test_busy_pair_is_retained_without_qualification():
    first = _runtime()
    tenth = deepcopy(first)
    tenth["observation"]["eligible"] = False
    tenth["stages"]["stage2"]["wall_ms"] = 630
    tenth["inputs"]["runtime"][""] = "other"
    result = compare._compare(first, tenth, "report")
    assert not result["both_admitted"] and not result["same_runtime"]
    cost = result["changes"]["stage2"]["wall_ms"]
    assert cost["percent"] == pytest.approx(5.0)
    assert cost["delta"] == 30
    assert result["changes"]["stage1"]["wall_ms"]["delta"] == 0


@pytest.mark.parametrize(("path", "key"), [
    (["source"], "common"), (["identity"], "target"), (["identity"], "routes"),
    (["identity"], "logical_cpus"), (["stages", "stage1"], "image_sha256"),
    (["stages", "stage2"], "modules"), (["counters", "fallback_records"], "stage2"),
])
def test_mixed_or_incomplete_stages_are_rejected(path, key):
    first = _runtime()
    tenth = deepcopy(first)
    target = tenth
    for step in path:
        target = target[step]
    target[key] = "drift"
    with pytest.raises(ValueError):
        compare._compare(first, tenth, "report")


def test_full_module_is_bound_to_the_elected_implementation(tmp_path):
    root = tmp_path / "source"
    for item in ("pcc/__main__.py", "scripts/bootstrap.py"):
        file = root / item
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("# shared input\n")
    file = root / compare.ALLOCATOR
    file.parent.mkdir(parents=True, exist_ok=True)
    scan = algorithms.Scan(saved="track")
    original = (compare.trials.ROOT / compare.ALLOCATOR).read_text()
    file.write_text(original.replace(algorithms.SOURCE, algorithms.source(scan)))
    before = compare._check_sources(tmp_path, asdict(scan))
    (root / "scripts/bootstrap.py").write_text("# another driver\n")
    assert compare._check_sources(tmp_path, asdict(scan))["common"] != before["common"]
    with pytest.raises(ValueError, match="elected body"):
        compare._check_sources(tmp_path, asdict(algorithms.Scan()))
    file.write_text(file.read_text() + "# unrelated edit\n")
    with pytest.raises(ValueError, match="elected body"):
        compare._check_sources(tmp_path, asdict(scan))


def test_cannot_substitute_a_measurement_after_review(tmp_path, monkeypatch):
    receipt = tmp_path / "pair-1" / "pair.json"
    receipt.parent.mkdir()
    receipt.write_text('{"wall_ms": 400}')
    sample = dict(sample=1, pair_sha256=compare.trials.sha(receipt))
    monkeypatch.setattr(compare.pair, "review", lambda root: dict(samples=[sample]))
    receipt.write_text('{"wall_ms": 300}')
    with pytest.raises(ValueError, match="receipt changed"):
        compare._observation(tmp_path, {})


def test_reused_result_directory_is_rejected_before_reading_reports(tmp_path):
    with pytest.raises(ValueError, match="independent directories"):
        compare.compare(tmp_path / "unused", "", tmp_path, tmp_path / ".")


@pytest.mark.parametrize("kind", ["pidx", "pco"])
def test_program_paths_are_diagnostic_only_and_other_bytes_still_count(tmp_path, kind):
    def hashes(arm):
        root = tmp_path / arm
        root.mkdir()
        source = root / "source"
        prefix = (str(source) + "/").encode()
        if kind == "pidx":
            prefix = b"".join(("\\\\%02X" % byte).encode() for byte in prefix)
        modules = {}
        for i, name in enumerate(["unchanged", "allocator", "unrelated"]):
            data = prefix + b"module.py"
            if name == "allocator":
                data += arm.encode()
            elif name == "unrelated":
                data += str(source).encode() + b"-other/"
            (root / f"module_{i}.direct.{kind}").write_bytes(data)
            modules[name] = [i, "manifest", len(data), len(data)]
        return compare._module_hashes(root, modules, source, kind)

    first, tenth = hashes("01"), hashes("10")
    result = compare._module_changes(first, tenth)
    assert result["raw_differences"] == result["modules"] == 3
    assert result["differences_after_source_prefix"] == 2
    assert set(result["examples"]) == {"allocator", "unrelated"}
    assert result["first"] != result["tenth"]
    del tenth[0]["allocator"]
    with pytest.raises(ValueError, match="module sets"):
        compare._module_changes(first, tenth)


def test_module_size_must_match_worker_inventory(tmp_path):
    (tmp_path / "module_0.direct.pco").write_bytes(b"short")
    with pytest.raises(ValueError, match="size changed"):
        compare._module_hashes(tmp_path, {"x": [0, "m", 5, 6]}, tmp_path, "pco")
