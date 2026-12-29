"""Verify the source-only Cython input tree independently of old build products."""

import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import numpy_cython_inputs as inputs
from scripts.bootstrap_parity import native_environment
from scripts.numpy_source_frontier import digest


SOURCE = Path(__file__).resolve().parents[2] / "projects/numpy-2.4.4"


def _trees(tmp_path):
    stage = tmp_path.resolve() / "cython"
    directory = stage / "build/pcc-package/meson-build"
    directory.mkdir(parents=True)
    return stage, directory


def test_pinned_cython_package_and_generator_sources(tmp_path):
    package, copies, outputs, rules = inputs.source_plan(SOURCE)
    assert (len(package), len(copies), len(outputs), len(rules)) == (61, 10, 2, 8)
    assert all(package[name] == value for name, value in copies.items())
    assert not set(outputs).intersection(package)
    # A changed pxd matters even if no configured job names it directly.
    tmp_path = tmp_path.resolve()
    inputs._copy(SOURCE, tmp_path, set(package).union(rules))
    assert inputs.source_plan(tmp_path) == (package, copies, outputs, rules)
    for name in ("numpy/random/_common.pxd", inputs.PROVIDER[-1],
                 "numpy/random/_bounded_integers.pyx.in", "numpy/random/meson.build"):
        path = tmp_path / name
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        with pytest.raises(ValueError, match="pinned release"):
            inputs.source_plan(tmp_path)
        path.write_bytes(original)


@pytest.mark.parametrize("fault", [
    "stale", "build", "untrusted", "missing", "wrong",
    # The host's Tempita ends lines as the host does; the pinned output has "\n".
    pytest.param("provider", marks=pytest.mark.pcc_gate(platforms=("linux", "darwin"))),
])
def test_tempita_never_accepts_stale_or_wrong_outputs(tmp_path, monkeypatch, fault):
    stage, directory = _trees(tmp_path)
    compiler = tmp_path / "pcc1"
    compiler.write_bytes(b"compiler")
    runtime = tmp_path / "runtime"
    runtime.write_bytes(b"archive")
    commands = []
    if fault == "stale":
        target = directory / next(iter(inputs.TEMPLATES))
        target.parent.mkdir(parents=True)
        target.write_bytes(b"cached")

    def run(argv, work, env, label, timeout):
        assert env["PATH"] == str(work / "forbidden-host-tool")
        assert "PYTHONPATH" not in env and "PCC_PACKAGE_SITE" not in env
        commands.append(argv)
        if label == "build":
            assert argv[0] == str(compiler) and env["PCC_RUNTIME_ARCHIVE"] == str(runtime)
            assert Path(argv[-3]).read_bytes() == (SOURCE / inputs.DRIVER).read_bytes()
            if fault == "build":
                raise RuntimeError("compiler failure")
            Path(argv[-1]).write_bytes(b"program")
        else:
            assert argv[0] == commands[0][-1]
            if fault == "wrong":
                Path(argv[-1]).write_bytes(b"not an expansion")
            elif fault == "provider":
                (work / "tempita/_tempita.py").write_text("changed")
                subprocess.run([sys.executable, "-B", "-s", "-S", "-E", str(SOURCE / inputs.DRIVER),
                                *argv[1:]], check=True, cwd=work, env=env, timeout=20)

    def check(path):
        if fault == "untrusted" and path != compiler:
            raise ValueError("libpython dependency")
        return []

    monkeypatch.setattr(inputs.renderer, "_run", run)
    monkeypatch.setattr(inputs.renderer, "check_native_linkage", check)
    reason = {"stale": "pre-existing", "build": "compiler failure", "untrusted": "libpython",
              "missing": "regular Cython input", "wrong": "Tempita output differs",
              "provider": "provider differs"}[fault]
    with pytest.raises((ValueError, RuntimeError), match=reason):
        inputs.prepare(SOURCE, stage, directory, compiler=compiler, archive=runtime)
    assert all(command[0] != sys.executable for command in commands)
    assert len(commands) == (3 if fault == "provider" else 2 if fault in ("missing", "wrong") else 1)


@pytest.mark.integration
@pytest.mark.parametrize("owner", ["pcc0", "pcc1"])
def test_cython_tree_matches_stock_tempita(tmp_path, pcc_runtime_archive, owner):
    stage, directory = _trees(tmp_path)
    compiler = Path(os.environ["PCC1_BINARY"]) if owner == "pcc1" else None
    record = inputs.prepare(SOURCE, stage, directory, compiler=compiler, archive=pcc_runtime_archive)
    driver = record["renderer"]
    assert driver["owner"] == owner
    assert driver["runtime_sha256"] == digest(Path(pcc_runtime_archive))
    assert driver["compiler_sha256"] == (digest(compiler) if compiler else None)
    assert len(record["copies"]) == 10 and len(record["templates"]) == 2
    env = native_environment({}, tmp_path)
    for name in record["templates"]:
        expected = tmp_path / Path(name).name
        subprocess.run([sys.executable, "-B", "-E", "-s", "-S", str(SOURCE / inputs.DRIVER),
                        str(SOURCE / (name + ".in")), "-o", str(expected)],
                       cwd=tmp_path, env=env, check=True, timeout=30)
        assert expected.read_bytes() == (directory / name).read_bytes()
    for name in record["copies"]:
        assert (directory / name).read_bytes() == (SOURCE / name).read_bytes()
