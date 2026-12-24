"""Host dependency probes follow the invoking Python and preserve native isolation."""
from __future__ import annotations

import importlib.util
import os
from pathlib import Path
import shlex
import subprocess
import sys
import sysconfig
from types import SimpleNamespace

import pytest

from pcc.frontends.python import host_interpreter
from pcc.frontends.python import pipeline_dependency_closure as closure


def _probe(kind):
    if kind == "origin":
        return closure._host_find_spec_origin("json")
    return closure._host_sysconfig_roots(["stdlib", "platstdlib"])


def _expected(kind):
    if kind == "origin":
        return importlib.util.find_spec("json").origin
    paths = sysconfig.get_paths()
    return list(dict.fromkeys(
        os.path.realpath(os.path.abspath(paths[key]))
        for key in ("stdlib", "platstdlib") if paths.get(key)
    ))


def _shim(path: Path, marker: Path, *, delegate: bool):
    body = "#!/bin/sh\nprintf 'probe\\n' >> " + shlex.quote(str(marker)) + "\n"
    if delegate:
        body += "exec " + shlex.quote(sys.executable) + ' "$@"\n'
    else:
        body += "exit 19\n"
    path.write_text(body)
    path.chmod(0o755)
    return path


@pytest.mark.parametrize("kind", ["origin", "roots"])
@pytest.mark.parametrize("empty_override", [False, True])
def test_host_default_uses_actual_interpreter_with_conflicting_path(
    monkeypatch, tmp_path, kind, empty_override,
):
    shadow_marker = tmp_path / "shadow-was-run"
    _shim(tmp_path / "python3", shadow_marker, delegate=False)
    monkeypatch.setenv("PATH", str(tmp_path))
    if empty_override:
        monkeypatch.setenv("PCC_HOST_PYTHON", "")
    else:
        monkeypatch.delenv("PCC_HOST_PYTHON", raising=False)
    monkeypatch.setattr(closure, "_HOST_FIND_SPEC_ORIGIN_CACHE", {})

    assert _probe(kind) == _expected(kind)
    assert not shadow_marker.exists()


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
@pytest.mark.parametrize("kind", ["origin", "roots"])
def test_explicit_host_interpreter_is_actually_executed(monkeypatch, tmp_path, kind):
    shadow_marker = tmp_path / "shadow-was-run"
    override_marker = tmp_path / "override-was-run"
    _shim(tmp_path / "python3", shadow_marker, delegate=False)
    override = _shim(tmp_path / "selected-python", override_marker, delegate=True)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setenv("PCC_HOST_PYTHON", str(override))
    monkeypatch.setattr(closure, "_HOST_FIND_SPEC_ORIGIN_CACHE", {})

    assert _probe(kind) == _expected(kind)
    assert override_marker.read_text().splitlines() == ["probe"]
    assert not shadow_marker.exists()


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_probe_cache_reuses_same_interpreter_and_separates_override(monkeypatch, tmp_path):
    first_marker, second_marker = tmp_path / "first.log", tmp_path / "second.log"
    first = _shim(tmp_path / "first-python", first_marker, delegate=True)
    second = _shim(tmp_path / "second-python", second_marker, delegate=True)
    monkeypatch.setattr(closure, "_HOST_FIND_SPEC_ORIGIN_CACHE", {})
    monkeypatch.setenv("PCC_HOST_PYTHON", str(first))
    assert _probe("origin") == _probe("origin") == _expected("origin")
    assert first_marker.read_text().splitlines() == ["probe"]
    monkeypatch.setenv("PCC_HOST_PYTHON", str(second))
    assert _probe("origin") == _expected("origin")
    assert second_marker.read_text().splitlines() == ["probe"]
    monkeypatch.setenv("PCC_HOST_PYTHON", str(first))
    assert _probe("origin") == _expected("origin")
    assert first_marker.read_text().splitlines() == ["probe"]


@pytest.fixture
def one_interpreter(monkeypatch, tmp_path):
    marker = tmp_path / "started.log"
    monkeypatch.setenv("PCC_HOST_PYTHON", str(_shim(tmp_path / "counted", marker, delegate=True)))
    monkeypatch.setattr(closure, "_HOST_FIND_SPEC_ORIGIN_CACHE", {})
    host_interpreter.close()
    yield marker
    host_interpreter.close()


def test_one_interpreter_answers_like_a_new_one(one_interpreter):
    probe = ("import importlib.util, sys\ntry:\n    spec = importlib.util.find_spec(sys.argv[1])\n"
             "except ModuleNotFoundError:\n    spec = None\nprint(spec and spec.origin or '')")
    names = ("json", "json.decoder", "os.path", "collections.abc", "_typing.TypeVar",
             "gettext.gettext", "sys", "no_such_module", "no_such.module")
    expected = [subprocess.run([sys.executable, "-c", probe, name], capture_output=True, text=True, check=True)
                .stdout.strip() for name in names]
    assert [closure._host_find_spec_origin(name) for name in names] == expected
    assert closure._host_sysconfig_roots(["stdlib", "platstdlib"]) == _expected("roots")
    assert one_interpreter.read_text().splitlines() == ["probe"]


def test_an_imported_package_cannot_change_other_answers(one_interpreter, monkeypatch, tmp_path):
    packages = tmp_path / "packages"
    for name, body in (
        ("noisy", "print('noise')\nimport sys\nsys.path.clear()\n"),
        ("broken", "raise ImportError('not here')\n"),
        ("leaving", "import os\nos._exit(0 or 3)\n"),
    ):
        (packages / name).mkdir(parents=True)
        (packages / name / "__init__.py").write_text(body)
        (packages / name / "part.py").write_text("")
    monkeypatch.setenv("PYTHONPATH", str(packages))
    part = str(packages / "noisy" / "part.py")
    assert closure._host_find_spec_origin("noisy.part") == part
    assert closure._host_find_spec_origin("broken.part") == ""
    assert closure._host_find_spec_origin("leaving.part") == ""
    assert closure._host_find_spec_origin("noisy") == str(packages / "noisy" / "__init__.py")
    assert closure._host_find_spec_origin("json") == importlib.util.find_spec("json").origin
    assert one_interpreter.read_text().splitlines() == ["probe"]


def test_an_interpreter_that_ended_is_started_again(one_interpreter):
    origin = importlib.util.find_spec("json").origin
    assert closure._host_find_spec_origin("json") == origin
    process = host_interpreter._running[0].process
    process.kill()
    process.wait()
    closure._HOST_FIND_SPEC_ORIGIN_CACHE.clear()
    assert closure._host_find_spec_origin("json") == origin
    assert one_interpreter.read_text().splitlines() == ["probe", "probe"]


@pytest.mark.parametrize("explicit_override", [False, True])
def test_native_guards_precede_host_interpreter_resolution(monkeypatch, tmp_path, explicit_override):
    marker = tmp_path / "native-must-not-probe"
    selected = _shim(tmp_path / "selected-python", marker, delegate=True)
    if explicit_override:
        monkeypatch.setenv("PCC_HOST_PYTHON", str(selected))
    else:
        monkeypatch.delenv("PCC_HOST_PYTHON", raising=False)
    # No executable attribute: even resolving the new host default here is wrong.
    monkeypatch.setattr(closure, "sys", SimpleNamespace(
        implementation=SimpleNamespace(name="pcc"),
    ))
    assert _probe("origin") == ""
    assert _probe("roots") == []
    assert not marker.exists()


@pytest.mark.parametrize("kind", ["origin", "roots"])
def test_owned_stdlib_only_discovery_runs_no_host_probe(monkeypatch, tmp_path, kind):
    """The self-host chain asks pcc0 for the closure native pcc1 discovers."""
    marker = tmp_path / "probe-was-run"
    probe = _shim(tmp_path / "selected-python", marker, delegate=True)
    monkeypatch.setenv("PCC_HOST_PYTHON", str(probe))
    monkeypatch.setenv("PCC_OWNED_STDLIB_ONLY", "1")
    monkeypatch.setattr(closure, "_HOST_FIND_SPEC_ORIGIN_CACHE", {})

    assert _probe(kind) == ("" if kind == "origin" else [])
    assert closure._locate_stdlib_module_source("turtledemo") is None
    assert not marker.exists()


def test_bootstrap_stages_discover_owned_stdlib_only():
    from scripts import bootstrap, bootstrap_platform

    options = bootstrap.Options({})
    for stage in (1, 2, 3):
        assert bootstrap.stage_environment(stage, options)["PCC_OWNED_STDLIB_ONLY"] == "1"
    assert bootstrap_platform._stage_environment("0")["PCC_OWNED_STDLIB_ONLY"] == "1"
