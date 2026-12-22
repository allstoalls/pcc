"""The ordinary pytest jobs together own every test, and each test must pass somewhere."""
import json
import os
import re
import subprocess
import sys

import pytest

from scripts import ci_pytest_coverage as coverage
from scripts import ci_pytest_markers as markers
from scripts import ci_pytest_shards as shards

COMMIT = "a" * 40
PHASES = ("setup", "call", "teardown")


def test_shards_own_every_test_file_exactly_once():
    files = shards.test_files(markers.ROOT)
    parts = [shards.shard_files(markers.ROOT, f"{index}/{shards.SHARD_COUNT}")
             for index in range(1, shards.SHARD_COUNT + 1)]
    assert sorted(path for part in parts for path in part) == files
    assert "tests/test_ci_pytest_coverage.py" in files and len(files) > 4000
    # The weights name real files; a renamed file would lose its weight silently.
    assert set(shards.MEASURED_SECONDS) <= set(files)
    loads = [sum(shards.MEASURED_SECONDS.get(path, shards.DEFAULT_SECONDS) for path in part) for part in parts]
    assert max(loads) - min(loads) <= shards.DEFAULT_SECONDS


@pytest.mark.parametrize("text", ["", None, "0/6", "7/6", "1", "1/0", "a/6", "1/6 ", "-1/6"])
def test_invalid_shard_is_refused(text):
    with pytest.raises(ValueError, match="invalid pytest shard"):
        shards.parse_shard(text)


def test_heaviest_files_go_to_different_jobs():
    names = ["light%02d" % index for index in range(30)] + list(shards.MEASURED_SECONDS)
    parts = shards.assign(names, 3)
    assert sorted(sum(parts, [])) == sorted(names)
    heaviest = sorted(shards.MEASURED_SECONDS, key=shards.MEASURED_SECONDS.get)[-3:]
    assert all(len(set(part) & set(heaviest)) == 1 for part in parts)
    with pytest.raises(ValueError, match="shard input"):
        shards.assign(["same", "same"], 2)


def test_workflow_runs_each_shard_once_per_platform():
    workflow = (markers.ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    plan = workflow.split("\n  ci-plan:\n", 1)[1].split("\n  macos-pcc0-regressions:\n", 1)[0]
    script = plan.split("        run: |\n", 1)[1]
    script = "\n".join(line[10:] for line in script.splitlines() if line.startswith(" " * 10) or not line)

    def tests(tmp, selection):
        output = tmp / selection.replace(" ", "-")
        environment = dict(os.environ, FULL_CHAIN="false", PYTEST_SELECTION=selection, GITHUB_OUTPUT=str(output))
        subprocess.run([sys.executable, "-c", script], env=environment, check=True, timeout=30)
        return json.loads(re.fullmatch(r"tests=(.*)\n", output.read_text())[1])

    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as directory:
        both = tests(Path(directory), "both")
        ordinary = tests(Path(directory), "not integration")
        integration = tests(Path(directory), "integration")
    assert [row["shard"] for row in ordinary] == [
        f"{index}/{shards.SHARD_COUNT}" for index in range(1, shards.SHARD_COUNT + 1)]
    assert integration == [{"marker": "integration", "shard": "", "id": "all"}]
    assert both == ordinary + integration
    assert len({row["id"] for row in both}) == len(both)


def test_shard_runs_only_its_files_and_reports_gaps(tmp_path):
    corpus = tmp_path / "corpus"
    (corpus / "tests").mkdir(parents=True)
    (corpus / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "-n 6 --dist=loadgroup -m \'not integration\'"\n'
        'markers = ["integration: native group"]\n')
    names = ["test_%s.py" % letter for letter in "abcdef"]
    for name in names:
        (corpus / "tests" / name).write_text(
            "import os\nfrom pathlib import Path\n"
            "def test_runs():\n"
            "    assert 'PCC_MARKER_SHARD' not in os.environ\n"
            f"    Path({name!r}).write_text('ran')\n")
    out = corpus / "report"
    out.mkdir()
    environment = dict(os.environ, PYTHONPATH=str(markers.ROOT), PCC_MARKER_REPORT_DIR=str(out),
                       PCC_MARKER_SHARD="2/3")
    for name in ("PYTEST_ADDOPTS", "PCC_MARKER_PARTITION", "PCC_MARKER_RUNTIME_PHASE"):
        environment.pop(name, None)
    command = markers.marker_command(out, "not integration")
    assert "-x" not in command and command[-1] == "tests"
    result = subprocess.run(command, cwd=corpus, env=environment, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    owned = shards.shard_files(corpus, "2/3")
    assert len(owned) == 2
    assert sorted("tests/" + path.name for path in corpus.glob("test_*.py")) == owned
    summary = markers.summarize(out, "not integration", shard="2/3")
    assert summary["status"] == "PASS" and summary["selected_count"] == 2
    assert json.loads((out / "inventory-gw0.json").read_text())["files"] == owned
    for wrong in ("", "1/3"):
        with pytest.raises(ValueError, match="scheduling changed"):
            markers.summarize(out, "not integration", shard=wrong)


def report(root, name, rows):
    """rows: node -> outcome of its call phase, or "xfailed"."""
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as stream:
        for node, outcome in rows.items():
            for when in PHASES:
                row = {"event": "report", "nodeid": node, "when": when, "outcome": "passed"}
                if when == "call" and outcome != "passed":
                    row["outcome"] = "skipped" if outcome == "xfailed" else outcome
                    if outcome == "xfailed":
                        row["wasxfail"] = "reason"
                stream.write(json.dumps(row) + "\n")
        stream.write('{"event": "rep')  # a killed run


def artifacts(root, files, ran, status=None):
    """Write the reports of every job; ran: platform -> node -> outcome."""
    nodes = sorted(set().union(*ran.values()) | {path + "::test_host" for path in files})
    for platform in coverage.PLATFORMS:
        for index in range(1, shards.SHARD_COUNT + 1):
            shard = f"{index}/{shards.SHARD_COUNT}"
            job = root / f"pytest-marker-{platform}-not integration-{index}-of-6-1-1" / "not integration"
            owned = shards.assign(files, shards.SHARD_COUNT)[index - 1]
            expected = [node for node in nodes if node.split("::")[0] in owned]
            (job / "pytest").mkdir(parents=True)
            (job / "receipt.json").write_text(json.dumps({
                "platform": platform, "marker": "not integration", "shard": shard,
                "source": {"commit": COMMIT}, "status": (status or {}).get((platform, shard), "PASS_WITH_GAPS")}))
            (job / "pytest/inventory-gw0.json").write_text(json.dumps(
                {"shard": shard, "files": owned, "expected": [node + "@group" for node in expected]}))
            rows = {node: outcome for node, outcome in ran.get(platform, {}).items() if node in expected}
            report(job, "pytest/live.jsonl", rows)
    return root


FILES = sorted("tests/test_%d.py" % index for index in range(8))
HOST = {path + "::test_host": "passed" for path in FILES}


def test_a_test_may_pass_on_another_platform_or_in_a_source_lane(tmp_path):
    root = artifacts(tmp_path, FILES, {
        "linux-x86_64": {**HOST, "tests/test_1.py::test_mac": "skipped", "tests/test_2.py::test_rustc": "skipped"},
        "macos-arm64": {"tests/test_1.py::test_mac": "passed"}})
    report(root, "coverage-rust-reference-linux-x86_64-x-1/batch-000/live.jsonl",
           {"tests/test_2.py::test_rustc@rust-native-reference": "passed"})
    result = coverage.coverage(root, COMMIT, FILES)
    assert result["status"] == "PASS" and result["unexplained"] == []
    assert result["tests"] == 10 and result["passed_only_in_source_lanes"] == 1
    assert result["platforms"]["windows-x86_64"]["not_run_here"] == 10


@pytest.mark.parametrize("outcome", ["skipped", "failed", "xfailed"])
def test_a_test_that_passed_nowhere_fails_the_release_check(tmp_path, monkeypatch, outcome):
    ran = {name: {**HOST, "tests/test_3.py::test_gap": outcome} for name in coverage.PLATFORMS}
    root = artifacts(tmp_path / "in", FILES, ran)
    result = coverage.coverage(root, COMMIT, FILES)
    assert result["status"] == "FAIL" and result["unexplained"] == ["tests/test_3.py::test_gap"]
    monkeypatch.setenv("GITHUB_SHA", COMMIT)
    monkeypatch.setattr(coverage, "test_files", lambda root: FILES)
    with pytest.raises(ValueError, match="passed nowhere"):
        coverage.main(["--artifacts", str(root), "--out", str(tmp_path / "out.json")])
    assert json.loads((tmp_path / "out.json").read_text())["status"] == "FAIL"
    monkeypatch.setitem(coverage.NOT_RUN_IN_CI, "tests/test_3.py::test_other", "a reason")
    assert coverage.coverage(root, COMMIT, FILES)["status"] == "FAIL"
    monkeypatch.setitem(coverage.NOT_RUN_IN_CI, "tests/test_3.py::test_gap", "a reason")
    result = coverage.coverage(root, COMMIT, FILES)
    assert result["status"] == "PASS" and result["not_run_in_ci"] == {"tests/test_3.py::test_gap": "a reason"}


def test_failed_missing_or_foreign_jobs_are_not_hidden(tmp_path):
    ran = {name: HOST for name in coverage.PLATFORMS}
    failed = artifacts(tmp_path / "failed", FILES, ran, {("windows-x86_64", "2/6"): "FAIL"})
    result = coverage.coverage(failed, COMMIT, FILES)
    assert result["status"] == "FAIL" and result["failed_jobs"] == ["windows-x86_64 2/6"]
    with pytest.raises(ValueError, match="another commit"):
        coverage.coverage(failed, "b" * 40, FILES)
    with pytest.raises(ValueError, match="every test file"):
        coverage.coverage(failed, COMMIT, FILES + ["tests/test_new.py"])
    lost = artifacts(tmp_path / "lost", FILES, ran)
    (lost / "pytest-marker-linux-aarch64-not integration-3-of-6-1-1/not integration/receipt.json").unlink()
    with pytest.raises(ValueError, match="missing or repeated"):
        coverage.coverage(lost, COMMIT, FILES)
    with pytest.raises(ValueError, match="platforms with pytest reports"):
        coverage.coverage(tmp_path / "empty", COMMIT, FILES)


def test_node_names_keep_an_at_sign_inside_parameters():
    assert coverage.canonical_node("t.py::t[call @f(i32 1)]@group") == "t.py::t[call @f(i32 1)]"
    assert coverage.canonical_node("t.py::t[call @f(i32 1)]") == "t.py::t[call @f(i32 1)]"
    assert coverage.canonical_node("t.py::t@group") == "t.py::t" == coverage.canonical_node("t.py::t")


def test_listed_gaps_name_real_tests():
    for start, reason in coverage.NOT_RUN_IN_CI.items():
        path, _, test = start.partition("::")
        source = (markers.ROOT / path).read_text(encoding="utf-8")
        assert reason and "def " + test.partition("[")[0] in source, start
