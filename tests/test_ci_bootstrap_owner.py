"""Finite ownership/budget contracts, never execution of a native bootstrap."""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import subprocess

import pytest

from tests.ci_validation_support import has_only_validation_plan_dependency

from scripts import ci_bootstrap_partition as partition
from scripts import ci_pytest_markers as gate


OWNED = [node for nodes in partition.OWNERS.values() for node in nodes]


@pytest.mark.parametrize("suffix", ["", "@bootstrap_group"])
def test_remainder_leaves_out_exactly_the_owned_tests(suffix):
    owned = [node + suffix for node in OWNED]
    original = owned + ["tests/test_other.py::test_integration@other"]
    rest, selected, moved = partition.partition_inventory(original, original, "remainder")
    assert rest == selected == original[-1:] and moved == owned
    # A gate may already have removed an owned test from the selection.
    assert partition.partition_inventory(original, original[-1:], "remainder") == (rest, selected, owned)


def test_shard_must_contain_the_owned_tests_of_its_files():
    other = ["tests/test_other.py::test_integration"]
    pressure = list(partition.PRESSURE_NODES)
    files = [partition.PRESSURE_MODULE, "tests/test_other.py"]
    assert partition.partition_inventory(other, other, "remainder", files[1:]) == (other, other, [])
    assert partition.partition_inventory(pressure + other, other, "remainder", files) == (other, other, pressure)
    # A renamed owned test would otherwise run in neither job.
    for nodes in (other, pressure[1:] + other):
        with pytest.raises(ValueError, match="exactly once"):
            partition.partition_inventory(nodes, nodes, "remainder", files)


@pytest.mark.parametrize("bad", ["missing", "duplicate", "extra-owner", "retired-owner"])
def test_single_bootstrap_owner_inventory_is_exact(bad):
    nodes = list(partition.BOOTSTRAP_NODES)
    if bad == "missing":
        nodes.pop()
    elif bad == "duplicate":
        nodes.append(nodes[0])
    elif bad == "extra-owner":
        nodes.append("tests/test_other.py::test_other")
    else:
        nodes = [nodes[0].replace("gc0", "gc1")]
    with pytest.raises(ValueError):
        partition.partition_inventory(nodes, nodes, "bootstrap")


@pytest.mark.parametrize("platform", ["macos-arm64", "linux-aarch64", "linux-x86_64"])
def test_every_integration_job_has_its_owned_watchdog_caps(tmp_path, platform):
    commands = {name: gate.watchdog_command(tmp_path, "integration", platform, partition=name)
                for name in ("bootstrap", "pressure", "remainder")}
    for name, cmd in commands.items():
        assert cmd[cmd.index("--timeout") + 1] == {"bootstrap": "9000", "pressure": "3600", "remainder": "7200"}[name]
        assert cmd[cmd.index("--") + 1:] == gate.execution_command(tmp_path, "integration", name, platform)
        # Only a shard of many tests has a width of its own; the owners of single tests keep the default.
        assert ("-n" in cmd) == (platform in gate.WORKERS and name == "remainder")
        assert "--collect-only" not in cmd and "--no-performance-lock" in cmd
        if platform == "macos-arm64":
            assert cmd[cmd.index("--auto-tree-rss-ceiling-bytes") + 1] == "4294967296"
            assert cmd[cmd.index("--min-tree-rss-bytes") + 1] == "2147483648"
            assert cmd[cmd.index("--darwin-preflight-reserve-bytes") + 1] == "536870912"
        else:
            assert cmd[cmd.index("--max-tree-rss-bytes") + 1] == "17179869184"
    assert commands["bootstrap"][-len(partition.BOOTSTRAP_NODES):] == list(partition.BOOTSTRAP_NODES)
    assert commands["pressure"][-2:] == ["--pressure-owner", str(tmp_path / "pressure")]
    assert commands["remainder"][-1] == "tests" and "-x" not in commands["remainder"]


# A second six-worker pytest tree must not overlap the real allocation probes.
# Use their existing group without reducing either outer or nested worker count.
@pytest.mark.xdist_group(name="worker_resource_fixtures")
def test_actual_six_worker_partition_runs_single_owner_once_then_remainder(tmp_path):
    """Actual harmless pytest bodies, not importing or running the GC fixtures."""
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    (corpus / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts="-n 6 --dist=loadgroup"\n'
        'markers=["integration: finite fixture"]\n')
    for i, node in enumerate(partition.BOOTSTRAP_NODES):
        filename, name = node.split("::")
        path = corpus / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('from pathlib import Path\nimport pytest\npytestmark=pytest.mark.integration\n'
                        + 'def ' + name + '():\n    with Path("owner-' + str(i) + '").open("x") as stream: stream.write("body")\n')
    # The shard that owns this file leaves its tests to the pressure job.
    pressure = corpus / partition.PRESSURE_MODULE
    pressure.write_text(
        'import pytest\n@pytest.mark.integration\n'
        '@pytest.mark.parametrize("backend,tracing", [(0,0),(1,0),(2,0),(3,0),(4,0),(4,1)])\n'
        'def test_pressure_executes_at_legal_gates_on_every_collector(backend, tracing):\n'
        '    raise AssertionError("the pressure job owns this test")\n')
    (corpus / "tests/test_other.py").write_text(
        'from pathlib import Path\nimport pytest\n@pytest.mark.integration\n'
        'def test_other(): Path("remainder-ran").write_text("actual body")\n')
    inventories = []
    for scope in ("bootstrap", "remainder"):
        out = tmp_path / scope
        out.mkdir()
        env = dict(os.environ, PYTHONPATH=str(gate.ROOT), PCC_MARKER_REPORT_DIR=str(out), PCC_MARKER_PARTITION=scope)
        env.pop("PYTEST_ADDOPTS", None)
        # CI basetemp may be inside the repository. Pin this finite corpus
        # root for every xdist worker; never relax exact bootstrap node IDs.
        result = subprocess.run(gate.marker_command(out, "integration", scope)
                                + ["--rootdir", str(corpus)], cwd=corpus,
                                env=env, capture_output=True, text=True, timeout=45)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "created: 6/6 workers" in result.stdout and "LoadGroupScheduling" in result.stdout
        assert gate.summarize(out, "integration", scope)["status"] == "PASS"
        inventories.append(json.loads((out / "inventory-gw0.json").read_text()))
    owner, remainder = inventories
    assert sorted(owner["selected"] + remainder["selected"] + list(partition.PRESSURE_NODES)) == sorted(
        remainder["original_expected"])
    assert sorted(remainder["transferred"]) == sorted(OWNED)
    assert len(list(corpus.glob("owner-*"))) == 1
    assert (corpus / "remainder-ran").read_text() == "actual body"


def test_workflow_keeps_local_owner_exclusive_and_old_postcheck_prerequisites():
    workflow = (gate.ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    nonmac, following = workflow.split("\n  other-platform-native-wheel:", 1)[1].split("\n  pcc1-package-parity:", 1)
    mac = following.split("\n  pytest-markers:", 1)[0]
    for block in (nonmac, mac):
        assert has_only_validation_plan_dependency(block)
        assert block.count("id: bootstrap_owner") == 1
        assert block.index("id: stage1_export") < block.index("id: bootstrap_owner") < block.index("id: native_prior")
        assert "continue-on-error" not in block
        prior = block.split("      - name: Verify the new pcc1 on native prior worker shapes", 1)[1].split("\n      - ", 1)[0]
        assert "!cancelled()" in prior and "steps.stage1_bundle.outcome == 'success'" in prior
        assert "bootstrap_owner" not in prior
        expression = re.search(r"if: \$\{\{ (.+) \}\}", prior).group(1)
        prerequisites = re.findall(r"steps\.([a-z0-9_]+)\.outcome", expression)
        def eligible(failed, legacy=True):
            rendered = re.sub(r"steps\.([a-z0-9_]+)\.outcome",
                              lambda match: repr("failure" if match.group(1) == failed else "success"),
                              expression)
            rendered = rendered.replace("needs.validation-plan.outputs.legacy", repr(str(legacy).lower()))
            rendered = rendered.replace("!cancelled()", "True").replace("&&", " and ").replace("||", " or ")
            # Only the source-owned boolean expression above, no external code.
            return eval(rendered, {"__builtins__": {}}, {})
        assert eligible("bootstrap_owner") and eligible("bootstrap_owner_upload")
        assert all(not eligible(name) for name in prerequisites)
        assert not eligible("bootstrap_owner", legacy=False)
        assert not eligible("bootstrap_owner_upload", legacy=False)
        wheel = block.split("      - name: " + ("Build, install, and execute the native wheel" if block == mac else "Hand the Stage1 pcc1 to the wheel build"), 1)[1].split("\n      - ", 1)[0]
        assert "steps.native_prior.outcome == 'success'" in wheel
        assert "steps.bound_find.outcome == 'success'" in wheel
        assert "steps.qualification_evidence.outcome == 'success'" in wheel
    assert "!inputs.full_chain && inputs.pytest_selection != 'not integration'" in nonmac
    assert "(inputs.full_chain || inputs.pytest_selection != 'not integration')" in mac
    assert "cancel-in-progress: false" in workflow and "queue: max" in workflow
    assert "timeout-minutes: 360" in nonmac and "timeout-minutes: 350" in mac


@pytest.fixture(params=(["windows-x86_64"] if os.name == "nt"
                        else ["linux-x86_64", "windows-x86_64"]))
def in_place_product(tmp_path, monkeypatch, request):
    # Reuse the existing tiny exported-byte fixture. It forbids subprocesses;
    # neither this test nor the fixture compiler is native execution evidence.
    from tests import test_ci_stage1_artifact_export as fixture
    from scripts import ci_stage1_bundle as bundle
    fixture.lease_env.__wrapped__(monkeypatch)
    admitted = fixture.admitted.__wrapped__(tmp_path, monkeypatch)
    # An ELF product requires POSIX file mode bits; Windows chmod cannot
    # create that mode. Exercise the same admission/tamper cases on a PE
    # product there, and both layouts on POSIX.
    if request.param == "windows-x86_64":
        admitted = fixture._as_windows_product(admitted)
        if os.name != "nt":
            compiler = admitted[2]
            fixture._windows_fd_modes(monkeypatch, (compiler, compiler.parent / "canary1.exe"))
    manifest = fixture.exporter.export_bundle(
        admitted[0], admitted[1], fixture.SOURCE, fixture.COMMIT,
        platform_id=request.param,
    )
    return admitted, manifest, tmp_path / fixture.exporter.OUTPUT_DIRECTORY, bundle


def test_in_place_admission_preserves_original_bytes_and_never_extracts(in_place_product, monkeypatch):
    admitted, manifest, directory, bundle = in_place_product
    root = admitted[0]
    before = {name: ((root / name).read_bytes(), (root / name).stat().st_mode)
              for name in manifest["files"]}
    def forbidden(*args, **kwargs):
        raise AssertionError("in-place admission must not extract/build")
    monkeypatch.setattr(bundle.tarfile, "open", forbidden)
    assert bundle.admit_in_place(root, directory, manifest["source"]["commit"],
                                 manifest["platform"], manifest["producer"]) == manifest
    assert all(((root / name).read_bytes(), (root / name).stat().st_mode) == original
               for name, original in before.items())


@pytest.mark.parametrize("tamper", ["compiler", "runtime", "source", "run", "attempt", "platform", "path", "inventory", "stage", "header"])
def test_in_place_admission_rejects_tampered_producer_inputs(in_place_product, tamper):
    admitted, original, directory, bundle = in_place_product
    root = admitted[0]
    manifest = deepcopy(original)
    if tamper in ("compiler", "runtime"):
        (root / manifest["paths"][tamper]).write_bytes(b"changed")
    elif tamper == "source": manifest["source"]["commit"] = "d" * 40
    elif tamper == "run": manifest["producer"]["run_id"] += 1
    elif tamper == "attempt": manifest["producer"]["run_attempt"] += 1
    elif tamper == "platform": manifest["platform"] = "macos-arm64"
    elif tamper == "path": manifest["files"][manifest["paths"]["compiler"]]["source_path"] = "/different"
    elif tamper == "inventory": manifest["files"].pop(manifest["paths"]["runtime"])
    elif tamper == "stage":
        stage = root / manifest["paths"]["stage_receipt"]
        row = json.loads(stage.read_text()); row["status"] = "FAIL"; stage.write_text(json.dumps(row))
    else:
        # Keep size but break real ELF header, even if a receipt hash is edited.
        compiler = root / manifest["paths"]["compiler"]
        data = bytearray(compiler.read_bytes()); data[0] = 0; compiler.write_bytes(data)
        manifest["files"][manifest["paths"]["compiler"]]["sha256"] = bundle.digest(compiler)
        stage_path = root / manifest["paths"]["stage_receipt"]
        stage = json.loads(stage_path.read_text()); stage["compiler"]["sha256"] = bundle.digest(compiler)
        stage_path.write_text(json.dumps(stage))
        shared_path = root / manifest["paths"]["shared_receipt"]
        shared = json.loads(shared_path.read_text()); shared["stages"][0]["sha256"] = bundle.digest(compiler)
        shared_path.write_text(json.dumps(shared))
        for path in (stage_path, shared_path):
            row = manifest["files"][path.relative_to(root).as_posix()]
            row.update(size=path.stat().st_size, sha256=bundle.digest(path))
    (directory / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises((ValueError, KeyError)):
        bundle.admit_in_place(root, directory, original["source"]["commit"],
                              original["platform"], original["producer"])


def test_large_remainder_filter_uses_one_set_and_keeps_exact_item_order(tmp_path, monkeypatch):
    import ast
    import inspect
    from types import SimpleNamespace
    source = ast.parse(inspect.getsource(gate.pytest_configure))
    assignments = [node for node in ast.walk(source) if isinstance(node, ast.Assign)
                   and any(isinstance(target, ast.Name) and target.id == "selected_set" for target in node.targets)]
    assert len(assignments) == 1
    assert ast.dump(assignments[0].value, include_attributes=False) == ast.dump(ast.parse("set(selected)", mode="eval").body, include_attributes=False)
    tests = [node for node in ast.walk(source) if isinstance(node, ast.Compare)
             and any(isinstance(op, (ast.In, ast.NotIn)) for op in node.ops)
             and isinstance(node.left, ast.Attribute) and node.left.attr == "nodeid"]
    assert len(tests) == 2 and all(isinstance(node.comparators[0], ast.Name)
                                  and node.comparators[0].id == "selected_set" for node in tests)
    registered, deselected = [], []
    config = SimpleNamespace(workerinput={"workerid": "gw0"},
                             getoption=lambda name: "integration",
                             pluginmanager=SimpleNamespace(register=lambda plugin, name: registered.append(plugin)),
                             hook=SimpleNamespace(pytest_deselected=lambda items: deselected.extend(items)))
    monkeypatch.setenv("PCC_MARKER_REPORT_DIR", str(tmp_path))
    monkeypatch.setenv("PCC_MARKER_PARTITION", "remainder")
    class Item:
        def __init__(self, nodeid): self.nodeid = nodeid
        def get_closest_marker(self, marker): return object() if marker == "integration" else None
    owned = [Item(node) for node in OWNED]
    remaining = [Item(f"tests/test_large.py::test_{i}") for i in range(10000)]
    items = remaining[:4321] + owned + remaining[4321:]
    gate.pytest_configure(config)
    hook = registered[0].pytest_collection_modifyitems(items)
    next(hook)
    with pytest.raises(StopIteration): next(hook)
    assert items == remaining and deselected == owned
    inventory = json.loads((tmp_path / "inventory-gw0.json").read_text())
    assert inventory["selected"] == [item.nodeid for item in remaining]
    assert inventory["transferred"] == OWNED
    assert sorted(path.name for path in tmp_path.iterdir()) == ["inventory-gw0.json"]


def test_darwin_bootstrap_link_diagnostics_stay_in_owner_and_retain_raw_stderr():
    workflow = (gate.ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    label = 'PCC_STAGE2_LINK_PHASE_TIMING: "1"'
    mac = workflow.split("\n  pcc1-package-parity:",1)[1].split("\n  pytest-markers:",1)[0]
    owner = mac.split("id: bootstrap_owner",1)[1].split("\n      - ",1)[0]
    assert label in owner and workflow.count(label) == 1
    assert "--partition bootstrap --in-place --platform macos-arm64" in owner
    evidence = mac.split("id: qualification_evidence",1)[1].split("\n      - ",1)[0]
    for stage in (2,3):
        assert f"build/bootstrap-pytest-self/profile/stage{stage}.process.stderr" in evidence
        assert f"build/bootstrap-pytest-self/profile/stage{stage}.process.samples.tsv" in evidence
    assert "if: always()" in evidence
