"""Decimal provider contracts (not evidence of native decimal arithmetic)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import platform
import struct
import subprocess
import sys

import pytest

from scripts import ci_decimal_oracle as oracle
from scripts.ci_pytest_shards import file_plan, SHARD_COUNTS, TORTURE_FILE, TORTURE_SHARDS, test_files as all_test_files


def test_actual_missing_c_accelerator_is_refused():
    # Execute the same probe with the C module absent, independently of
    # whether this platform's ordinary interpreter includes it.
    def pure(command, **kwargs):
        assert command[1:4] == ["-I", "-B", "-c"]
        command = [*command[:4], 'import sys; sys.modules["_decimal"] = None\n' + command[4]]
        return subprocess.run(command, **kwargs)

    with pytest.raises(oracle.OracleError, match="C-accelerated decimal oracle failed"):
        oracle.qualify(sys.executable, oracle.pinned_version(), run=pure)


def identity():
    return dict(implementation="cpython", version=[int(part) for part in oracle.pinned_version().split(".")],
                releaselevel="final", system=platform.system(), machine=platform.machine(),
                pointer_bits=8 * struct.calcsize("P"), executable=sys.executable,
                accelerator="built-in", libmpdec="model", checked=True)


@pytest.mark.parametrize("changes", (
    {"implementation": "pypy"}, {"version": [3, 15, 2]}, {"releaselevel": "candidate"},
    {"machine": "other-arch"}, {"pointer_bits": 8 * struct.calcsize("P") + 32},
    {"system": "other-os"}, {"checked": False}, {"checked": 1}, {"accelerator": None},
    {"executable": "/not/the/invoked/python"}, {"libmpdec": ""},
))
def test_candidate_identity_or_semantics_drift_is_rejected(changes):
    def unqualified(command, **kwargs):
        assert command == [sys.executable, "-I", "-B", "-c", oracle.PROBE]
        assert kwargs["timeout"] == 30
        return subprocess.CompletedProcess(command, 0, json.dumps(dict(identity(), **changes)), "")

    with pytest.raises(oracle.OracleError, match="not admitted"):
        oracle.qualify(sys.executable, oracle.pinned_version(), run=unqualified)


def test_current_inventory_has_one_decimal_remainder_owner():
    groups = file_plan(all_test_files(oracle.ROOT), "integration")
    owners = [shard for shard, files in groups.items() if oracle.MODULE in files]
    assert len(owners) == 1 and owners[0] not in TORTURE_SHARDS
    for index in range(1, SHARD_COUNTS["integration"] + 1):
        shard = f"{index}/{SHARD_COUNTS['integration']}"
        assert oracle.owns_decimal(oracle.ROOT, "integration", "remainder", shard) == (shard == owners[0])
    assert not oracle.owns_decimal(oracle.ROOT, "not integration", "all", "")
    assert not oracle.owns_decimal(oracle.ROOT, "integration", "pressure", "")
    assert all(not oracle.owns_decimal(oracle.ROOT, "integration", "remainder", shard)
               for shard in TORTURE_SHARDS)


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "checkout"
    (root / oracle.MODULE).parent.mkdir(parents=True)
    (root / oracle.MODULE).touch()
    (root / TORTURE_FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / TORTURE_FILE).touch()
    (root / ".python-version").write_text(oracle.pinned_version() + "\n")
    groups = file_plan(all_test_files(root), "integration")
    shard, = [name for name, files in groups.items() if oracle.MODULE in files]
    assert shard not in TORTURE_SHARDS
    return root, shard, tmp_path / "managed", tmp_path / "github-env", tmp_path / "receipt.json"


def forbidden(*args, **kwargs):
    raise AssertionError("unowned or invalid explicit provider attempted provisioning")


def test_nonowners_never_probe_install_or_export(setup):
    root, shard, install, envfile, receipt = setup
    count = SHARD_COUNTS["integration"]
    wrong = f"2/{count}" if shard == f"1/{count}" else f"1/{count}"
    for marker, partition, selected in (("not integration", "all", ""),
                                        ("integration", "pressure", ""),
                                        ("integration", "remainder", wrong),
                                        *(("integration", "remainder", name) for name in TORTURE_SHARDS)):
        result = oracle.prepare(root, marker, partition, selected, install_dir=install,
                                github_env=envfile, receipt=receipt, probe=forbidden, run=forbidden)
        assert result["status"] == "NOT_OWNED"
        assert not envfile.exists() and not install.exists()
        assert json.loads(receipt.read_text()) == result


@pytest.mark.parametrize("explicit", (False, True))
def test_qualified_provider_needs_no_download(setup, explicit):
    root, shard, install, envfile, receipt = setup
    env = {oracle.ENV: sys.executable} if explicit else {}
    result = oracle.prepare(root, "integration", "remainder", shard, install_dir=install,
        github_env=envfile, receipt=receipt, environ=env,
        probe=lambda path, version: dict(invocation=path), run=forbidden)
    assert result["provider"] == ("explicit" if explicit else "host")
    assert result["status"] == "ADMITTED"
    assert envfile.read_text() == oracle.ENV + "=" + sys.executable + "\n"
    assert not install.exists()


def test_invalid_test_time_override_is_not_replaced():
    with pytest.raises(oracle.OracleError, match="absolute executable path"):
        oracle.oracle_python(environ={oracle.ENV: "missing-relative-python"})


def test_explicit_invalid_provider_never_silently_falls_back(setup):
    root, shard, install, envfile, receipt = setup

    def reject(path, version):
        assert path == "/wrong/python"
        raise oracle.OracleError("invalid explicit accelerator")

    with pytest.raises(oracle.OracleError, match="invalid explicit accelerator"):
        oracle.prepare(root, "integration", "remainder", shard, install_dir=install,
            github_env=envfile, receipt=receipt, environ={oracle.ENV: "/wrong/python"},
            probe=reject, run=forbidden)
    assert not envfile.exists()
    assert json.loads(receipt.read_text())["status"] == "FAILED"


@pytest.mark.parametrize("bad", (None, "outside", "unqualified"))
def test_only_missing_host_oracle_provisions_dedicated_managed_python(setup, bad):
    root, shard, install, envfile, receipt = setup
    managed = install / "cpython" / "bin" / "python"
    commands = []
    env = {"PATH": "/existing/bin", "VIRTUAL_ENV": "/synced/project/.venv"}
    version = oracle.pinned_version(root)

    def probe(path, required):
        assert required == version
        if path == sys.executable or bad == "unqualified":
            raise oracle.OracleError("missing C accelerator")
        assert path == str(managed)
        return dict(invocation=path)

    def run(command, **kwargs):
        commands.append(command)
        assert kwargs["env"] == dict(env, UV_PYTHON_INSTALL_DIR=str(install))
        assert kwargs["cwd"] == root
        stdout = ""
        if command[2] == "find":
            # Hosted run #54 selected project .venv despite --no-project.
            # Only the documented system search excludes that active venv.
            if "--system" not in command:
                stdout = env["VIRTUAL_ENV"] + "/bin/python\n"
            else:
                stdout = "/outside/python\n" if bad == "outside" else str(managed) + "\n"
        return subprocess.CompletedProcess(command, 0, stdout, "")

    def prepare():
        return oracle.prepare(root, "integration", "remainder", shard, install_dir=install,
            github_env=envfile, receipt=receipt, environ=env, probe=probe, run=run)

    if bad:
        with pytest.raises(oracle.OracleError):
            prepare()
        assert not envfile.exists()
        assert json.loads(receipt.read_text())["status"] == "FAILED"
    else:
        result = prepare()
        assert result["provider"] == "uv-managed" and result["status"] == "ADMITTED"
        assert envfile.read_text() == oracle.ENV + "=" + str(managed) + "\n"
    assert commands == [
        ["uv", "python", "install", "--managed-python", "--no-bin", version],
        ["uv", "python", "find", "--system", "--managed-python", "--no-project", version]]
    assert env == {"PATH": "/existing/bin", "VIRTUAL_ENV": "/synced/project/.venv"}


def test_workflow_preflight_is_test_scoped_and_path_survives_marker_harness(monkeypatch):
    from scripts.ci_worker_size_prior_gate import environment

    workflow = (oracle.ROOT / ".github/workflows/pcc1-package-parity.yml").read_text()
    job = workflow.split("\n  pytest-markers:\n", 1)[1].split("\n  pytest-coverage:\n", 1)[0]
    name = "Admit the pinned C decimal oracle for its owning integration shard"
    step = job.split("      - name: " + name, 1)[1].split("\n      - name:", 1)[0]
    assert workflow.count("python -m scripts.ci_decimal_oracle") == 1
    assert "runner.os == 'Linux' && matrix.marker == 'integration' && matrix.partition == 'remainder'" in step
    assert '--shard "${{ matrix.shard }}"' in step and '--github-env "$GITHUB_ENV"' in step
    assert "continue-on-error" not in step
    assert job.index("uv sync --frozen --dev") < job.index(name) < job.index("Execute the complete marker selection")
    assert "build/pytest-markers/decimal-oracle.json" in job

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv(oracle.ENV, "/admitted/decimal-only/python")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    # The worker-prior preflight owns its compiler selection; the marker
    # shard itself injects a different compiler variable. Exercise both paths.
    monkeypatch.setenv("PCC_TEST_COMPILER", "/marker/admitted/pcc1")
    with pytest.raises(AssertionError, match="use the explicit pcc0/pcc1 fixture parameter"):
        environment()
    monkeypatch.delenv("PCC_TEST_COMPILER")
    assert environment()[oracle.ENV] == "/admitted/decimal-only/python"
    # The test itself admits this explicit value, not the project's Python.
    requested = []
    monkeypatch.setattr(oracle, "qualify", lambda path, version: requested.append(
        (path, version)) or {"invocation": path})
    assert oracle.oracle_python() == "/admitted/decimal-only/python"
    assert requested == [("/admitted/decimal-only/python", oracle.pinned_version())]
