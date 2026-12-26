"""The NumPy scalar configuration must use exactly one native renderer."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

from scripts import numpy_meson_renderer as renderer


@pytest.fixture
def render_inputs(tmp_path, monkeypatch):
    source = tmp_path / "source"
    source.mkdir()
    (source / "template").write_bytes(b"stock")
    package = source / renderer.MESON_ROOT / "mesonbuild"
    package.mkdir(parents=True)
    (package / "options.py").write_bytes(b"options")
    monkeypatch.setattr(renderer, "MESONBUILD_SHA256", renderer._mesonbuild_digest(source.resolve()))
    compiler = tmp_path / "pcc1"
    compiler.write_bytes(b"compiler")
    runtime = tmp_path / "lib.a"
    runtime.write_bytes(b"runtime")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(tmp_path / "wrong.a"))
    monkeypatch.setenv("PYTHONPATH", "host modules")
    monkeypatch.setenv("PCC_PACKAGE_SITE", "host packages")
    monkeypatch.setenv("PCC_HOST_PYTHON", sys.executable)
    monkeypatch.setattr(renderer, "plan", lambda src, manifest: {
        "source_sha256": {"template": renderer.digest(src / "template")},
        "cpu_values": {"P": "NPY_"},
    })
    monkeypatch.setattr(renderer, "CPU_SHA256", renderer.sha(b"scalar"))
    return source, compiler, runtime


@pytest.mark.parametrize("native", [False, True])
def test_only_the_selected_compiler_builds_the_renderer(tmp_path, render_inputs, monkeypatch, native):
    source, compiler, runtime = render_inputs
    work = tmp_path / "build"
    programs = []
    checked = []

    def fake_linkage(path):
        checked.append(path)
        return ["system"]

    def run(argv, *, cwd, env, **kwargs):
        programs.append(argv[0])
        assert cwd == work
        assert all(env[name] == str(work / "forbidden-host-tool") for name in (
            "PCC_HOST_PYTHON", "PCC_HOST_PCC", "CC", "CXX", "LD", "AR", "PATH"))
        if len(programs) == 1:
            assert argv[:-5] == ([str(compiler)] if native else [sys.executable, "-S", "-m", "pcc"])
            assert argv[-5:-3] == ["--backend=self", "--no-cache"] and argv[-2] == "-o"
            assert Path(argv[-3]).read_bytes() == renderer.STOCK_RENDER.encode()
            assert env.get("PYTHONPATH") == (None if native else str(renderer.ROOT))
            assert env["PCC_PACKAGE_SITE"] == str(source / renderer.MESON_ROOT)
            assert env["PCC_RUNTIME_ARCHIVE"] == str(runtime)
            Path(argv[-1]).write_bytes(b"renderer")
        else:
            assert not ({"PYTHONPATH", "PCC_RUNTIME_ARCHIVE", "PCC_PACKAGE_SITE"} & env.keys())
            assert Path(argv[0]) == checked[-1] and Path(argv[0]).read_bytes() == b"renderer"
            assert argv[1:3] == [str(source / renderer.MESON_ROOT), str(source / renderer.CPU_TEMPLATE)]
            assert json.loads(Path(argv[4]).read_text()) == {"P": "NPY_"}
            Path(argv[3]).write_bytes(b"scalar")
        return subprocess.CompletedProcess(argv, 0)

    monkeypatch.setattr(renderer, "check_native_linkage", fake_linkage)
    monkeypatch.setattr(renderer.subprocess, "run", run)
    payload, proof = renderer.render_scalar_header(source, work, compiler=compiler if native else None,
                                                   archive=runtime)
    assert len(programs) == 2 and len(checked) == (2 if native else 1)
    assert payload == b"scalar" and proof["header_sha256"] == renderer.sha(payload)
    assert proof["owner"] == ("pcc1" if native else "pcc0")
    assert proof["compiler_sha256"] == (renderer.digest(compiler) if native else None)
    assert proof["runtime_sha256"] == renderer.digest(runtime)
    assert proof["renderer_sha256"] == renderer.sha(b"renderer")
    assert proof["mesonbuild_sha256"] == renderer.MESONBUILD_SHA256
    assert proof["libraries"] == ["system"]


@pytest.mark.parametrize(("fault", "reason"), [
    ("compiler", "build failed"), ("stale", "pre-rendered"), ("link", "libpython"),
    ("package", "inputs changed"),
    ("failure", "run failed"), ("missing", "regular CPU header"), ("output", "differs"),
    ("template", "inputs changed"), ("runtime", "inputs changed"), ("values", "inputs changed"),
])
def test_fail_closed_without_a_host_retry(tmp_path, render_inputs, monkeypatch, fault, reason):
    source, compiler, runtime = render_inputs
    calls = []

    def check(path):
        if fault == "link" and path != compiler:
            raise ValueError("libpython")
        return []

    def run(argv, *, cwd, **kwargs):
        calls.append(argv[0])
        assert sys.executable not in argv
        if len(calls) == 1:
            Path(argv[-1]).write_bytes(b"renderer")
            if fault == "stale":
                (cwd / renderer.CPU_HEADER).write_bytes(b"scalar")
            return subprocess.CompletedProcess(argv, int(fault == "compiler"))
        if fault != "missing":
            Path(argv[3]).write_bytes(b"wrong" if fault == "output" else b"scalar")
        if fault == "package":
            (source / renderer.MESON_ROOT / "mesonbuild" / "options.py").write_bytes(b"changed")
        if fault in ("template", "runtime", "values"):
            {"template": source / "template", "runtime": runtime, "values": Path(argv[4])}[fault].write_bytes(b"x")
        return subprocess.CompletedProcess(argv, int(fault == "failure"))

    monkeypatch.setattr(renderer, "check_native_linkage", check)
    monkeypatch.setattr(renderer.subprocess, "run", run)
    with pytest.raises((ValueError, RuntimeError), match=reason):
        renderer.render_scalar_header(source, tmp_path / "render", compiler=compiler, archive=runtime)
    assert len(calls) == (1 if fault in ("compiler", "stale", "link") else 2)


@pytest.mark.parametrize("change", ["edit", "missing", "extra"])
def test_check_dependency_tree_before_running_the_build(tmp_path, render_inputs, monkeypatch, change):
    source, compiler, runtime = render_inputs
    package = source / renderer.MESON_ROOT / "mesonbuild"
    original = package / "options.py"
    if change == "edit":
        original.write_bytes(b"modified")
    elif change == "missing":
        original.unlink()
    else:
        (package / "shadow.py").write_bytes(b"extra")
    monkeypatch.setattr(renderer, "_run", lambda *args: pytest.fail("ran a modified provider"))
    with pytest.raises(ValueError, match="mesonbuild package differs"):
        renderer.render_scalar_header(source, tmp_path / "build", compiler=compiler, archive=runtime)
