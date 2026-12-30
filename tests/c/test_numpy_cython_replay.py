"""A recorded Cython job must produce its own input to the C compiler."""

import hashlib
import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts import numpy_compile_census as census
from scripts import numpy_cython_replay as replay


@pytest.fixture
def recorded(tmp_path, monkeypatch):
    source = tmp_path / "original"
    build = source / "build/pcc-package/meson-build"
    (build / "numpy/random").mkdir(parents=True)
    entries = []
    for name, generated in (("input", False), ("expanded", True)):
        rel = Path("numpy/random") / (name + ".pyx")
        path = source / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name)
        if generated:
            (build / rel).write_text("stale configured source")
        arg = (rel if generated else path).as_posix()
        output = rel.as_posix() + ".c"
        entries.append({"command": f"cython -M -3 {arg} -o {output}",
                        "file": arg, "output": output, "directory": str(build)})
        entries.append({"command": f"cc -c {output} -o {output}.o", "file": output,
                        "output": output + ".o", "directory": str(build)})
        (build / output).write_text("stale")
        (build / (output + ".dep")).write_text("stale declarations")
    (build / "compile_commands.json").write_text(json.dumps(entries))
    # Use this miniature source plan instead of the pinned release.
    package = replay.numpy_cython_inputs._package(source)
    copy_name = "numpy/random/expanded.pyx"
    monkeypatch.setattr(replay.numpy_cython_inputs, "source_plan",
                        lambda root: (package, {copy_name: package[copy_name]}, {}, {}))
    copy = tmp_path / "out/generated"
    census.copy_generated(build, copy, replay_cython=True)
    return build, copy, census.read_units(build, copy)


def _record_dependency(command, cwd):
    source = os.path.relpath(command[-3], cwd) if Path(command[-3]).is_absolute() else command[-3]
    (cwd / (command[-1] + ".dep")).write_text(f"{command[-1]}: \\\n  {source}\n")


@pytest.mark.parametrize("fault", ["ok", "target", "missing", "duplicate", "outside", "provider"])
def test_declared_inputs_cannot_come_from_a_host_include_path(tmp_path, fault):
    root = tmp_path.resolve()
    directory = root / "build/pcc-package/meson-build"
    module = Path("numpy/one.pyx")
    output = Path("numpy/one.pyx.c")
    (directory / "numpy").mkdir(parents=True)
    (directory / module).write_text("body")
    (root / "numpy").mkdir()
    (root / "numpy/dep.pxd").write_text("source")
    paths = [str(module), os.path.relpath(root / "numpy/dep.pxd", directory)]
    if fault == "missing":
        paths.pop(0)
    elif fault == "duplicate":
        paths.append(str(module))
    elif fault in ("outside", "provider"):
        extra = root / ("Cython/Includes/extra.pxd" if fault == "provider" else "old/dep.pxd")
        extra.parent.mkdir(parents=True)
        extra.write_text("other")
        paths.append(str(extra))
    target = "old" if fault == "target" else str(output)
    (directory / (str(output) + ".dep")).write_text(" \\\n  ".join([target + ":", *paths]) + "\n")
    def read():
        return replay.numpy_cython_inputs.dependencies(directory, output, "configured/numpy/one.pyx")
    if fault == "ok":
        assert read() == {"source/numpy/dep.pxd": hashlib.sha256(b"source").hexdigest(),
                          "configured/numpy/one.pyx": hashlib.sha256(b"body").hexdigest()}
    else:
        with pytest.raises(ValueError, match="Cython"):
            read()


def test_no_recorded_c_is_reused(recorded, tmp_path, monkeypatch):
    build, copy, units = recorded
    seen = []

    def invoke(command, cwd, env, **kwargs):
        assert env["PATH"] == env["CC"] == "/nonexistent"
        assert "PYTHONPATH" not in env
        assert command[1:3] == ["-M", "-3"]
        text = (cwd / command[-3]).read_text()
        target = cwd / command[-1]
        assert not target.exists()
        target.write_text("fresh " + text)
        _record_dependency(command, cwd)
        seen.append(text)
        return SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(replay.subprocess, "run", invoke)
    monkeypatch.setattr(replay, "check_native_linkage", lambda _: [])
    tool = tmp_path / "generator"
    tool.write_bytes(b"test executable")
    report = replay.regenerate(build, copy, units, tool, limited_api="0x030e0000")
    assert seen == ["input", "expanded"]
    assert not (copy / "numpy/random/expanded.pyx").exists()
    assert not list(copy.rglob("*.pyx.c.dep"))
    for row, unit in zip(report["outputs"], units, strict=True):
        depfile = Path(unit["source"] + ".dep")
        assert row["depfile_sha256"] == hashlib.sha256(depfile.read_bytes()).hexdigest()
    assert (build / "numpy/random/expanded.pyx").read_text() == "stale configured source"
    assert [Path(unit["source"]).read_text() for unit in units] == ["fresh input", "fresh expanded"]
    assert all(unit["defines"] == ["-DPy_LIMITED_API=0x030e0000"] for unit in units)
    assert len(report["outputs"]) == 2
    assert all(row["status"] == "generated" for row in report["outputs"])
    assert (build / "numpy/random/input.pyx.c").read_text() == "stale"


@pytest.mark.parametrize("error", ["partial", "missing", "different"])
def test_failed_generation_stops_before_object_emission(error, recorded, tmp_path, monkeypatch):
    build, copy, units = recorded
    tool = tmp_path / "generator"
    tool.write_bytes(b"test executable")
    monkeypatch.setattr(replay, "check_native_linkage", lambda _: [])

    def invoke(command, cwd, **kwargs):
        if error != "missing":
            (cwd / command[-1]).write_text("wrong")
        return SimpleNamespace(returncode=int(error == "partial"), stderr=b"generator error")

    monkeypatch.setattr(replay.subprocess, "run", invoke)
    report = replay.regenerate(build, copy, units, tool, reference=build)
    assert all(row["status"] == "failed" for row in report["outputs"])
    monkeypatch.setattr(replay.subprocess, "run", lambda *a, **k: pytest.fail("compiled failed output"))
    for unit in units:
        failed = census.compile_unit(unit, tmp_path / "objects", [], "arm64-apple-darwin")
        assert failed["status"] == "generation-failed" and failed["error"]
    assert not (tmp_path / "objects").exists()


def test_recorded_command_must_produce_the_named_c_input(recorded):
    build, _, _ = recorded
    commands = build / "compile_commands.json"
    entries = json.loads(commands.read_text())
    entries[0]["output"] = "../other.pyx.c"
    commands.write_text(json.dumps(entries))
    with pytest.raises(ValueError, match="invalid or duplicate Cython output"):
        replay._jobs(build)


def test_recorded_input_cannot_leave_the_staged_source(recorded):
    build, _, _ = recorded
    commands = build / "compile_commands.json"
    entries = json.loads(commands.read_text())
    job = entries[0]
    outside = (build.parents[2] / "numpy/../other.pyx").as_posix()
    job["command"] = job["command"].replace(job["file"], outside)
    job["file"] = outside
    commands.write_text(json.dumps(entries))
    with pytest.raises(ValueError, match="invalid configured Cython input"):
        replay._jobs(build)


def test_replay_and_reference_cannot_share_outputs(recorded, tmp_path, monkeypatch):
    build, copy, units = recorded
    tool = tmp_path / "generator"
    tool.write_bytes(b"tool")
    monkeypatch.setattr(replay, "check_native_linkage", lambda _: [])
    reference = copy.parent / "cython/build/pcc-package/meson-build"
    reference.mkdir(parents=True)
    with pytest.raises(ValueError, match="independent"):
        replay.regenerate(build, copy, units, tool, reference=reference)


def test_a_script_is_not_a_native_generator(recorded, tmp_path):
    build, copy, units = recorded
    tool = tmp_path / "generator"
    tool.write_bytes(b"#!/bin/sh\n" + b"#" * 80)
    with pytest.raises(ValueError, match="unsupported native image"):
        replay.regenerate(build, copy, units, tool)


@pytest.mark.parametrize("platform,key,name", [
    ("darwin", "DYLD_LIBRARY_PATH", "libzstd.1.dylib"),
    ("linux", "LD_LIBRARY_PATH", "libzstd.so.1"),
])
def test_generator_only_sees_the_staged_zstd(recorded, tmp_path, monkeypatch, platform, key, name):
    build, copy, units = recorded
    tool = tmp_path / "generator"
    provider = tmp_path / "zstd"
    tool.write_bytes(b"tool")
    provider.write_bytes(b"provider")
    inspected = []

    def check(path):
        inspected.append(path)
        return []

    def invoke(command, cwd, env, **kwargs):
        root = Path(env[key])
        assert root != provider.parent
        assert list(root.iterdir()) == [root / name]
        assert (root / name).read_bytes() == b"provider"
        assert inspected == [tool.resolve(), root / name]
        assert "PYTHONPATH" not in env and "PYTHONHOME" not in env
        assert "LD_PRELOAD" not in env and "DYLD_INSERT_LIBRARIES" not in env
        assert not {"PCC_PACKAGE_SITE", "PYTHONUSERBASE", "CYTHON_INCLUDE_PATH", "PCC_RUNTIME_ARCHIVE"} & env.keys()
        (cwd / command[-1]).write_text("fresh")
        _record_dependency(command, cwd)
        return SimpleNamespace(returncode=0, stderr=b"")

    monkeypatch.setattr(replay.sys, "platform", platform)
    monkeypatch.setattr(replay, "check_native_linkage", check)
    monkeypatch.setattr(replay.subprocess, "run", invoke)
    for variable in ("PCC_PACKAGE_SITE", "PYTHONUSERBASE", "CYTHON_INCLUDE_PATH", "PCC_RUNTIME_ARCHIVE"):
        monkeypatch.setenv(variable, "host path")
    monkeypatch.setenv(key, "inherited")
    monkeypatch.setenv("LD_PRELOAD", "inherited")
    monkeypatch.setenv("DYLD_INSERT_LIBRARIES", "inherited")
    report = replay.regenerate(build, copy, units, tool, zstd=provider)
    assert os.environ[key] == "inherited"
    assert report["zstd"]["sha256"] == hashlib.sha256(b"provider").hexdigest()
    assert report["zstd"]["name"] == name
    assert all(row["status"] == "generated" for row in report["outputs"])
