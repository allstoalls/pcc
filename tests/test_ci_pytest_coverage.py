"""The pytest jobs together own every test, and each test must pass somewhere."""
import json
import os
import re
import subprocess
import sys

import pytest

from scripts import ci_bootstrap_partition as partition
from scripts import ci_pytest_coverage as coverage
from scripts import ci_pytest_markers as markers
from scripts import ci_pytest_shards as shards

COMMIT = "a" * 40
PHASES = ("setup", "call", "teardown")


MARKERS = tuple(shards.SHARD_COUNTS)


@pytest.mark.parametrize("marker", MARKERS)
def test_shards_own_every_test_file_exactly_once(marker):
    files = shards.test_files(markers.ROOT)
    count = shards.SHARD_COUNTS[marker]
    parts = [shards.shard_files(markers.ROOT, f"{index}/{count}", marker) for index in range(1, count + 1)]
    if marker == "integration":
        # The sole separately owned source must be excluded BEFORE balancing.
        # Every other file retains its measured weight, exactly one owner and
        # the deterministic longest-first policy.
        remaining = [path for path in files if path != shards.TORTURE_FILE]
        assert parts == shards.assign(remaining, marker)
        assert all(shards.shard_files(markers.ROOT, name, marker) == [shards.TORTURE_FILE]
                   for name in shards.TORTURE_SHARDS)
        assert sorted([path for part in parts for path in part] + [shards.TORTURE_FILE]) == files
    else:
        assert sorted(path for part in parts for path in part) == files
    assert "tests/test_ci_pytest_coverage.py" in files and len(files) > 4000
    measured, default = shards.MEASURED[marker]
    # The weights name real files; a renamed file would lose its weight silently.
    assert set(measured) <= set(files)
    loads = [sum(measured.get(path, default) for path in part) for part in parts]
    assert max(loads) - min(loads) <= default


def test_dedicated_torture_weight_does_not_claim_numbered_owner(monkeypatch):
    # This independent counterexample detects assigning the dedicated file
    # before removing it, even if a future timing table happens to be balanced.
    files = [f"tests/test_case_{index}.py" for index in range(64)]
    expected = sorted(files)
    files += [shards.TORTURE_FILE]
    owners = {}
    for weight in (0, 1000000):
        monkeypatch.setitem(shards.MEASURED, "integration", ({shards.TORTURE_FILE: weight}, 1))
        plan = shards.file_plan(files, "integration")
        numbered = [rows for name, rows in plan.items() if name not in shards.TORTURE_SHARDS]
        assert all(len(rows) == 4 for rows in numbered)
        assert sorted(path for rows in numbered for path in rows) == expected
        assert all(plan[name] == [shards.TORTURE_FILE] for name in shards.TORTURE_SHARDS)
        owners[weight] = plan
    assert owners[0] == owners[1000000]


def test_marker_builds_one_snapshot_and_one_plan_per_pytest_process(tmp_path, monkeypatch):
    from types import SimpleNamespace

    corpus = tmp_path / "tests"
    corpus.mkdir()
    for index in range(48):
        (corpus / f"test_case_{index:02}.py").write_text("def test_dummy(): pass\n")
    (corpus / shards.TORTURE_FILE.rsplit("/", 1)[-1]).write_text("def test_dummy(): pass\n")
    original_files, original_plan = shards.test_files, shards.files_for_shard
    known = original_files(tmp_path)
    expected = original_plan(known, "1/24", "not integration")
    count = {"inventory": 0, "plan": 0}
    def inventory(root):
        count["inventory"] += 1
        return original_files(root)
    def plan(files, shard, marker):
        count["plan"] += 1
        return original_plan(files, shard, marker)
    monkeypatch.setattr(shards, "test_files", inventory)
    monkeypatch.setattr(shards, "files_for_shard", plan)
    monkeypatch.setenv("PCC_MARKER_REPORT_DIR", str(tmp_path / "report"))
    monkeypatch.setenv("PCC_MARKER_PARTITION", "all")
    monkeypatch.setenv("PCC_MARKER_SHARD", "1/24")
    registered = {}
    options = {"markexpr": "not integration", "numprocesses": 6, "dist": "loadgroup"}
    config = SimpleNamespace(rootpath=tmp_path, getoption=options.__getitem__,
                             pluginmanager=SimpleNamespace(register=lambda plugin, name: registered.update({name: plugin})))
    markers.pytest_configure(config)
    assert count == {"inventory": 1, "plan": 1}
    owner = registered["pcc-marker-shard"]
    assert owner.files == expected and owner.known == set(known) and owner.owned == set(expected)
    for path in known:
        assert owner.pytest_ignore_collect(tmp_path / path) is (None if path in expected else True)
    new = corpus / "test_unplanned.py"
    new.touch()
    with pytest.raises(ValueError, match="outside the pytest shard inventory"):
        owner.pytest_ignore_collect(new)


@pytest.mark.parametrize("text", ["", None, "0/24", "25/24", "1", "1/0", "a/24", "1/24 ", "-1/24",
                                  "1/16", "1/20", *shards.TORTURE_SHARDS])
def test_invalid_shard_is_refused(text):
    with pytest.raises(ValueError, match="invalid pytest shard"):
        shards.parse_shard(text, "not integration")


def test_heaviest_files_go_to_different_jobs():
    measured, _ = shards.MEASURED["not integration"]
    names = ["light%02d" % index for index in range(30)] + list(measured)
    parts = shards.assign(names, "not integration")
    assert sorted(sum(parts, [])) == sorted(names)
    heaviest = sorted(measured, key=measured.get)[-len(parts):]
    assert all(len(set(part) & set(heaviest)) == 1 for part in parts)
    with pytest.raises(ValueError, match="shard input"):
        shards.assign(["same", "same"], "integration")


def planned_jobs(tmp_path, selection, full_chain="false"):
    workflow = (markers.ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    plan = workflow.split("\n  ci-plan:\n", 1)[1].split("\n  macos-pcc0-regressions:\n", 1)[0]
    script = plan.split("        run: |\n", 1)[1]
    script = "\n".join(line[10:] for line in script.splitlines() if line.startswith(" " * 10) or not line)
    output = tmp_path / "output"
    output.unlink(missing_ok=True)
    environment = dict(os.environ, FULL_CHAIN=full_chain, PYTEST_SELECTION=selection, GITHUB_OUTPUT=str(output))
    subprocess.run([sys.executable, "-c", script], env=environment, check=True, timeout=30)
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    return json.loads(values["jobs"]), json.loads(values["markers"])


def test_workflow_runs_each_shard_once_per_platform(tmp_path):
    jobs, chosen = planned_jobs(tmp_path, "both")
    assert chosen == list(MARKERS)
    assert len({(row["platform"], row["marker"], row["id"]) for row in jobs}) == len(jobs) == 4 * (24 + 16 + 2 + 1)
    for platform in coverage.PLATFORMS:
        for marker, count in shards.SHARD_COUNTS.items():
            rows = [row for row in jobs if (row["platform"], row["marker"]) == (platform, marker)]
            assert [row["shard"] for row in rows if row["shard"]] == shards.shard_names(marker)
            assert {row["partition"] for row in rows if row["shard"]} == {
                "remainder" if marker == "integration" else "all"}
            assert [row["partition"] for row in rows if not row["shard"]] == ["pressure"] * (marker == "integration")
    for marker in MARKERS:
        rows, chosen = planned_jobs(tmp_path, marker)
        assert chosen == [marker] and rows == [row for row in jobs if row["marker"] == marker]
    # The full chain owns Stage2 and Stage3 except on macOS.
    rows, chosen = planned_jobs(tmp_path, "not integration", "true")
    assert chosen == ["not integration"]
    assert {row["platform"] for row in rows if row["marker"] == "integration"} == {"macos-arm64"}


@pytest.mark.xdist_group(name="ci_marker_pytest_fixtures")
def test_shard_runs_only_its_files_and_reports_gaps(tmp_path):
    corpus = tmp_path / "corpus"
    (corpus / "tests").mkdir(parents=True)
    (corpus / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "-n 6 --dist=loadgroup -m \'not integration\'"\n'
        'markers = ["integration: native group"]\n')
    names = ["test_%02d.py" % index for index in range(48)]
    for name in names:
        (corpus / "tests" / name).write_text(
            "import os\nfrom pathlib import Path\n"
            "def test_runs():\n"
            "    assert 'PCC_MARKER_SHARD' not in os.environ\n"
            f"    Path({name!r}).write_text('ran')\n")
    out = corpus / "report"
    out.mkdir()
    environment = dict(os.environ, PYTHONPATH=str(markers.ROOT), PCC_MARKER_REPORT_DIR=str(out),
                       PCC_MARKER_SHARD="2/24")
    for name in ("PYTEST_ADDOPTS", "PCC_MARKER_PARTITION"):
        environment.pop(name, None)
    command = markers.marker_command(out, "not integration")
    assert "-x" not in command and command[-1] == "tests"
    result = subprocess.run(command, cwd=corpus, env=environment, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    owned = shards.shard_files(corpus, "2/24", "not integration")
    assert len(owned) == 2
    assert sorted("tests/" + path.name for path in corpus.glob("test_*.py")) == owned
    summary = markers.summarize(out, "not integration", shard="2/24")
    assert summary["status"] == "PASS" and summary["selected_count"] == 2
    assert json.loads((out / "inventory-gw0.json").read_text())["files"] == owned
    for wrong in ("", "1/24"):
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


TORTURE_ROWS = [shards.TORTURE_FILE + "::test_host[one]@gcc_torture:program-1",
                shards.TORTURE_FILE + "::test_host[zero]@gcc_torture:program-0",
                shards.TORTURE_FILE + "::test_host[one-again]@gcc_torture:program-1"]
TORTURE_SPLIT = {shards.TORTURE_SHARDS[0]: [TORTURE_ROWS[0], TORTURE_ROWS[2]],
                 shards.TORTURE_SHARDS[1]: [TORTURE_ROWS[1]]}


def synthetic_torture_artifact(directory, platform, shard):
    """Inert receipt; real collection independently covered by the dummy test below."""
    selected = TORTURE_SPLIT[shard]
    inventory = dict(shard=shard, marker="integration", partition="remainder", files=[shards.TORTURE_FILE],
                     expected=selected, selected=selected, original_expected=TORTURE_ROWS,
                     torture_full_selected=TORTURE_ROWS, gated_out=[], unexpected=[], transferred=[])
    workers = markers.worker_count(platform, "remainder")
    for index in range(workers):
        (directory / f"inventory-gw{index}.json").write_text(json.dumps(inventory))
    (directory / "configuration.json").write_text(json.dumps(dict(shard=shard, marker="integration",
        partition="remainder", workers=workers, dist="loadgroup")))
    flags = {key: False for key in ("keyword", "ignore", "ignore_glob", "deselect", "collect_only",
             "override_ini", "noconftest", "confcutdir", "lf", "stepwise", "stepwise_skip")}
    events = [dict(event="start", markexpr="integration", workers=workers, dist="loadgroup", **flags),
              dict(event="collected", nodeids=selected)]
    events.extend(dict(event="report", nodeid=node, when=when, outcome="passed")
                  for node in selected for when in PHASES)
    events.append(dict(event="finish", exitstatus=0, testscollected=len(selected), testsfailed=0))
    (directory / "live.jsonl").write_text("\n".join(json.dumps(row) for row in events) + "\n")


def artifacts(root, files, ran, status=None, marker="not integration"):
    """Write the reports of every job; ran: platform -> node -> outcome."""
    nodes = sorted(set().union(*ran.values()) | {path + "::test_host" for path in files})
    group = "remainder" if marker == "integration" else "all"
    assignments = shards.file_plan(files, marker)
    owners = [node for owned in partition.OWNERS.values() for node in owned] if marker == "integration" else []

    def receipt(directory, platform, name, owner, **extra):
        (directory / "pytest").mkdir(parents=True)
        (directory / "receipt.json").write_text(json.dumps({
            "platform": platform, "marker": marker, "partition": owner, "source": {"commit": COMMIT},
            "status": (status or {}).get((platform, name), "PASS"), **extra}))

    for platform in coverage.PLATFORMS:
        for shard, owned in assignments.items():
            job = root / f"pytest-marker-{platform}-{marker}-{shard.replace('/', '-of-')}-1-1" / marker
            receipt(job, platform, shard, group, shard=shard)
            if shards.torture_shard(shard, marker):
                synthetic_torture_artifact(job / "pytest", platform, shard)
                continue
            expected = [node for node in nodes if node.split("::")[0] in owned]
            (job / "pytest/inventory-gw0.json").write_text(json.dumps(
                {"shard": shard, "files": owned, "expected": [node + "@group" for node in expected],
                 "transferred": [node for node in owners if node.split("::")[0] in owned]}))
            rows = {node: outcome for node, outcome in ran.get(platform, {}).items() if node in expected}
            report(job, "pytest/live.jsonl", rows)
        if owners:
            receipt(root / f"pytest-marker-{platform}-{marker}-pressure-1-1" / marker, platform, "pressure", "pressure")
            receipt(root / f"bootstrap-owner-{platform}-x-1", platform, "bootstrap", "bootstrap")
    return root


FILES = sorted("tests/test_%d.py" % index for index in range(8))
HOST = {path + "::test_host": "passed" for path in FILES}
OWNED = sorted({node.split("::")[0] for nodes in partition.OWNERS.values() for node in nodes}
               | {shards.TORTURE_FILE})


def test_a_test_may_pass_on_another_platform_or_in_a_source_lane(tmp_path):
    root = artifacts(tmp_path, FILES, {
        "linux-x86_64": {**HOST, "tests/test_1.py::test_mac": "skipped", "tests/test_2.py::test_rustc": "skipped"},
        "macos-arm64": {"tests/test_1.py::test_mac": "passed"}})
    report(root, "coverage-rust-reference-linux-x86_64-x-1/batch-000/live.jsonl",
           {"tests/test_2.py::test_rustc@rust-native-reference": "passed"})
    result = coverage.coverage(root, COMMIT, FILES, "not integration")
    assert result["status"] == "PASS" and result["unexplained"] == []
    assert result["tests"] == 10 and result["passed_only_in_source_lanes"] == 1
    assert result["platforms"]["windows-x86_64"]["not_run_here"] == 10


@pytest.mark.parametrize("outcome", ["skipped", "failed", "xfailed"])
def test_a_test_that_passed_nowhere_fails_the_release_check(tmp_path, monkeypatch, outcome):
    ran = {name: {**HOST, "tests/test_3.py::test_gap": outcome} for name in coverage.PLATFORMS}
    root = artifacts(tmp_path / "in", FILES, ran)
    result = coverage.coverage(root, COMMIT, FILES, "not integration")
    assert result["status"] == "FAIL" and result["unexplained"] == ["tests/test_3.py::test_gap"]
    monkeypatch.setenv("GITHUB_SHA", COMMIT)
    monkeypatch.setattr(coverage, "test_files", lambda root: FILES)
    with pytest.raises(ValueError, match="passed nowhere"):
        coverage.main(["--markers", '["not integration"]', "--artifacts", str(root), "--out", str(tmp_path / "out.json")])
    assert json.loads((tmp_path / "out.json").read_text())["status"] == "FAIL"
    monkeypatch.setitem(coverage.NOT_RUN_IN_CI, "tests/test_3.py::test_other", "a reason")
    assert coverage.coverage(root, COMMIT, FILES, "not integration")["status"] == "FAIL"
    monkeypatch.setitem(coverage.NOT_RUN_IN_CI, "tests/test_3.py::test_gap", "a reason")
    result = coverage.coverage(root, COMMIT, FILES, "not integration")
    assert result["status"] == "PASS" and result["not_run_in_ci"] == {"tests/test_3.py::test_gap": "a reason"}


def owner_result(root, node, platform):
    result = coverage.coverage(root, COMMIT, FILES, "not integration", {node: platform})
    return result["status"], result["owned_by_complete_pytest"], result["not_passed_on_owner"]


@pytest.mark.parametrize("platform", coverage.COMPLETE_PYTEST_PLATFORMS)
def test_a_test_owned_by_the_complete_pytest_must_pass_on_its_platform(tmp_path, monkeypatch, platform):
    node = "tests/test_4.py::test_owned"
    ran = {name: dict(HOST) for name in coverage.PLATFORMS}
    ran[platform][node] = "passed"
    owned = {node: {"platform": platform, "status": "PASS"}}
    assert owner_result(artifacts(tmp_path / "passed", FILES, ran), node, platform) == ("PASS", owned, [])
    owned[node]["status"] = "UNRESOLVED"
    for number, outcome in enumerate(("skipped", "failed", "xfailed", None)):
        # Another platform's pass and a listed reason do not stand in for it.
        ran = {name: {**HOST, node: "passed"} for name in coverage.PLATFORMS}
        del ran[platform][node]
        if outcome:
            ran[platform][node] = outcome
        monkeypatch.setitem(coverage.NOT_RUN_IN_CI, node, "a reason")
        root = artifacts(tmp_path / str(number), FILES, ran)
        assert owner_result(root, node, platform) == ("FAIL", owned, [node])
    # A row whose test no longer exists is not proven either.
    gone = "tests/test_4.py::test_renamed"
    assert owner_result(root, gone, platform)[2] == [gone]


def test_the_release_check_reads_the_owners_and_lists_an_unselected_group(tmp_path, monkeypatch):
    node, other = "tests/test_4.py::test_owned", "tests/test_4.py::test_native"
    ran = {name: {**HOST, node: "passed" if name == "linux-aarch64" else "skipped"} for name in coverage.PLATFORMS}
    root = artifacts(tmp_path / "in", FILES, ran)
    owned = {"not integration": {node: "linux-aarch64"}, "integration": {other: "windows-x86_64"}}
    monkeypatch.setenv("GITHUB_SHA", COMMIT)
    monkeypatch.setattr(coverage, "test_files", lambda root: FILES)
    monkeypatch.setattr(coverage, "owned_tests", lambda root: owned)
    arguments = ["--markers", '["not integration"]', "--artifacts", str(root), "--out", str(tmp_path / "out.json")]
    coverage.main(arguments)
    result = json.loads((tmp_path / "out.json").read_text())
    assert result["status"] == "PASS"
    assert result["owned_by_unselected_group"] == {"integration": {other: "windows-x86_64"}}
    assert result["markers"]["not integration"]["owned_by_complete_pytest"] == {
        node: {"platform": "linux-aarch64", "status": "PASS"}}
    owned["not integration"][node] = "windows-x86_64"
    with pytest.raises(ValueError, match="did not pass on the platform that owns it"):
        coverage.main(arguments)


def test_owned_tests_come_from_the_ownership_rows():
    owned = coverage.owned_tests(markers.ROOT)
    assert set(owned) == set(MARKERS)
    assert {marker: sorted(set(tests.values())) for marker, tests in owned.items()} == {
        "not integration": ["linux-aarch64"], "integration": ["linux-aarch64", "windows-x86_64"]}
    assert not {node for tests in owned.values() for node in tests if coverage.explanation(node)}


@pytest.mark.parametrize("marker", MARKERS)
def test_failed_missing_or_foreign_jobs_are_not_hidden(tmp_path, marker):
    files = sorted(FILES + OWNED * (marker == "integration"))
    count = shards.SHARD_COUNTS[marker]
    ran = {name: {path + "::test_host": "passed" for path in files} for name in coverage.PLATFORMS}

    def check(root, commit=COMMIT, names=files):
        return coverage.coverage(root, commit, names, marker)

    failed = artifacts(tmp_path / "failed", files, ran, {("windows-x86_64", f"2/{count}"): "FAIL"}, marker)
    result = check(failed)
    assert result["status"] == "FAIL" and result["failed_jobs"] == [f"windows-x86_64 2/{count}"]
    with pytest.raises(ValueError, match="another commit"):
        check(failed, commit="b" * 40)
    with pytest.raises(ValueError, match="every test file"):
        check(failed, names=files + ["tests/test_new.py"])
    lost = artifacts(tmp_path / "lost", files, ran, marker=marker)
    assert check(lost)["status"] == "PASS"
    (lost / f"pytest-marker-linux-aarch64-{marker}-3-of-{count}-1-1/{marker}/receipt.json").unlink()
    with pytest.raises(ValueError, match="missing or repeated"):
        check(lost)
    with pytest.raises(ValueError, match="missing or repeated"):
        check(tmp_path / "empty")


@pytest.mark.parametrize("owner", partition.OWNERS)
def test_every_platform_needs_its_owner_jobs(tmp_path, owner):
    files = sorted(FILES + OWNED)
    ran = {name: {path + "::test_host": "passed" for path in files} for name in coverage.PLATFORMS}
    root = artifacts(tmp_path / "failed", files, ran, {("linux-aarch64", owner): "FAIL"}, "integration")
    result = coverage.coverage(root, COMMIT, files, "integration")
    assert result["status"] == "FAIL" and result["failed_jobs"] == ["linux-aarch64 " + owner]
    root = artifacts(tmp_path / "lost", files, ran, marker="integration")
    for path in root.glob(f"*windows-x86_64*/**/receipt.json"):
        if json.loads(path.read_text())["partition"] == owner:
            path.unlink()
    with pytest.raises(ValueError, match=f"the {owner} job is missing"):
        coverage.coverage(root, COMMIT, files, "integration")
    # A shard may leave out only the tests that have an owner.
    root = artifacts(tmp_path / "dropped", files, ran, marker="integration")
    path = next(root.glob("pytest-marker-macos-arm64-integration-1-of-*/**/inventory-gw0.json"))
    inventory = json.loads(path.read_text())
    inventory["transferred"].append("tests/test_1.py::test_dropped")
    path.write_text(json.dumps(inventory))
    with pytest.raises(ValueError, match="has no owner"):
        coverage.coverage(root, COMMIT, files, "integration")


@pytest.mark.xdist_group(name="ci_marker_pytest_fixtures")
def test_torture_program_shards_use_actual_dummy_loadgroup_collection(tmp_path):
    """Run only harmless synthetic Python tests, never the real torture suite."""
    corpus = tmp_path / "corpus"
    module = corpus / shards.TORTURE_FILE
    module.parent.mkdir(parents=True)
    (corpus / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "-n 6 --dist=loadgroup"\n'
        'markers = ["integration: native group"]\n')
    module.write_text("import pytest\npytestmark = pytest.mark.integration\n"
        "@pytest.mark.parametrize('case', ["
        "pytest.param('one', marks=pytest.mark.xdist_group(name='gcc_torture:program-1')),"
        "pytest.param('zero', marks=pytest.mark.xdist_group(name='gcc_torture:program-0')),"
        "pytest.param('one-again', marks=pytest.mark.xdist_group(name='gcc_torture:program-1'))])\n"
        "def test_host(case):\n    assert case in ('one', 'zero', 'one-again')\n")
    # An unrelated integration test must not enter either new owner.
    (module.parent / "test_other.py").write_text("import pytest\n@pytest.mark.integration\ndef test_other():\n    assert False\n")
    for shard in shards.TORTURE_SHARDS:
        out = corpus / shard.replace("/", "-")
        out.mkdir()
        env = dict(os.environ, PYTHONPATH=str(markers.ROOT), PCC_MARKER_REPORT_DIR=str(out),
                   PCC_MARKER_SHARD=shard, PCC_MARKER_PARTITION="remainder")
        env.pop("PYTEST_ADDOPTS", None)
        result = subprocess.run(markers.marker_command(out, "integration", "remainder"),
                                cwd=corpus, env=env, capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stdout + result.stderr
        receipt = markers.summarize(out, "integration", "remainder", shard)
        inventory = json.loads((out / "inventory-gw0.json").read_text())
        assert inventory["original_expected"] == inventory["torture_full_selected"] == TORTURE_ROWS
        assert inventory["selected"] == inventory["expected"] == TORTURE_SPLIT[shard]
        assert receipt["status"] == "PASS" and receipt["selected_count"] == len(TORTURE_SPLIT[shard])


@pytest.mark.parametrize("fault", ["missing_owner", "duplicate_owner", "wrong_file", "omitted_case", "split_group",
                                  "malformed_group", "unexpected_node", "empty_owner", "full_disagreement",
                                  "changed_order", "missing_worker", "missing_finish", "wrong_live_selection"])
def test_torture_owner_reconciliation_fails_closed(tmp_path, fault):
    files = sorted(FILES + OWNED)
    ran = {name: {path + "::test_host": "passed" for path in files} for name in coverage.PLATFORMS}
    root = artifacts(tmp_path / "in", files, ran, marker="integration")
    assert coverage.coverage(root, COMMIT, files, "integration")["status"] == "PASS"
    directory = root / "pytest-marker-linux-x86_64-integration-gcc-torture-1-of-2-1-1" / "integration"
    p = directory / "pytest/inventory-gw0.json"
    inventory = json.loads(p.read_text())
    if fault == "missing_owner":
        (directory / "receipt.json").unlink()
    elif fault == "duplicate_owner":
        import shutil
        shutil.copytree(directory, root / "pytest-marker-extra" / "integration")
    elif fault == "missing_worker":
        (p.parent / "inventory-gw1.json").unlink()
    elif fault in ("missing_finish", "wrong_live_selection"):
        log = p.parent / "live.jsonl"
        rows = [json.loads(line) for line in log.read_text().splitlines()]
        if fault == "missing_finish":
            rows.pop()
        else:
            rows[1]["nodeids"].reverse()
        log.write_text("\n".join(json.dumps(row) for row in rows) + "\n")
    else:
        if fault == "wrong_file":
            inventory["files"].append("tests/test_0.py")
        elif fault == "omitted_case":
            inventory["expected"].pop()
        elif fault == "split_group":
            inventory["selected"].append(TORTURE_ROWS[1])
        elif fault == "malformed_group":
            inventory["original_expected"][0] = TORTURE_ROWS[0].split("@")[0]
        elif fault == "unexpected_node":
            inventory["torture_full_selected"].append(shards.TORTURE_FILE + "::test_foreign@ gcc_torture:program-1")
        elif fault == "empty_owner":
            inventory["original_expected"] = inventory["torture_full_selected"] = [TORTURE_ROWS[1]]
        elif fault == "full_disagreement":
            # This owner keeps its exact own split, but falsely omits a case
            # assigned to the other owner in its complete collection witness.
            inventory["original_expected"].remove(TORTURE_ROWS[1])
            inventory["torture_full_selected"].remove(TORTURE_ROWS[1])
        elif fault == "changed_order":
            inventory["original_expected"].reverse()
            inventory["torture_full_selected"].reverse()
        for path in p.parent.glob("inventory-gw*.json"):
            path.write_text(json.dumps(inventory))
    with pytest.raises(ValueError):
        coverage.coverage(root, COMMIT, files, "integration")


def test_torture_owner_failure_is_not_hidden_by_other_platforms(tmp_path):
    files = sorted(FILES + OWNED)
    ran = {name: {path + "::test_host": "passed" for path in files} for name in coverage.PLATFORMS}
    shard = shards.TORTURE_SHARDS[0]
    root = artifacts(tmp_path / "failed", files, ran, {("linux-x86_64", shard): "FAIL"}, "integration")
    result = coverage.coverage(root, COMMIT, files, "integration")
    assert result["status"] == "FAIL" and result["failed_jobs"] == ["linux-x86_64 " + shard]


def test_torture_partition_rejects_duplicate_canonical_and_absent_source():
    with pytest.raises(ValueError, match="duplicate canonical"):
        shards.torture_partition_nodes(TORTURE_ROWS + [TORTURE_ROWS[0]], shards.TORTURE_SHARDS[0])
    with pytest.raises(ValueError, match="missing or duplicate torture source"):
        shards.file_plan(FILES, "integration")
    with pytest.raises(ValueError, match="invalid pytest shard"):
        shards.parse_shard("gcc-torture-3/2", "integration")


def test_node_names_keep_an_at_sign_inside_parameters():
    assert coverage.canonical_node("t.py::t[call @f(i32 1)]@group") == "t.py::t[call @f(i32 1)]"
    assert coverage.canonical_node("t.py::t[call @f(i32 1)]") == "t.py::t[call @f(i32 1)]"
    assert coverage.canonical_node("t.py::t@group") == "t.py::t" == coverage.canonical_node("t.py::t")


def test_listed_gaps_name_real_tests():
    for start, reason in coverage.NOT_RUN_IN_CI.items():
        path, _, test = start.partition("::")
        source = (markers.ROOT / path).read_text(encoding="utf-8")
        assert reason and "def " + test.partition("[")[0] in source, start


# Execute the real workflow's inline gate: only HTTP responses are substituted.
# These tests cannot pass by replacing its decisions with a second model.
def _prerequisite_step(job, step):
    import textwrap
    workflow = (markers.ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    body = re.split(r"\n  [a-zA-Z0-9_-]+:\n", workflow.split(f"\n  {job}:\n", 1)[1], maxsplit=1)[0]
    body = body.split(f"      - name: {step}\n", 1)[1].split("\n      - ", 1)[0]
    return textwrap.dedent(body.split("        run: |\n", 1)[1])


_PREREQUISITE_IDENTITY = dict(repository="allstoalls/pcc", sha=COMMIT, run_id="4321", run_attempt="3")
_PREREQUISITE_PRODUCERS = {
    "macos-arm64": "macOS arm64 native pcc1 and installed wheel",
    "linux-x86_64": "Native wheel / linux-x86_64",
    "linux-aarch64": "Native wheel / linux-aarch64",
    "windows-x86_64": "Native wheel / windows-x86_64",
}


def _stage1_name(platform):
    return f"stage1-native-{platform}-{COMMIT}-3"


def _stage1_record(platform, *, expired=False):
    return dict(id=1 + coverage.PLATFORMS.index(platform), name=_stage1_name(platform),
                expired=expired, workflow_run={"id": 4321, "head_sha": "pr-head-sha"})


def _prerequisite_job(platform, conclusion="skipped"):
    return dict(id=1000 + coverage.PLATFORMS.index(platform), name=_PREREQUISITE_PRODUCERS[platform],
                run_id=4321, run_attempt=3, head_sha=COMMIT, status="completed", conclusion="failure",
                steps=[dict(name="Preserve the existing native Stage1 bundle", status="completed",
                            conclusion=conclusion)])


def _run_prerequisite_inventory(tmp_path, monkeypatch, planned, artifacts, jobs, *, corrupt=None,
                                direct_jobs=None, after_terminal=None, identity=None, event_head=None):
    import io
    from urllib.parse import parse_qs, urlparse
    import urllib.request

    output = tmp_path / "prerequisite-output"
    output.unlink(missing_ok=True)
    identity = _PREREQUISITE_IDENTITY if identity is None else identity
    for key, value in identity.items():
        monkeypatch.setenv("GITHUB_" + key.upper(), value)
    monkeypatch.setenv("GITHUB_API_URL", "https://api.github.com")
    monkeypatch.setenv("EVENT_HEAD_SHA", identity["sha"] if event_head is None else event_head)
    monkeypatch.setenv("GH_TOKEN", "test-token")
    monkeypatch.setenv("PLANNED_JOBS", json.dumps(planned))
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    calls = []

    def fake_urlopen(request, *, timeout):
        url = urlparse(request.full_url)
        query = parse_qs(url.query)
        assert url.scheme == "https" and url.netloc == "api.github.com"
        assert request.get_header("Authorization") == "Bearer test-token" and timeout == 10
        repo = "/repos/" + identity["repository"] + "/actions/"
        if url.path.startswith(repo + "jobs/"):
            assert not query and direct_jobs is not None
            job_id = int(url.path.removeprefix(repo + "jobs/"))
            calls.append(("job-detail", job_id))
            payload = direct_jobs[job_id]
            if isinstance(payload, Exception):
                raise payload
            more = False
        else:
            assert query.pop("per_page") == ["100"]
            page = int(query.pop("page")[0])
            base = repo + "runs/" + identity["run_id"]
            if url.path == base + "/artifacts":
                name, = query.pop("name")
                assert not query and name in artifacts
                rows = artifacts[name]
                if after_terminal is not None and (name, 1) in calls and name in after_terminal:
                    rows = after_terminal[name]
                key, label = "artifacts", name
            else:
                assert url.path == base + "/attempts/" + identity["run_attempt"] + "/jobs"
                assert not query
                key, rows, label = "jobs", jobs, "jobs"
            calls.append((label, page))
            if isinstance(rows, Exception):
                raise rows
            page_rows = rows[(page - 1) * 100:page * 100]
            payload = {"total_count": len(rows), key: page_rows}
            more = len(rows) > page * 100
            if corrupt:
                payload, more = corrupt(label, page, payload, more)
        response = io.BytesIO(json.dumps(payload).encode())
        response.status = 200
        response.headers = {"Link": 'rel="next"' if more else ""}
        return response

    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    source = _prerequisite_step("pytest-stage1-prerequisites", "Bind same-attempt artifact and upload-step evidence")
    exec(compile(source, "<workflow prerequisite inventory>", "exec"), {})
    values = dict(line.split("=", 1) for line in output.read_text().splitlines())
    receipt = json.loads((tmp_path / "pytest-stage1-prerequisites.json").read_text())
    assert receipt["context"] == identity
    dispatched = json.loads(values["jobs"])
    assert values["status"] == receipt["status"]
    # Every original matrix row occurs exactly once in the explicit inventory.
    assert sorted(json.dumps(row, sort_keys=True) for part in receipt["partitions"] for row in part["jobs"]) == sorted(
        json.dumps(row, sort_keys=True) for row in planned)
    assert dispatched == [row for row in planned if any(
        (row["platform"], row["marker"], row["partition"]) ==
        (part["platform"], part["marker"], part["partition"])
        and part["status"] not in ("UNRUN_PREREQUISITE", "UNRUN_CANCELLED_PRODUCER_NO_ARTIFACT")
        for part in receipt["partitions"])]
    assert receipt["planned_jobs"] == len(planned)
    assert receipt["scheduled_jobs"] == len(dispatched)
    assert receipt["unrun_jobs"] == len(planned) - len(dispatched)
    return dispatched, receipt, calls


@pytest.mark.parametrize("selection,full_chain,count", [
    ("both", "false", 172), ("integration", "false", 76),
    ("not integration", "false", 96), ("not integration", "true", 115),
])
def test_stage1_prerequisite_every_missing_shard_is_explicit_unrun(tmp_path, monkeypatch, selection, full_chain, count):
    planned, _ = planned_jobs(tmp_path, selection, full_chain)
    artifacts = {_stage1_name(platform): [] for platform in coverage.PLATFORMS}
    # The matching completed owner can be on a later page.
    jobs = [dict(id=i + 1, name=f"unrelated {i}") for i in range(100)]
    jobs += [_prerequisite_job(platform) for platform in coverage.PLATFORMS]
    dispatched, receipt, calls = _run_prerequisite_inventory(tmp_path, monkeypatch, planned, artifacts, jobs)
    assert len(planned) == count
    assert dispatched == [] and receipt["unrun_jobs"] == count and receipt["status"] == "UNRESOLVED"
    assert all(part["status"] == "UNRUN_PREREQUISITE" for part in receipt["partitions"])
    assert all(row["upload_conclusion"] == "skipped" and row["status"] == "ABSENT"
               for row in receipt["artifacts"].values())
    assert calls[4:6] == [("jobs", 1), ("jobs", 2)]
    assert len(calls) == 10
    assert all(row["artifact_ids_after_terminal"] == [] for row in receipt["artifacts"].values())


def test_stage1_prerequisite_existing_bundle_ignores_later_producer_failure(tmp_path, monkeypatch):
    planned, _ = planned_jobs(tmp_path, "both")
    artifacts = {_stage1_name(platform): [_stage1_record(platform)] for platform in coverage.PLATFORMS}
    # A named artifact suffices to schedule; even an inaccessible producer
    # inventory cannot block its unchanged strict transport admission.
    dispatched, receipt, calls = _run_prerequisite_inventory(
        tmp_path, monkeypatch, planned, artifacts, OSError("late producer failed"))
    assert dispatched == planned and receipt["status"] == "READY"
    assert all(part["status"] == "SCHEDULED_FOR_ADMISSION" for part in receipt["partitions"])
    assert len(calls) == 4 and all(label != "jobs" for label, _ in calls)


def test_stage1_prerequisite_mixed_present_missing_unknown_and_expired(tmp_path, monkeypatch):
    planned, _ = planned_jobs(tmp_path, "both")
    artifacts = {_stage1_name(platform): [] for platform in coverage.PLATFORMS}
    artifacts[_stage1_name("macos-arm64")] = [_stage1_record("macos-arm64")]
    artifacts[_stage1_name("windows-x86_64")] = [_stage1_record("windows-x86_64", expired=True)]
    # The macOS producer actually reports failure after its successful
    # upload; a present artifact must still dispatch its entire platform.
    jobs = [_prerequisite_job("linux-x86_64"), _prerequisite_job("linux-aarch64", "success"),
            _prerequisite_job("macos-arm64", "success")]
    dispatched, receipt, _ = _run_prerequisite_inventory(tmp_path, monkeypatch, planned, artifacts, jobs)
    assert dispatched == [row for row in planned if row["platform"] in {"macos-arm64", "linux-aarch64"}]
    assert receipt["status"] == "UNRESOLVED" and receipt["unrun_jobs"] == 86
    assert {p: row["status"] for p, row in receipt["artifacts"].items()} == {
        "macos-arm64": "PRESENT", "windows-x86_64": "EXPIRED",
        "linux-x86_64": "ABSENT", "linux-aarch64": "UNKNOWN",
    }


@pytest.mark.parametrize("case", ["network", "stale_name", "wrong_run", "duplicate", "partial", "pagination", "malformed"])
def test_stage1_prerequisite_unknown_artifact_never_suppresses_matrix(tmp_path, monkeypatch, case):
    planned, _ = planned_jobs(tmp_path, "both")
    p = "linux-x86_64"
    name = _stage1_name(p)
    artifacts = {_stage1_name(platform): [_stage1_record(platform)] for platform in coverage.PLATFORMS}
    if case == "network":
        artifacts[name] = OSError("network")
    elif case == "stale_name":
        artifacts[name][0]["name"] = name[:-1] + "2"
    elif case == "wrong_run":
        artifacts[name][0]["workflow_run"]["id"] = 4320
    elif case == "duplicate":
        artifacts[name].append(dict(artifacts[name][0], id=600))
    elif case == "malformed":
        del artifacts[name][0]["expired"]

    def corrupt(label, page, payload, more):
        if label == name and case in {"partial", "pagination"}:
            if case == "partial":
                return {"total_count": 1, "artifacts": []}, False
            # Page one appears empty, continuation contradicts its count.
            return {"total_count": 1 if page == 1 else 2, "artifacts": []}, page == 1
        return payload, more

    dispatched, receipt, _ = _run_prerequisite_inventory(
        tmp_path, monkeypatch, planned, artifacts, [], corrupt=corrupt)
    assert dispatched == planned and receipt["unrun_jobs"] == 0 and receipt["status"] == "UNRESOLVED"
    assert receipt["artifacts"][p]["status"] == "UNKNOWN"


@pytest.mark.parametrize("case", ["upload_success", "upload_failed", "ambiguous", "wrong_attempt",
                                 "incomplete_steps", "partial_jobs", "network_jobs", "duplicate_job_id",
                                 "missing_attempt", "wrong_head", "missing_head", "bool_run_id", "bool_attempt"])
def test_stage1_prerequisite_missing_metadata_needs_proven_skipped_upload(tmp_path, monkeypatch, case):
    planned, _ = planned_jobs(tmp_path, "both")
    p = "macos-arm64"
    artifacts = {_stage1_name(platform): [_stage1_record(platform)] for platform in coverage.PLATFORMS}
    artifacts[_stage1_name(p)] = []
    jobs = [_prerequisite_job(p)]
    if case in {"upload_success", "upload_failed"}:
        jobs[0]["steps"][0]["conclusion"] = "success" if case == "upload_success" else "failure"
    elif case == "ambiguous":
        jobs.append(dict(jobs[0], id=700))
    elif case == "wrong_attempt":
        jobs[0]["run_attempt"] = 2
    elif case == "missing_attempt":
        del jobs[0]["run_attempt"]
    elif case == "wrong_head":
        jobs[0]["head_sha"] = "not-the-event-head"
    elif case == "missing_head":
        del jobs[0]["head_sha"]
    elif case == "bool_run_id":
        jobs[0]["run_id"] = True
    elif case == "bool_attempt":
        jobs[0]["run_attempt"] = True
    elif case == "incomplete_steps":
        jobs[0]["steps"] = None
    elif case == "network_jobs":
        jobs = OSError("jobs API unavailable")
    elif case == "duplicate_job_id":
        jobs.append(dict(jobs[0], name="unrelated"))

    def corrupt(label, page, payload, more):
        if case == "partial_jobs" and label == "jobs":
            payload["total_count"] += 1
        return payload, more

    dispatched, receipt, _ = _run_prerequisite_inventory(
        tmp_path, monkeypatch, planned, artifacts, jobs, corrupt=corrupt)
    assert dispatched == planned and receipt["status"] == "UNRESOLVED"
    assert receipt["artifacts"][p]["status"] == "UNKNOWN"


@pytest.mark.parametrize("reported_head", [COMMIT, "pr-head-sha", "wrong-head"])
@pytest.mark.parametrize("availability", ["absent", "present", "expired", "network"])
def test_stage1_skipped_upload_rechecks_exact_name_and_event_heads(
        tmp_path, monkeypatch, reported_head, availability):
    planned, _ = planned_jobs(tmp_path, "both")
    platform = "macos-arm64"
    name = _stage1_name(platform)
    artifacts = {_stage1_name(p): [_stage1_record(p)] for p in coverage.PLATFORMS}
    artifacts[name] = []
    after = {"absent": [], "present": [_stage1_record(platform)],
             "expired": [_stage1_record(platform, expired=True)],
             "network": OSError("second inventory unavailable")}[availability]
    row = _prerequisite_job(platform)
    row["head_sha"] = reported_head
    dispatched, receipt, calls = _run_prerequisite_inventory(
        tmp_path, monkeypatch, planned, artifacts, [row], after_terminal={name: after},
        event_head="pr-head-sha")
    if reported_head == "wrong-head":
        expected = "UNKNOWN"
        assert calls.count((name, 1)) == 1
    else:
        expected = {"absent": "ABSENT", "present": "PRESENT",
                    "expired": "EXPIRED", "network": "UNKNOWN"}[availability]
        assert calls.count((name, 1)) == 2
    assert receipt["artifacts"][platform]["status"] == expected
    assert dispatched == [item for item in planned if
                          expected not in ("ABSENT", "EXPIRED") or item["platform"] != platform]
    assert receipt["status"] == ("READY" if expected == "PRESENT" else "UNRESOLVED")


def _never_dispatched_job(platform, *, identity=None, job_id=None):
    identity = _PREREQUISITE_IDENTITY if identity is None else identity
    row = _prerequisite_job(platform)
    row.update(id=row["id"] if job_id is None else job_id, run_id=int(identity["run_id"]),
               run_attempt=int(identity["run_attempt"]), head_sha=identity["sha"],
               status="completed", conclusion="cancelled", steps=[], runner_id=0,
               runner_name="", runner_group_id=0, runner_group_name="",
               completed_at="2026-12-25T01:38:30Z")
    return row


def test_stage1_prerequisite_historical_50_never_dispatched_mac_avoids_37_doomed_jobs(tmp_path, monkeypatch):
    import copy
    # Exact terminal #50 producer from the complete attempt jobs census; a
    # separate GET is modeled with those same observed fields, not inferred
    # from a cancelled status. The original preflight dispatched 37 Mac jobs.
    identity = dict(repository="allstoalls/pcc", sha="bba390c27fdd7ed6a349b6c1f93c02e781dfb5d3",
                    run_id="51699967999", run_attempt="1")
    # Replay the historical run's actual 20/16 plan, not today's larger plan.
    planned = []
    for platform, runner in (("macos-arm64", "macos-15"), ("linux-x86_64", "ubuntu-24.04"),
                             ("linux-aarch64", "ubuntu-24.04-arm"), ("windows-x86_64", "windows-2022")):
        for marker, count in (("not integration", 20), ("integration", 16)):
            names = [f"{index}/{count}" for index in range(1, count + 1)]
            names += ["pressure"] * (marker == "integration")
            for name in names:
                owner = "all" if marker == "not integration" else "pressure" if name == "pressure" else "remainder"
                planned.append(dict(platform=platform, runner=runner, marker=marker, name=name,
                                    partition=owner, shard="" if name == "pressure" else name,
                                    id=name.replace("/", "-of-")))
    mac = _never_dispatched_job("macos-arm64", identity=identity, job_id=159818871469)
    actual_ids = {"linux-x86_64": 159818871485, "linux-aarch64": 159818871494,
                  "windows-x86_64": 159818871492}
    jobs = [mac]
    for platform, job_id in actual_ids.items():
        row = _prerequisite_job(platform)
        row.update(id=job_id, run_id=51699967999, run_attempt=1, head_sha=identity["sha"])
        jobs.append(row)
    artifacts = {f"stage1-native-{platform}-{identity['sha']}-1": [] for platform in coverage.PLATFORMS}
    dispatched, receipt, calls = _run_prerequisite_inventory(
        tmp_path, monkeypatch, planned, artifacts, jobs, identity=identity,
        direct_jobs={mac["id"]: copy.deepcopy(mac)})
    assert len(planned) == 148 and sum(row["platform"] == "macos-arm64" for row in planned) == 37
    assert dispatched == [] and receipt["status"] == "UNRESOLVED" and receipt["unrun_jobs"] == 148
    blocked = receipt["artifacts"]["macos-arm64"]
    assert blocked["status"] == "CANCELLED_NO_RUNNER_NO_ARTIFACT"
    assert blocked["artifact_ids"] == blocked["artifact_ids_after_terminal"] == []
    assert blocked["cancelled_no_runner"]["steps"] == [] and blocked["cancelled_no_runner"]["runner_id"] == 0
    parts = [part for part in receipt["partitions"] if part["platform"] == "macos-arm64"]
    assert sum(len(part["jobs"]) for part in parts) == 37
    assert all(part["status"] == "UNRUN_CANCELLED_PRODUCER_NO_ARTIFACT" for part in parts)
    detail_index = calls.index(("job-detail", mac["id"]))
    assert calls[detail_index:detail_index + 2] == [("job-detail", mac["id"]), (blocked["name"], 1)]


@pytest.mark.parametrize("fault", [
    "head_sha", "wrong_attempt", "wrong_run", "runner_assigned", "group_assigned",
    "runner_named", "group_named", "missing_runner", "nonempty_steps", "null_steps",
    "not_terminal", "not_cancelled", "bool_runner_id", "empty_completion",
    "detail_network", "detail_wrong_id", "detail_wrong_head", "detail_wrong_attempt",
    "detail_wrong_completion", "detail_runner_assigned", "detail_missing_group",
    "detail_nonempty_steps", "detail_null_steps", "detail_not_cancelled",
    "recheck_network", "recheck_duplicate", "recheck_wrong_run", "recheck_partial",
])
def test_stage1_prerequisite_uncertain_no_runner_never_suppresses_mac(tmp_path, monkeypatch, fault):
    import copy
    planned, _ = planned_jobs(tmp_path, "both")
    platform = "macos-arm64"
    name = _stage1_name(platform)
    jobs = [_never_dispatched_job(platform)]
    detail = copy.deepcopy(jobs[0])
    artifacts = {_stage1_name(p): [_stage1_record(p)] for p in coverage.PLATFORMS}
    artifacts[name] = []
    followup = {}
    corrupt = None
    count = 0
    changes = {
        "head_sha": ("head_sha", "wrong"), "wrong_attempt": ("run_attempt", 2),
        "wrong_run": ("run_id", 4320), "runner_assigned": ("runner_id", 11),
        "group_assigned": ("runner_group_id", 12), "runner_named": ("runner_name", "runner"),
        "group_named": ("runner_group_name", "group"), "nonempty_steps": ("steps", [{"name": "Set up job"}]),
        "null_steps": ("steps", None), "not_terminal": ("status", "in_progress"),
        "not_cancelled": ("conclusion", "failure"), "bool_runner_id": ("runner_id", False),
        "empty_completion": ("completed_at", ""),
    }
    if fault in changes:
        field, value = changes[fault]
        jobs[0][field] = value
    elif fault == "missing_runner":
        del jobs[0]["runner_id"]
    elif fault == "detail_network":
        detail = OSError("single job API unavailable")
    elif fault.startswith("detail_"):
        field, value = {
            "detail_wrong_id": ("id", 54321), "detail_wrong_head": ("head_sha", "wrong"),
            "detail_wrong_attempt": ("run_attempt", 2), "detail_wrong_completion": ("completed_at", "later"),
            "detail_runner_assigned": ("runner_id", 11), "detail_missing_group": ("runner_group_id", None),
            "detail_nonempty_steps": ("steps", [{"name": "Set up job"}]), "detail_null_steps": ("steps", None),
            "detail_not_cancelled": ("conclusion", "failure"),
        }[fault]
        if fault == "detail_missing_group":
            del detail[field]
        else:
            detail[field] = value
    elif fault == "recheck_network":
        followup[name] = OSError("artifact recheck unavailable")
    elif fault == "recheck_duplicate":
        followup[name] = [_stage1_record(platform), dict(_stage1_record(platform), id=600)]
    elif fault == "recheck_wrong_run":
        followup[name] = [_stage1_record(platform)]
        followup[name][0]["workflow_run"]["id"] = 4320
    else:
        def corrupt(label, page, payload, more):
            nonlocal count
            if label == name:
                count += 1
                if count == 2:
                    return {"total_count": 1, "artifacts": []}, False
            return payload, more
    dispatched, receipt, _ = _run_prerequisite_inventory(
        tmp_path, monkeypatch, planned, artifacts, jobs, corrupt=corrupt,
        direct_jobs={jobs[0]["id"]: detail}, after_terminal=followup)
    assert dispatched == planned and receipt["status"] == "UNRESOLVED"
    assert receipt["artifacts"][platform]["status"] == "UNKNOWN"


@pytest.mark.parametrize("availability", ["already-present", "present-after-terminal", "expired-after-terminal"])
def test_stage1_prerequisite_any_available_artifact_still_schedules_mac(tmp_path, monkeypatch, availability):
    import copy
    planned, _ = planned_jobs(tmp_path, "both")
    platform = "macos-arm64"
    name = _stage1_name(platform)
    mac = _never_dispatched_job(platform)
    artifacts = {_stage1_name(p): [_stage1_record(p)] for p in coverage.PLATFORMS}
    after_terminal = {}
    if availability != "already-present":
        artifacts[name] = []
        after_terminal[name] = [_stage1_record(platform, expired=availability == "expired-after-terminal")]
    dispatched, receipt, calls = _run_prerequisite_inventory(
        tmp_path, monkeypatch, planned, artifacts, [mac], direct_jobs={mac["id"]: copy.deepcopy(mac)},
        after_terminal=after_terminal)
    if availability == "expired-after-terminal":
        assert receipt["artifacts"][platform]["status"] == "EXPIRED"
        assert dispatched == [row for row in planned if row["platform"] != platform]
        assert receipt["status"] == "UNRESOLVED"
    else:
        assert receipt["artifacts"][platform]["status"] == "PRESENT" and dispatched == planned
        assert receipt["status"] == "READY"
    assert (("job-detail", mac["id"]) in calls) == (availability != "already-present")



@pytest.mark.parametrize("prior,gate_result,gate_status,final", [
    ("PASS", "success", "READY", "PASS"),
    ("FAIL", "success", "READY", "FAIL"),
    ("PASS", "success", "UNRESOLVED", "FAIL"),
    ("PASS", "failure", "READY", "FAIL"),
    ("PASS", "skipped", "", "FAIL"),
])
def test_pytest_aggregate_keeps_original_coverage_and_fails_unresolved_prerequisites(
        tmp_path, monkeypatch, prior, gate_result, gate_status, final):
    source = _prerequisite_step("pytest-coverage", "Fail closed on unresolved Stage1 prerequisite inventory")
    path = tmp_path / "pytest-coverage.json"
    original = {"status": prior, "markers": {"not integration": {"status": prior, "tests": 100}}}
    path.write_text(json.dumps(original), encoding="utf-8")
    for key, value in _PREREQUISITE_IDENTITY.items():
        monkeypatch.setenv("GITHUB_" + key.upper(), value)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("PREREQUISITE_JOB_RESULT", gate_result)
    monkeypatch.setenv("PREREQUISITE_STATUS", gate_status)
    if final == "PASS":
        exec(compile(source, "<workflow prerequisite aggregate>", "exec"), {})
    else:
        with pytest.raises(SystemExit, match="unresolved pytest coverage or Stage1 prerequisites"):
            exec(compile(source, "<workflow prerequisite aggregate>", "exec"), {})
    result = json.loads(path.read_text())
    assert result["status"] == final and result["markers"] == original["markers"]
    assert result["stage1_prerequisites"] == dict(
        _PREREQUISITE_IDENTITY, job_result=gate_result, status=gate_status or "UNKNOWN",
        artifact=f"pytest-stage1-prerequisites-{COMMIT}-4321-3")
