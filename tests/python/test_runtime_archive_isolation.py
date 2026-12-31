from __future__ import annotations

import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest


def _symlinks_available() -> bool:
    # Windows creates symlinks only with the privilege or developer mode.
    # Elsewhere a failure to create one is a failure of the test.
    if sys.platform != "win32":
        return True
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        try:
            os.symlink(directory, os.path.join(directory, "alias"), target_is_directory=True)
        except OSError:
            return False
    return True


@pytest.mark.pcc_gate(probe=_symlinks_available)
def test_runtime_library_source_checks_physical_owner(tmp_path):
    from pcc.frontends.python.pipeline_runtime_archive import is_library_source, library_source_name

    runtime = tmp_path / "runtime"
    py = runtime / "py"
    py.mkdir(parents=True)
    module = py / "unit.py"
    module.write_text("value = 1\n")
    other = runtime / "py-other"
    other.mkdir()
    foreign = other / "unit.py"
    foreign.write_text("value = 2\n")
    alias = tmp_path / "alias"
    alias.symlink_to(runtime, target_is_directory=True)
    (py / "outside.py").symlink_to(foreign)
    assert is_library_source(str(runtime), str(alias / "py" / "unit.py"))
    assert is_library_source(str(alias), str(module))
    assert not is_library_source(str(runtime), str(foreign))
    assert not is_library_source(str(runtime), str(py / "outside.py"))
    # What the module records as its file does not say where the runtime is.
    assert library_source_name(str(runtime), str(alias / "py" / "unit.py")) == "pcc/runtime/py/unit.py"
    copied = tmp_path / "py_runtime_gc_pressure" / "py" / "unit.py"
    assert library_source_name(str(runtime), str(copied)) == "pcc/runtime/py/unit.py"
    assert library_source_name(str(runtime), str(foreign)) == ""


@pytest.fixture
def darwin_archive_policy(monkeypatch):
    """Exercise the retained Make reference policy on every test host.

    Linux/Windows configuration-aware selection is covered separately by
    test_owned_runtime_selection; these cases specify the Darwin route.
    """
    from pcc.frontends.python import pipeline_runtime_archive

    class DarwinSys:
        # Only the platform differs; implementation, stderr, ... stay real.
        platform = "darwin"

        def __getattr__(self, name):
            return getattr(sys, name)

    monkeypatch.setattr(pipeline_runtime_archive, "sys", DarwinSys())
    # The owned in-process builder is the default; these cases exercise the
    # explicit Make reference path, so they select it.
    monkeypatch.setenv("PCC_RUNTIME_BUILD", "make")
    # These tests own their isolated source/archives, not the coordinator's
    # admitted production archive or forced configuration rebuild input.
    for name in ("PCC_RUNTIME_ARCHIVE", "PCC_RUNTIME_DIR", "PCC_REFCOUNT_KIND"):
        monkeypatch.delenv(name, raising=False)


def _install_reference_make_fixture(monkeypatch, tmp_path, fake_make):
    from pcc.frontends.python import pipeline, pipeline_runtime_archive as owner

    real_admission = owner.require_native_provisioning_allowed
    monkeypatch.setattr(pipeline, "_run_runtime_make", fake_make)

    def admit_only_installed_fake():
        if (pipeline._run_runtime_make is not fake_make
                or not Path(pipeline._PY_RUNTIME_DIR).resolve().is_relative_to(tmp_path.resolve())):
            real_admission()

    monkeypatch.setattr(owner, "require_native_provisioning_allowed", admit_only_installed_fake)


def _install_make_runner_fixture(monkeypatch, fake_run):
    from pcc.frontends.python import pipeline_runtime_archive as owner

    real_admission = owner.require_native_provisioning_allowed
    runner = SimpleNamespace(run=fake_run)
    monkeypatch.setattr(owner, "subprocess", runner)

    def admit_only_installed_fake():
        if owner.subprocess is not runner or runner.run is not fake_run:
            real_admission()

    monkeypatch.setattr(owner, "require_native_provisioning_allowed", admit_only_installed_fake)


def _install_noop_runner(monkeypatch, *, path=None):
    calls = []

    def run(command, **kwargs):
        # Exercise the original harmless child only, never Make or a compiler.
        # Fail before any other command can cross the test reservation.
        assert command == [sys.executable, "-c", "pass"]
        if path is not None:
            assert kwargs["env"]["PATH"] == path
        calls.append(command)
        return subprocess.run(command, **kwargs)

    _install_make_runner_fixture(monkeypatch, run)
    return calls


def test_reference_make_fixture_keeps_real_provisioning_guard(tmp_path, monkeypatch, darwin_archive_policy):
    from pcc.frontends.python import pipeline

    runtime_root = tmp_path / "runtime"
    runtime_root.mkdir()
    (runtime_root / "Makefile").write_text("all:\n", encoding="utf-8")
    archive = runtime_root / "libpy_runtime_pcc_py.a"
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_DIR", str(runtime_root))
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_ARCHIVE_PCC_PY", str(archive))
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "1")
    real_make = pipeline._run_runtime_make
    _install_reference_make_fixture(monkeypatch, tmp_path, lambda *_a, **_k: pytest.fail("fake no longer installed"))
    monkeypatch.setattr(pipeline, "_run_runtime_make", real_make)
    with pytest.raises(pipeline.PyPipelineError, match="automatic native test provisioning is disabled"):
        pipeline._ensure_runtime(False)
    assert not archive.exists() and not (runtime_root / ".pcc-runtime-build.lock").exists()


def test_runtime_archive_provenance_stamp_target_cli(tmp_path):
    from pcc.tools.runtime_archive_provenance import main
    from pcc.frontends.python.pipeline_runtime_archive import target_id

    archive = tmp_path / "libpy_runtime_pcc_py.a"
    archive.write_bytes(b"archive")
    assert main([
        "stamp-target",
        "--archive", str(archive),
        "--host-target-triple", "arm64-apple-darwin",
    ]) == 0
    assert Path(str(archive) + ".target").read_text(encoding="ascii") == (
        target_id("arm64-apple-darwin") + "\n"
    )

def _write_valid_production_runtime_archive(runtime_root: Path) -> Path:
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.backend.ar_writer import write_archive
    from pcc.tools.runtime_archive_provenance import (
        assemble_runtime_archive_manifest,
        capi_inventory_path_for_archive,
        write_pcc_python_receipt,
    )

    source = runtime_root / "py" / "member.py"
    ir_path = runtime_root / "build_py" / "member.ll"
    object_path = runtime_root / "build_py" / "member.o"
    source.parent.mkdir(parents=True, exist_ok=True)
    object_path.parent.mkdir(parents=True, exist_ok=True)
    source.write_text("def member() -> int:\n    return 1\n", encoding="utf-8")
    target_triple = "arm64-apple-darwin"
    ir_text = (
        f'target triple = "{target_triple}"\n'
        "define i32 @member() {\nentry:\n  ret i32 1\n}\n"
    )
    ir_path.write_text(ir_text, encoding="utf-8")
    object_path.write_bytes(emit_owned_object(ir_text, target_triple))
    write_pcc_python_receipt(
        object_path=object_path,
        ir_path=ir_path,
        source_path=source,
        runtime_root=runtime_root,
        target_triple=target_triple,
    )
    archive = runtime_root / "libpy_runtime_pcc_py.a"
    archive.write_bytes(write_archive([(object_path.name, object_path.read_bytes())]))
    capi_inventory_path_for_archive(archive).write_bytes(b"PyRuntime_IsolationAnchor\n")
    assemble_runtime_archive_manifest(
        archive,
        [object_path],
        runtime_root=runtime_root,
    )
    return archive


def test_runtime_make_never_captures_away_build_diagnostics(tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline

    calls: list[dict] = []

    def fake_run(command, **kwargs):
        calls.append({"command": command, **kwargs})

    monkeypatch.setattr(pipeline, "_PY_RUNTIME_DIR", str(tmp_path))
    _install_make_runner_fixture(monkeypatch, fake_run)
    pipeline._run_runtime_make(["make", "runtime"], verbose=False)

    assert len(calls) == 1
    assert calls[0]["check"] is True
    assert calls[0]["capture_output"] is False
    assert not (tmp_path / ".pcc-runtime-build.lock").exists()


def test_runtime_make_mock_keeps_real_provisioning_guard(tmp_path, monkeypatch):
    from pcc.driver.native_provisioning import NativeProvisioningError
    from pcc.frontends.python import pipeline_runtime_archive as owner

    real_runner = owner.subprocess
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "1")
    _install_make_runner_fixture(monkeypatch, lambda *_a, **_k: pytest.fail("fake no longer installed"))
    monkeypatch.setattr(owner, "subprocess", real_runner)
    with pytest.raises(NativeProvisioningError, match="automatic native test provisioning is disabled"):
        owner.run_runtime_make(str(tmp_path), ["never-execute"], verbose=False)
    assert not (tmp_path / ".pcc-runtime-build.lock").exists()


def test_runtime_make_reclaims_dead_owner_lock(tmp_path: Path, monkeypatch):
    from pcc.frontends.python.pipeline_runtime_archive import run_runtime_make

    lock = tmp_path / ".pcc-runtime-build.lock"
    lock.mkdir()
    (lock / "owner").write_text("99999999\n", encoding="ascii")
    calls = _install_noop_runner(monkeypatch)

    run_runtime_make(
        str(tmp_path),
        [sys.executable, "-c", "pass"],
        verbose=False,
    )

    assert not lock.exists()
    assert calls == [[sys.executable, "-c", "pass"]]


def _live_owner_lock(tmp_path: Path) -> Path:
    lock = tmp_path / ".pcc-runtime-build.lock"
    lock.mkdir()
    (lock / "owner").write_text(str(os.getpid()) + "\n", encoding="ascii")
    return lock


def test_runtime_build_lock_waits_for_a_live_owner_past_five_minutes(tmp_path: Path, monkeypatch):
    """A cold runtime build under load can hold the lock for more than five
    minutes; a second compile must wait for that live owner, not fail."""
    from pcc.frontends.python import pipeline_runtime_archive as archive

    lock = _live_owner_lock(tmp_path)
    polls = []

    def sleep(seconds):
        polls.append(seconds)
        if len(polls) == 4000:  # 400 s of 0.1 s polls: the owner finishes
            archive._remove_runtime_build_lock(str(lock), str(lock / "owner"))

    monkeypatch.setattr(archive.time, "sleep", sleep)
    archive._acquire_runtime_build_lock(str(lock))
    try:
        assert len(polls) == 4000 and set(polls) == {0.1}
        assert (lock / "owner").read_text(encoding="ascii").strip() == str(os.getpid())
    finally:
        archive._remove_runtime_build_lock(str(lock), str(lock / "owner"))


def test_runtime_build_lock_wait_for_a_live_owner_is_bounded(tmp_path: Path, monkeypatch):
    from pcc.frontends.python import pipeline_runtime_archive as archive

    lock = _live_owner_lock(tmp_path)
    polls = []
    monkeypatch.setattr(archive.time, "sleep", polls.append)
    with pytest.raises(archive.RuntimeArchiveError, match="timed out waiting for pcc runtime build lock"):
        archive._acquire_runtime_build_lock(str(lock))
    assert len(polls) * 0.1 == pytest.approx(30 * 60, abs=1)
    assert lock.is_dir()


def test_runtime_make_does_not_require_PATH_tools(tmp_path, monkeypatch, capfd):
    from pcc.frontends.python.pipeline_runtime_archive import run_runtime_make

    monkeypatch.setenv("PATH", "/nonexistent")
    calls = _install_noop_runner(monkeypatch, path="/nonexistent")
    run_runtime_make(
        str(tmp_path), [sys.executable, "-c", "pass"], verbose=False,
    )

    assert not (tmp_path / ".pcc-runtime-build.lock").exists()
    assert "command not found" not in capfd.readouterr().err
    assert calls == [[sys.executable, "-c", "pass"]]


def test_runtime_build_failure_is_reported_before_link(
    tmp_path: Path,
    monkeypatch,
    darwin_archive_policy,
):
    from pcc.frontends.python import pipeline

    runtime_root = tmp_path / "py_runtime"
    runtime_root.mkdir()
    (runtime_root / "Makefile").write_text("all:\n", encoding="utf-8")
    archive = runtime_root / "libpy_runtime_pcc_py.a"

    def fail_build(_make_cmd, *, verbose):
        raise subprocess.CalledProcessError(2, ["make", "libpy_runtime_pcc_py.a"])

    monkeypatch.setattr(pipeline, "_PY_RUNTIME_DIR", str(runtime_root))
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_ARCHIVE_PCC_PY", str(archive))
    _install_reference_make_fixture(monkeypatch, tmp_path, fail_build)

    with pytest.raises(pipeline.PyPipelineError, match="failed to build required"):
        pipeline._ensure_runtime(False)


def test_production_runtime_archive_environment_override_rejects_invalid_provenance(
    tmp_path: Path,
    monkeypatch,
    darwin_archive_policy,
):
    from pcc.frontends.python import pipeline

    archive = tmp_path / "libpy_runtime_pcc_py.a"
    archive.write_bytes(b"not a production archive")
    Path(str(archive) + ".provenance.json").write_text(
        '{"schema": "not-the-production-schema"}\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(archive))

    with pytest.raises(pipeline.PyPipelineError, match="invalid provenance"):
        pipeline._ensure_runtime(False)


@pytest.mark.parametrize("shortcut", ["fresh", "wheel"])
def test_invalid_production_runtime_shortcut_rebuilds_before_acceptance(
    tmp_path: Path,
    monkeypatch,
    shortcut: str,
    darwin_archive_policy,
):
    from pcc.frontends.python import pipeline

    runtime_root = tmp_path / "py_runtime"
    runtime_root.mkdir()
    makefile = runtime_root / "Makefile"
    makefile.write_text("all:\n", encoding="utf-8")
    archive = _write_valid_production_runtime_archive(runtime_root)
    manifest = Path(str(archive) + ".provenance.json")
    manifest.write_text('{"schema": "tampered"}\n', encoding="utf-8")
    Path(pipeline._runtime_archive_target_stamp(str(archive))).write_text(
        pipeline._runtime_archive_target_id() + "\n",
        encoding="utf-8",
    )
    if shortcut == "wheel":
        Path(str(archive) + ".wheel").write_text(
            "pcc.runtime-wheel-artifact.v1\n"
            + pipeline._runtime_archive_target_id()
            + "\nsha256:"
            + ("a" * 64)
            + "\n",
            encoding="utf-8",
        )
    old = 1_700_000_000
    current = old + 10
    os.utime(makefile, (old, old))
    os.utime(runtime_root / "py" / "member.py", (old, old))
    os.utime(archive, (current, current))

    make_calls: list[list[str]] = []

    def rebuild(make_cmd, *, verbose):
        make_calls.append(list(make_cmd))
        _write_valid_production_runtime_archive(runtime_root)

    monkeypatch.setenv("PCC_RUNTIME_CC", "pcc")
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_DIR", str(runtime_root))
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_ARCHIVE_PCC_PY", str(archive))
    monkeypatch.setattr(
        pipeline,
        "_runtime_archive_compiler_sources_newer_than",
        lambda *_args: False,
    )
    _install_reference_make_fixture(monkeypatch, tmp_path, rebuild)

    assert pipeline._ensure_runtime(False) == str(archive)
    assert len(make_calls) == 1
    assert pipeline._runtime_archive_stale(str(archive)) is False


def test_production_runtime_is_verified_after_make_before_acceptance(
    tmp_path: Path,
    monkeypatch,
    darwin_archive_policy,
):
    from pcc.frontends.python import pipeline

    runtime_root = tmp_path / "py_runtime"
    runtime_root.mkdir()
    (runtime_root / "Makefile").write_text("all:\n", encoding="utf-8")
    archive = runtime_root / "libpy_runtime_pcc_py.a"

    calls = []

    def build_invalid_archive(_make_cmd, *, verbose):
        calls.append(_make_cmd)
        archive.write_bytes(b"not a production archive")
        Path(str(archive) + ".provenance.json").write_text(
            '{"schema": "tampered"}\n',
            encoding="utf-8",
        )

    monkeypatch.setenv("PCC_RUNTIME_CC", "pcc")
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_DIR", str(runtime_root))
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_ARCHIVE_PCC_PY", str(archive))
    _install_reference_make_fixture(monkeypatch, tmp_path, build_invalid_archive)

    with pytest.raises(pipeline.PyPipelineError, match="invalid provenance"):
        pipeline._ensure_runtime(False)
    assert len(calls) == 1
    assert not Path(pipeline._runtime_archive_target_stamp(str(archive))).exists()


def test_invalid_production_runtime_without_makefile_fails_closed(
    tmp_path: Path,
    monkeypatch,
    darwin_archive_policy,
):
    from pcc.frontends.python import pipeline

    runtime_root = tmp_path / "py_runtime"
    runtime_root.mkdir()
    archive = runtime_root / "libpy_runtime_pcc_py.a"
    archive.write_bytes(b"not a production archive")
    Path(str(archive) + ".provenance.json").write_text(
        '{"schema": "tampered"}\n',
        encoding="utf-8",
    )
    Path(pipeline._runtime_archive_target_stamp(str(archive))).write_text(
        pipeline._runtime_archive_target_id() + "\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("PCC_RUNTIME_CC", "pcc")
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_DIR", str(runtime_root))
    monkeypatch.setattr(pipeline, "_PY_RUNTIME_ARCHIVE_PCC_PY", str(archive))

    def forbidden_make(*_args, **_kwargs):
        pytest.fail("a missing Makefile cannot invoke a builder")

    _install_reference_make_fixture(monkeypatch, tmp_path, forbidden_make)
    with pytest.raises(pipeline.PyPipelineError, match="invalid provenance") as error:
        pipeline._ensure_runtime(False)
    assert str(archive) in str(error.value)


@pytest.mark.usefixtures("host_compiler")
def test_auto_package_compile_propagates_explicit_runtime_archive(
    tmp_path: Path,
    monkeypatch,
):
    from pcc.frontends.python import pipeline

    package = tmp_path / "pkg"
    package.mkdir()
    (package / "__init__.py").write_text("", encoding="utf-8")
    (package / "lib.py").write_text("VALUE = 7\n", encoding="utf-8")
    entry = package / "__main__.py"
    entry.write_text("from .lib import VALUE\nprint(VALUE)\n", encoding="utf-8")
    archive = tmp_path / "isolated-runtime.a"
    archive.write_bytes(b"archive")
    captured = {}

    def fake_compile_python_multi(*args, **kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(pipeline, "_compile_python_multi_routed", fake_compile_python_multi)
    pipeline.compile_python(
        str(entry),
        str(tmp_path / "out"),
        ir_scaffold_mode="on",
        runtime_archive=str(archive),
    )

    assert captured["runtime_archive"] == str(archive)
