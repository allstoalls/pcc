from __future__ import annotations

import builtins
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType, SimpleNamespace

import pytest
from pcc.frontends.python.pipeline_targets import host_target_triple

from pcc.frontends.python import pipeline
from pcc.frontends.python.pipeline_runtime_archive import (
    target_id as pipeline_runtime_target_id,
)
from pcc.tools.ir_to_obj import emit_object
from pcc.tools.runtime_archive_provenance import (
    ProvenanceError,
    assemble_runtime_archive_manifest,
    capi_inventory_path_for_archive,
    manifest_path_for_archive,
    verify_runtime_archive_manifest,
    write_pcc_python_receipt,
)
import tests.runtime_build_cache as runtime_build_cache

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _without_library_objects(monkeypatch):
    """No wheel here compiles the standard library."""
    monkeypatch.setenv("PCC_BUILD_LIBRARY_OBJECTS", "0")


def built_snapshot(command: list[str]) -> Path:
    """The snapshot a cache build's command writes its archive into."""
    assert command[-2] == "--output"
    return Path(command[-1]).parent


def _write_valid_runtime_archive(
    runtime_root: Path,
    *,
    return_value: int = 1,
) -> Path:
    source = runtime_root / "py" / "cache_member.py"
    ir_path = runtime_root / "build_py" / "cache_member.ll"
    object_path = runtime_root / "build_py" / "cache_member.o"
    source.parent.mkdir(parents=True, exist_ok=True)
    object_path.parent.mkdir(parents=True, exist_ok=True)
    source.write_text(
        f"def cache_member() -> int:\n    return {return_value}\n",
        encoding="utf-8",
    )
    target_triple = host_target_triple()
    ir_text = (
        f'target triple = "{target_triple}"\n'
        "define i32 @cache_member() {\n"
        "entry:\n"
        f"  ret i32 {return_value}\n"
        "}\n"
    )
    ir_path.write_text(ir_text, encoding="utf-8")
    object_bytes = emit_object(ir_text)
    object_path.write_bytes(object_bytes)
    write_pcc_python_receipt(
        object_path=object_path,
        ir_path=ir_path,
        source_path=source,
        runtime_root=runtime_root,
        target_triple=target_triple,
    )
    archive = runtime_root / "libpy_runtime_pcc_py.a"
    result = subprocess.run(
        ["ar", "rc", str(archive), str(object_path)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    # The inventory format is canonical ASCII LF, not the host text format.
    capi_inventory_path_for_archive(archive).write_bytes(b"PyRuntime_CacheAnchor\n")
    assemble_runtime_archive_manifest(
        archive,
        [object_path],
        runtime_root=runtime_root,
    )
    return archive


def _configure_pcc_runtime_cache(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> tuple[Path, Path]:
    # Pin the supported mode so these tests reach cache/provenance validation.
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    # A job that selects a prebuilt runtime must not bypass the cache here.
    monkeypatch.delenv("PCC_THREADED_RUNTIME_ARCHIVE", raising=False)
    real_subprocess = runtime_build_cache.subprocess
    real_admission = runtime_build_cache.require_native_provisioning_allowed

    def admit_only_a_fake_build() -> None:
        if runtime_build_cache.subprocess is real_subprocess:
            real_admission()

    monkeypatch.setattr(runtime_build_cache, "require_native_provisioning_allowed", admit_only_a_fake_build)
    source_runtime = tmp_path / "source" / "pcc" / "runtime"
    source_runtime.mkdir(parents=True)
    (source_runtime / "Makefile").write_text("all:\n\t@true\n", encoding="utf-8")
    repo_root = tmp_path / "repo"
    pcc_bin = repo_root / ".venv" / "bin" / "pcc"
    pcc_bin.parent.mkdir(parents=True)
    pcc_bin.write_text("", encoding="utf-8")
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(runtime_build_cache, "_RUNTIME_DIR", source_runtime)
    monkeypatch.setattr(runtime_build_cache, "_REPO_ROOT", repo_root)
    monkeypatch.setattr(
        runtime_build_cache,
        "_pcc_runtime_source_key",
        lambda _pcc_bin, **_kwargs: "test-source-key",
    )
    key = runtime_build_cache._pcc_runtime_cache_key(
        pcc_bin, variant="pcc-py"
    )
    return (
        source_runtime,
        home
        / ".cache"
        / "pcc"
        / "test-artifacts"
        / "runtime-builds"
        / key,
    )


def _load_hatch_build(
    monkeypatch: pytest.MonkeyPatch,
    *,
    hook_path: Path | None = None,
) -> ModuleType:
    module_names = (
        "hatchling",
        "hatchling.builders",
        "hatchling.builders.hooks",
        "hatchling.builders.hooks.plugin",
        "hatchling.builders.hooks.plugin.interface",
    )
    modules = {name: ModuleType(name) for name in module_names}
    for name, module in modules.items():
        if name != module_names[-1]:
            module.__path__ = []

    class BuildHookInterface:
        pass

    modules[module_names[-1]].BuildHookInterface = BuildHookInterface
    for name, module in modules.items():
        monkeypatch.setitem(sys.modules, name, module)

    spec = importlib.util.spec_from_file_location(
        f"_test_hatch_build_{id(monkeypatch)}",
        hook_path or REPO / "hatch_build.py",
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("build_version", ["editable", "standard"])
def test_hatch_build_loads_in_tree_provenance_with_source_absent_from_sys_path(
    monkeypatch: pytest.MonkeyPatch,
    build_version: str,
) -> None:
    real_import = builtins.__import__
    imported_pcc_names: list[str] = []

    def import_without_pcc(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "pcc" or name.startswith("pcc."):
            imported_pcc_names.append(name)
            error = ModuleNotFoundError("No module named 'pcc'")
            error.name = "pcc"
            raise error
        return real_import(name, globals, locals, fromlist, level)

    source_root = REPO.resolve()
    isolated_sys_path = []
    for entry in sys.path:
        candidate = Path(entry or ".").resolve()
        if candidate == source_root:
            continue
        isolated_sys_path.append(entry)
    monkeypatch.setattr(sys, "path", isolated_sys_path)
    monkeypatch.setattr(builtins, "__import__", import_without_pcc)
    monkeypatch.setenv("PCC_BUILD_SKIP", "1")

    hatch_module = _load_hatch_build(monkeypatch)
    hook = _new_build_hook(hatch_module, REPO)
    hook.initialize(build_version, {})

    assert imported_pcc_names == []
    assert source_root not in {
        Path(entry or ".").resolve() for entry in sys.path
    }
    assert Path(hatch_module._provenance.__file__).resolve() == (
        REPO / "pcc" / "tools" / "runtime_archive_provenance.py"
    ).resolve()
    assert hatch_module.ProvenanceError.__name__ == "ProvenanceError"
    assert callable(hatch_module.capi_inventory_path_for_archive)
    assert callable(hatch_module.manifest_path_for_archive)
    assert callable(hatch_module.verify_runtime_archive_manifest)


def test_hatch_build_fails_closed_when_in_tree_provenance_verifier_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    isolated_hook = tmp_path / "source" / "hatch_build.py"
    isolated_hook.parent.mkdir(parents=True)
    shutil.copy2(REPO / "hatch_build.py", isolated_hook)

    with pytest.raises(
        RuntimeError,
        match="runtime archive provenance verifier is missing",
    ):
        _load_hatch_build(monkeypatch, hook_path=isolated_hook)


def test_hatch_verifies_archive_without_importing_an_installed_pcc(tmp_path, monkeypatch):
    runtime_root = tmp_path / "runtime"
    archive = _write_valid_runtime_archive(runtime_root)
    real_import = builtins.__import__

    def reject_public_pcc(name, globals=None, locals=None, fromlist=(), level=0):
        if name == "pcc" or name.startswith("pcc."):
            raise AssertionError("isolated hook imported public pcc: " + name)
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", reject_public_pcc)
    module = _load_hatch_build(monkeypatch)
    result = module.verify_runtime_archive_manifest(archive, runtime_root=runtime_root)
    assert result["member_count"] == 1
    reader_source = module._provenance.read_members.__globals__["__file__"]
    assert Path(reader_source).resolve() == (REPO / "pcc/backend/ar.py").resolve()
    digest_reader = module._provenance.read_member_digests.__globals__["__file__"]
    assert Path(digest_reader).resolve() == (REPO / "pcc/backend/ar.py").resolve()


def test_hatch_target_stamp_uses_owned_host_abi_without_cc(tmp_path, monkeypatch):
    module = _load_hatch_build(monkeypatch)
    hook = _new_build_hook(module, tmp_path)

    def unexpected_tool(*args, **kwargs):
        raise AssertionError("target identification must not invoke cc")

    monkeypatch.setattr(module.subprocess, "check_output", unexpected_tool)
    assert hook._archive_target_id() == pipeline._runtime_archive_target_id()


class _BuildApp:
    def __init__(self) -> None:
        self.info: list[str] = []
        self.warnings: list[str] = []

    def display_info(self, message: str) -> None:
        self.info.append(message)

    def display_warning(self, message: str) -> None:
        self.warnings.append(message)


def _new_build_hook(hatch_module: ModuleType, root: Path):
    hook = object.__new__(hatch_module.CustomBuildHook)
    hook.root = str(root)
    hook.app = _BuildApp()
    return hook


def test_pcc_runtime_cache_rebuilds_an_invalid_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, expected_runtime = _configure_pcc_runtime_cache(monkeypatch, tmp_path)
    builds: list[Path] = []

    def fake_build(command, **_kwargs):
        work_runtime = built_snapshot(command)
        builds.append(work_runtime)
        _write_valid_runtime_archive(
            work_runtime,
            return_value=len(builds),
        )
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        runtime_build_cache,
        "subprocess",
        SimpleNamespace(run=fake_build),
    )

    first = runtime_build_cache.cached_pcc_python_runtime()
    manifest_path = manifest_path_for_archive(first / "libpy_runtime_pcc_py.a")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["untrusted_build_path"] = str(tmp_path)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    second = runtime_build_cache.cached_pcc_python_runtime()

    assert first == second == expected_runtime
    assert len(builds) == 2
    verify_runtime_archive_manifest(
        second / "libpy_runtime_pcc_py.a",
        runtime_root=second,
    )


def test_pcc_runtime_cache_reuses_only_a_bound_verified_entry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_pcc_runtime_cache(monkeypatch, tmp_path)
    builds: list[Path] = []

    def fake_build(command, **_kwargs):
        work_runtime = built_snapshot(command)
        builds.append(work_runtime)
        _write_valid_runtime_archive(work_runtime)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    _install_fake_build(monkeypatch, fake_build)

    first = runtime_build_cache.cached_pcc_python_runtime()
    second = runtime_build_cache.cached_pcc_python_runtime()
    marker = json.loads((first / ".pcc-pcc-py-complete").read_text(encoding="utf-8"))

    assert first == second
    assert len(builds) == 1
    assert set(marker) == {
        "schema",
        "key",
        "archive_sha256",
        "manifest_sha256",
        "capi_inventory_sha256",
        "target_sha256",
    }
    assert marker["schema"] == "pcc.runtime-build-cache.v5"
    assert len(marker["archive_sha256"]) == 64
    assert len(marker["manifest_sha256"]) == 64
    assert len(marker["capi_inventory_sha256"]) == 64
    assert len(marker["target_sha256"]) == 64
    archive = first / "libpy_runtime_pcc_py.a"
    manifest = verify_runtime_archive_manifest(archive, runtime_root=first)
    target = Path(str(archive) + ".target")
    assert target.read_text(encoding="utf-8") == (
        pipeline_runtime_target_id(str(manifest["target_triple"])) + "\n"
    )


def _install_fake_build(monkeypatch, fake_build) -> None:
    real_admission = runtime_build_cache.require_native_provisioning_allowed
    monkeypatch.setattr(runtime_build_cache, "subprocess", SimpleNamespace(run=fake_build))

    def admit_only_installed_fake() -> None:
        if getattr(runtime_build_cache.subprocess, "run", None) is not fake_build:
            real_admission()

    # Only this already-installed fake is admitted; real provisioning retains
    # the original guard, including the host CI job's no-native reservation.
    monkeypatch.setattr(
        runtime_build_cache, "require_native_provisioning_allowed",
        admit_only_installed_fake,
    )


def test_pcc_runtime_cache_mock_admission_preserves_unmocked_provisioning_guard(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pcc.driver.native_provisioning import NativeProvisioningError

    _, expected_runtime = _configure_pcc_runtime_cache(monkeypatch, tmp_path)
    monkeypatch.setenv("PCC_TEST_NO_NATIVE_PROVISIONING", "1")
    calls = []

    def fake_build(*args, **kwargs):
        calls.append("fake")
        pytest.fail("the restored subprocess must not reach the old fake builder")

    _install_fake_build(monkeypatch, fake_build)
    monkeypatch.setattr(runtime_build_cache, "subprocess", subprocess)

    def unexpected_make(*args, **kwargs):
        calls.append("real")
        pytest.fail("unmocked provisioning reached the builder before admission")

    # Observe the real subprocess boundary without allowing a build
    # even if admission regresses. This is not the registered fake callable.
    monkeypatch.setattr(subprocess, "run", unexpected_make)
    with pytest.raises(NativeProvisioningError, match="automatic native test provisioning is disabled"):
        runtime_build_cache.cached_pcc_python_runtime()
    assert calls == []
    assert not expected_runtime.exists()


def test_pcc_runtime_cache_format_change_preserves_the_old_immutable_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, expected_runtime = _configure_pcc_runtime_cache(monkeypatch, tmp_path)
    pcc_bin = runtime_build_cache._REPO_ROOT / ".venv" / "bin" / "pcc"
    old_key = runtime_build_cache._pcc_runtime_source_key(pcc_bin) + "-pcc-py"
    old_runtime = expected_runtime.parent / old_key
    old_runtime.mkdir(parents=True)
    sentinel = old_runtime / "immutable-v2-sentinel"
    sentinel.write_text("old-cache\n", encoding="utf-8")
    builds: list[Path] = []

    def fake_build(command, **_kwargs):
        work_runtime = built_snapshot(command)
        builds.append(work_runtime)
        _write_valid_runtime_archive(work_runtime)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        runtime_build_cache,
        "subprocess",
        SimpleNamespace(run=fake_build),
    )

    runtime = runtime_build_cache.cached_pcc_python_runtime()

    assert runtime == expected_runtime
    assert runtime != old_runtime
    assert builds
    assert sentinel.read_text(encoding="utf-8") == "old-cache\n"


@pytest.mark.parametrize("replacement", [None, "wrong-target\n"])
def test_pcc_runtime_cache_rebuilds_a_missing_or_replaced_target_stamp(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    replacement: str | None,
) -> None:
    _configure_pcc_runtime_cache(monkeypatch, tmp_path)
    builds: list[Path] = []

    def fake_build(command, **_kwargs):
        work_runtime = built_snapshot(command)
        builds.append(work_runtime)
        _write_valid_runtime_archive(work_runtime, return_value=len(builds))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        runtime_build_cache,
        "subprocess",
        SimpleNamespace(run=fake_build),
    )

    runtime = runtime_build_cache.cached_pcc_python_runtime()
    target = Path(str(runtime / "libpy_runtime_pcc_py.a") + ".target")
    if replacement is None:
        target.unlink()
    else:
        target.write_text(replacement, encoding="utf-8")

    rebuilt = runtime_build_cache.cached_pcc_python_runtime()

    assert rebuilt == runtime
    assert len(builds) == 2
    manifest = verify_runtime_archive_manifest(
        rebuilt / "libpy_runtime_pcc_py.a", runtime_root=rebuilt
    )
    assert target.read_text(encoding="utf-8") == (
        pipeline_runtime_target_id(str(manifest["target_triple"])) + "\n"
    )


def test_pcc_runtime_cache_marker_binds_manifest_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_pcc_runtime_cache(monkeypatch, tmp_path)
    builds: list[Path] = []

    def fake_build(command, **_kwargs):
        work_runtime = built_snapshot(command)
        builds.append(work_runtime)
        _write_valid_runtime_archive(work_runtime, return_value=len(builds))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        runtime_build_cache,
        "subprocess",
        SimpleNamespace(run=fake_build),
    )

    runtime = runtime_build_cache.cached_pcc_python_runtime()
    manifest_path = manifest_path_for_archive(runtime / "libpy_runtime_pcc_py.a")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_path.write_text(
        json.dumps(manifest, separators=(",", ":")), encoding="utf-8"
    )
    verify_runtime_archive_manifest(
        runtime / "libpy_runtime_pcc_py.a",
        runtime_root=runtime,
    )

    runtime_build_cache.cached_pcc_python_runtime()

    assert len(builds) == 2


def test_pcc_runtime_cache_marker_binds_archive_bytes(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _configure_pcc_runtime_cache(monkeypatch, tmp_path)
    builds: list[Path] = []

    def fake_build(command, **_kwargs):
        work_runtime = built_snapshot(command)
        builds.append(work_runtime)
        _write_valid_runtime_archive(work_runtime, return_value=len(builds))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        runtime_build_cache,
        "subprocess",
        SimpleNamespace(run=fake_build),
    )

    runtime = runtime_build_cache.cached_pcc_python_runtime()
    archive = _write_valid_runtime_archive(runtime, return_value=99)
    verify_runtime_archive_manifest(archive, runtime_root=runtime)

    runtime_build_cache.cached_pcc_python_runtime()

    assert len(builds) == 2


def test_pcc_runtime_cache_does_not_publish_before_manifest_verification(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, expected_runtime = _configure_pcc_runtime_cache(monkeypatch, tmp_path)

    def fake_build(command, **_kwargs):
        work_runtime = built_snapshot(command)
        archive = _write_valid_runtime_archive(work_runtime)
        manifest_path_for_archive(archive).unlink()
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        runtime_build_cache,
        "subprocess",
        SimpleNamespace(run=fake_build),
    )

    with pytest.raises(ProvenanceError, match="cannot read provenance JSON"):
        runtime_build_cache.cached_pcc_python_runtime()

    assert not expected_runtime.exists()
    marker_name = ".pcc-pcc-py-complete"
    cache_root = expected_runtime.parent
    assert not list(cache_root.rglob(marker_name))
    # The directory the next build starts from keeps no rejected output.
    directories = [path for path in cache_root.iterdir() if path.is_dir()]
    assert [path.name.partition("-")[0] for path in directories] == ["work"]
    assert sorted(path.name for path in directories[0].iterdir()) == ["lock", "py_runtime"]


def test_pcc_runtime_cache_rebuilds_a_replaced_capi_inventory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _, expected_runtime = _configure_pcc_runtime_cache(monkeypatch, tmp_path)
    builds: list[Path] = []

    def fake_build(command, **_kwargs):
        work_runtime = built_snapshot(command)
        builds.append(work_runtime)
        _write_valid_runtime_archive(work_runtime, return_value=len(builds))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        runtime_build_cache,
        "subprocess",
        SimpleNamespace(run=fake_build),
    )

    first = runtime_build_cache.cached_pcc_python_runtime()
    archive = first / "libpy_runtime_pcc_py.a"
    capi_inventory_path_for_archive(archive).write_text(
        "PyRuntime_ReplacedCacheAnchor\n",
        encoding="ascii", newline="\n",
    )

    second = runtime_build_cache.cached_pcc_python_runtime()

    assert first == second == expected_runtime
    assert len(builds) == 2
    verify_runtime_archive_manifest(
        second / "libpy_runtime_pcc_py.a",
        runtime_root=second,
    )


def test_compiler_anchor_consumer_requires_the_verified_inventory_bundle(
    tmp_path: Path,
) -> None:
    archive = _write_valid_runtime_archive(tmp_path / "pcc" / "runtime")

    assert pipeline._capi_export_anchor_symbols(str(archive)) == [
        "PyRuntime_CacheAnchor"
    ]

    capi_inventory_path_for_archive(archive).write_text(
        "PyRuntime_Truncated\n",
        encoding="ascii", newline="\n",
    )
    with pytest.raises(pipeline.PyPipelineError, match="C-API inventory bundle"):
        pipeline._capi_export_anchor_symbols(str(archive))


def test_pcc_runtime_cache_does_not_copy_an_old_archive_sidecar(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source_runtime, _ = _configure_pcc_runtime_cache(monkeypatch, tmp_path)
    stale_sidecar = source_runtime / "libpy_runtime_pcc_py.a.provenance.json"
    stale_sidecar.write_text('{"stale": true}\n', encoding="utf-8")
    stale_capi_inventory = (
        source_runtime / "libpy_runtime_pcc_py.a.capi_syms"
    )
    stale_capi_inventory.write_text(
        "PyRuntime_StaleCacheAnchor\n",
        encoding="ascii",
    )
    stale_target = source_runtime / "libpy_runtime_pcc_py.a.target"
    stale_target.write_text("stale-target\n", encoding="utf-8")

    def fake_build(command, **_kwargs):
        work_runtime = built_snapshot(command)
        assert not (work_runtime / stale_sidecar.name).exists()
        assert not (work_runtime / stale_capi_inventory.name).exists()
        assert not (work_runtime / stale_target.name).exists()
        _write_valid_runtime_archive(work_runtime)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(
        runtime_build_cache,
        "subprocess",
        SimpleNamespace(run=fake_build),
    )

    runtime_build_cache.cached_pcc_python_runtime()


@pytest.mark.parametrize("target", ("libpy_runtime_pcc_py.a", "custom-runtime.a"))
@pytest.mark.parametrize("explicit", (False, True))
def test_hatch_owned_runtime_selection_passes_only_dedicated_override(
    tmp_path, monkeypatch, explicit, target,
):
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime = root / "pcc" / "runtime"
    runtime.mkdir(parents=True)
    archive = runtime / target
    admitted = tmp_path / "admitted" / archive.name
    admitted.parent.mkdir()
    for suffix in ("", ".provenance.json", ".capi_syms"):
        Path(str(admitted) + suffix).write_text("admitted" + suffix)
        Path(str(archive) + suffix).write_text("source" + suffix)
    hook = _new_build_hook(hatch_module, root)
    monkeypatch.setenv("PCC_RUNTIME_BUILD", "owned")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(tmp_path / "unrelated"))
    monkeypatch.delenv("PCC_BUILD_RUNTIME_ARCHIVE", raising=False)
    if explicit:
        monkeypatch.setenv("PCC_BUILD_RUNTIME_ARCHIVE", str(admitted))
    calls = []

    def run(command, **kwargs):
        # Exercise the actual child selector/copy script with an observed
        # selector boundary, leaving canonical admission correctness to its
        # existing tests.
        assert "PCC_RUNTIME_ARCHIVE" not in kwargs["env"]
        assert kwargs["timeout"] == 2400
        assert kwargs["check"] is True
        from pcc.frontends.python import owned_runtime_build
        def select(runtime_dir, target, **selector_kwargs):
            calls.append((runtime_dir, target, selector_kwargs))
            return str(admitted) if explicit else str(archive)
        monkeypatch.setattr(owned_runtime_build, "ensure_target_runtime", select)
        monkeypatch.setattr(sys, "argv", ["-c", *command[3:]])
        exec(command[2], {})
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(hatch_module.subprocess, "run", run)

    staged = hook._run_make(runtime, archive.name, "self")
    assert staged is not None and staged.parent != runtime
    if target == "libpy_runtime_pcc_py.a":
        assert staged.parent.parent == root / "build" / "pcc-runtime-wheel-stage"
    else:
        assert not staged.is_relative_to(root)
    assert len(calls) == 1
    assert calls[0][0] == str(runtime.resolve())
    assert calls[0][2] == {
        "packaged_archive": str(archive.resolve()),
        "explicit_archive": str(admitted.resolve()) if explicit else None,
    }
    selected = admitted if explicit else archive
    for suffix in ("", ".provenance.json", ".capi_syms"):
        assert Path(str(staged) + suffix).read_bytes() == Path(str(selected) + suffix).read_bytes()
        assert Path(str(archive) + suffix).read_text() == "source" + suffix
    hook.finalize("standard", {}, "test.whl")
    assert not staged.parent.exists()


def test_hatch_explicit_runtime_never_retries_after_selector_failure(
    tmp_path, monkeypatch,
):
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime = root / "pcc" / "runtime"
    runtime.mkdir(parents=True)
    hook = _new_build_hook(hatch_module, root)
    monkeypatch.setenv("PCC_RUNTIME_BUILD", "owned")
    monkeypatch.setenv("PCC_BUILD_RUNTIME_ARCHIVE", str(tmp_path / "missing.a"))
    calls = []
    def reject(command, **kwargs):
        calls.append(command)
        raise subprocess.CalledProcessError(1, command, stderr="explicit runtime archive is missing")
    monkeypatch.setattr(hatch_module.subprocess, "run", reject)

    assert not hook._run_make(runtime, "libpy_runtime_pcc_py.a", "self")
    assert len(calls) == 1
    assert calls[0][-1] == str((tmp_path / "missing.a").resolve())
    assert not (runtime / "libpy_runtime_pcc_py.a").exists()
    monkeypatch.setenv("PCC_RUNTIME_BUILD", "make")
    with pytest.raises(RuntimeError, match="PCC_BUILD_RUNTIME_ARCHIVE"):
        hook._run_make(runtime, "libpy_runtime_pcc_py.a", "self")
    monkeypatch.setenv("PCC_RUNTIME_BUILD", "owned")
    for invalid in ("relative.a", "", "   "):
        monkeypatch.setenv("PCC_BUILD_RUNTIME_ARCHIVE", invalid)
        with pytest.raises(RuntimeError, match="absolute path"):
            hook._run_make(runtime, "libpy_runtime_pcc_py.a", "self")
    assert len(calls) == 1


def test_hatch_explicit_runtime_copy_keeps_verified_wheel_stamps(
    tmp_path, monkeypatch,
):
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime = root / "pcc" / "runtime"
    archive = _write_valid_runtime_archive(runtime)
    admitted = tmp_path / "admitted" / archive.name
    admitted.parent.mkdir()
    for suffix in ("", ".provenance.json", ".capi_syms"):
        Path(str(archive) + suffix).rename(Path(str(admitted) + suffix))
    tracked_inventory = capi_inventory_path_for_archive(archive)
    tracked_inventory.write_bytes(b"source-only stale inventory\n")
    archive.write_bytes(b"source-only wrong-target archive")
    source_stamp = Path(str(archive) + ".target")
    source_stamp.write_text("wrong-target\n")
    prebuilt = tmp_path / "pcc1"
    prebuilt.write_bytes(b"host-only test fixture")
    hook = _new_build_hook(hatch_module, root)
    monkeypatch.setenv("PCC_RUNTIME_BUILD", "owned")
    monkeypatch.setenv("PCC_BUILD_RUNTIME_ARCHIVE", str(admitted))
    monkeypatch.setenv("PCC_BUILD_PCC1", str(prebuilt))
    monkeypatch.delenv("PCC_BUILD_SKIP", raising=False)
    monkeypatch.delenv("PCC_BUILD_TARGET", raising=False)
    monkeypatch.setattr(hook, "_validate_prebuilt_pcc1", lambda _path: True)

    def run(command, **kwargs):
        from pcc.frontends.python import owned_runtime_build
        def select(runtime_dir, target, *, packaged_archive, explicit_archive):
            assert explicit_archive == str(admitted.resolve())
            # The fixture has one member rather than the full production
            # inventory. Preserve real archive/source integrity verification.
            verify_runtime_archive_manifest(admitted, runtime_root=runtime)
            return explicit_archive
        monkeypatch.setattr(owned_runtime_build, "ensure_target_runtime", select)
        monkeypatch.setattr(sys, "argv", ["-c", *command[3:]])
        exec(command[2], {})
        return SimpleNamespace(returncode=0, stdout="", stderr="")
    monkeypatch.setattr(hatch_module.subprocess, "run", run)
    # Keep two builds live at once: same source and admitted archive, different
    # packaging lifetimes. One stage's validation and finalization cannot alter
    # the other or the (potentially tracked) source inventory.
    second = _new_build_hook(hatch_module, root)
    monkeypatch.setattr(second, "_validate_prebuilt_pcc1", lambda _path: True)
    staged_archives = []
    from pcc.frontends.python.pipeline_runtime_archive import wheel_stamp_matches
    for owner in (hook, second):
        build_data = {}
        owner.initialize("standard", build_data)
        members = {name: Path(path) for path, name in build_data["force_include"].items()}
        assert set(members) == {
            "pcc/runtime/" + archive.name + suffix
            for suffix in ("", ".provenance.json", ".capi_syms", ".target", ".wheel")
        }
        staged = members["pcc/runtime/" + archive.name]
        assert staged.parent.parent == root / "build" / "pcc-runtime-wheel-stage"
        for suffix in ("", ".provenance.json", ".capi_syms"):
            copied = members["pcc/runtime/" + archive.name + suffix]
            assert copied == Path(str(staged) + suffix)
            assert copied.read_bytes() == Path(str(admitted) + suffix).read_bytes()
        assert members["pcc/runtime/" + archive.name + ".wheel"] == Path(str(staged) + ".wheel")
        verify_runtime_archive_manifest(staged, runtime_root=runtime)
        assert wheel_stamp_matches(str(staged), owner._archive_target_id())
        assert build_data["shared_scripts"] == {str(prebuilt): "pcc1.exe" if sys.platform == "win32" else "pcc1"}
        staged_archives.append(staged)
    first, other = staged_archives
    assert first.parent != other.parent
    capi_inventory_path_for_archive(first).write_bytes(b"damaged staged inventory\n")
    assert not wheel_stamp_matches(str(first), hook._archive_target_id())
    with pytest.raises(RuntimeError, match="C-API anchor inventory"):
        hook._require_runtime_archive_manifest(first)
    assert wheel_stamp_matches(str(other), second._archive_target_id())
    hook.finalize("standard", {}, "first.whl")
    assert not first.parent.exists() and other.is_file()
    assert tracked_inventory.read_bytes() == b"source-only stale inventory\n"
    assert archive.read_bytes() == b"source-only wrong-target archive"
    assert source_stamp.read_text() == "wrong-target\n"
    second.finalize("standard", {}, "second.whl")
    assert not other.parent.exists()


def test_hatch_self_compile_uses_its_staged_runtime(tmp_path, monkeypatch):
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime = root / "pcc" / "runtime"
    runtime.mkdir(parents=True)
    (root / "pcc" / "__main__.py").write_text("pass\n")
    hook = _new_build_hook(hatch_module, root)
    stage = hook._new_wheel_stage()
    archive = stage / "libpy_runtime_pcc_py.a"
    archive.write_bytes(b"staged archive fixture")
    output = stage / ("pcc1.exe" if sys.platform == "win32" else "pcc1")
    monkeypatch.setenv("PCC_RUNTIME_DIR", str(tmp_path / "unrelated-source"))
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(tmp_path / "unrelated.a"))

    def run(command, **kwargs):
        assert kwargs["env"]["PCC_RUNTIME_ARCHIVE"] == str(archive)
        assert kwargs["env"]["PCC_RUNTIME_DIR"] == str(runtime)
        assert Path(command[-1]) == output
        output.write_bytes(b"compiler subprocess fixture")
        output.chmod(0o755)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(hatch_module.subprocess, "run", run)
    assert hook._run_pcc_self_compile(root, output, "self", runtime_archive=archive)
    assert output.is_file()
    hook.finalize("standard", {}, "test.whl")
    assert not stage.exists()


def test_hatch_freshness_requires_an_adjacent_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime_root = root / "pcc" / "runtime"
    archive = _write_valid_runtime_archive(runtime_root)
    manifest_path_for_archive(archive).unlink()
    hook = _new_build_hook(hatch_module, root)

    assert hook._runtime_archive_inputs_newer(root, archive)


@pytest.mark.parametrize("failed_phase", ["runtime", "compiler"])
def test_hatch_self_build_failure_never_retries_an_external_backend(
    tmp_path, monkeypatch, failed_phase,
):
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    archive = _write_valid_runtime_archive(root / "pcc" / "runtime")
    hook = _new_build_hook(hatch_module, root)
    attempts = []

    def build_runtime(_runtime, _target, backend, **kwargs):
        attempts.append(("runtime", backend))
        return archive if failed_phase != "runtime" else None

    def build_compiler(_root, _output, backend, *, runtime_archive):
        assert runtime_archive == archive
        attempts.append(("compiler", backend))
        return False

    monkeypatch.setattr(hook, "_discard_wrong_target_archives", lambda _root: None)
    monkeypatch.setattr(hook, "_archive_target_id", lambda: "test-target")
    monkeypatch.setattr(hook, "_run_make", build_runtime)
    monkeypatch.setattr(hook, "_run_pcc_self_compile", build_compiler)
    monkeypatch.setenv("PCC_BUILD_BACKEND", "self")
    for name in ("PCC_BUILD_SKIP", "PCC_BUILD_PCC1", "PCC_BUILD_TARGET"):
        monkeypatch.delenv(name, raising=False)
    build_data = {}
    with pytest.raises(RuntimeError):
        hook.initialize("standard", build_data)
    expected = [("runtime", "self")]
    if failed_phase == "compiler":
        expected.append(("compiler", "self"))
    assert attempts == expected
    assert "shared_scripts" not in build_data
    assert archive.is_file()


def test_hatch_freshness_rejects_invalid_but_accepts_valid_provenance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime_root = root / "pcc" / "runtime"
    archive = _write_valid_runtime_archive(runtime_root)
    hook = _new_build_hook(hatch_module, root)

    assert not hook._runtime_archive_inputs_newer(root, archive)

    manifest_path = manifest_path_for_archive(archive)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["unexpected"] = "field"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    assert hook._runtime_archive_inputs_newer(root, archive)


def test_hatch_refuses_to_publish_after_make_without_valid_provenance(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime_root = root / "pcc" / "runtime"
    archive = _write_valid_runtime_archive(runtime_root)
    manifest_path_for_archive(archive).unlink()
    prebuilt = tmp_path / "pcc1"
    prebuilt.write_text("native", encoding="utf-8")
    prebuilt.chmod(0o755)
    hook = _new_build_hook(hatch_module, root)
    monkeypatch.setattr(hook, "_discard_wrong_target_archives", lambda _root: None)
    monkeypatch.setattr(hook, "_run_make", lambda *_args, **_kwargs: archive)
    monkeypatch.setattr(hook, "_archive_target_id", lambda: "test-target")
    monkeypatch.setattr(hook, "_validate_prebuilt_pcc1", lambda _path: True)
    monkeypatch.setenv("PCC_BUILD_PCC1", str(prebuilt))
    monkeypatch.delenv("PCC_BUILD_SKIP", raising=False)
    monkeypatch.delenv("PCC_BUILD_TARGET", raising=False)
    build_data: dict[str, object] = {}

    with pytest.raises(RuntimeError, match="provenance"):
        hook.initialize("standard", build_data)

    assert "force_include" not in build_data
    assert not Path(str(archive) + ".target").exists()


def test_hatch_refuses_to_publish_after_make_without_capi_inventory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime_root = root / "pcc" / "runtime"
    archive = _write_valid_runtime_archive(runtime_root)
    capi_inventory_path_for_archive(archive).unlink()
    prebuilt = tmp_path / "pcc1"
    prebuilt.write_text("native", encoding="utf-8")
    prebuilt.chmod(0o755)
    hook = _new_build_hook(hatch_module, root)
    monkeypatch.setattr(hook, "_discard_wrong_target_archives", lambda _root: None)
    monkeypatch.setattr(hook, "_run_make", lambda *_args, **_kwargs: archive)
    monkeypatch.setattr(hook, "_archive_target_id", lambda: "test-target")
    monkeypatch.setattr(hook, "_validate_prebuilt_pcc1", lambda _path: True)
    monkeypatch.setenv("PCC_BUILD_PCC1", str(prebuilt))
    monkeypatch.delenv("PCC_BUILD_SKIP", raising=False)
    monkeypatch.delenv("PCC_BUILD_TARGET", raising=False)
    build_data: dict[str, object] = {}

    with pytest.raises(RuntimeError, match="C-API anchor inventory"):
        hook.initialize("standard", build_data)

    assert "force_include" not in build_data
    assert not Path(str(archive) + ".target").exists()


def _hook_with_prebuilt_parts(tmp_path, monkeypatch):
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    archive = _write_valid_runtime_archive(root / "pcc" / "runtime")
    prebuilt = tmp_path / "pcc1"
    prebuilt.write_text("native", encoding="utf-8")
    prebuilt.chmod(0o755)
    hook = _new_build_hook(hatch_module, root)
    monkeypatch.setattr(hook, "_discard_wrong_target_archives", lambda _root: None)
    monkeypatch.setattr(hook, "_run_make", lambda *_args, **_kwargs: archive)
    monkeypatch.setattr(hook, "_archive_target_id", lambda: "test-target")
    monkeypatch.setattr(hook, "_validate_prebuilt_pcc1", lambda _path: True)
    monkeypatch.setenv("PCC_BUILD_PCC1", str(prebuilt))
    monkeypatch.delenv("PCC_BUILD_SKIP", raising=False)
    monkeypatch.delenv("PCC_BUILD_TARGET", raising=False)
    return hatch_module, hook, prebuilt


def test_hatch_bundles_the_compiled_library_modules(tmp_path, monkeypatch) -> None:
    hatch_module, hook, _prebuilt = _hook_with_prebuilt_parts(tmp_path, monkeypatch)
    name = hatch_module._build_targets.host_target_triple() + ".pcl"
    library = tmp_path / name
    library.write_bytes(b"objects")
    monkeypatch.setenv("PCC_BUILD_LIBRARY_OBJECTS", str(library))
    build_data: dict[str, object] = {}

    hook.initialize("standard", build_data)

    assert build_data["force_include"][str(library.resolve())] == "pcc/runtime/library/" + name
    monkeypatch.setenv("PCC_BUILD_LIBRARY_OBJECTS", str(tmp_path / "other-target.pcl"))
    with pytest.raises(RuntimeError, match="is not a file named"):
        hook.initialize("standard", {})


def test_hatch_compiles_the_library_with_the_wheels_compiler(tmp_path, monkeypatch) -> None:
    hatch_module, hook, prebuilt = _hook_with_prebuilt_parts(tmp_path, monkeypatch)
    monkeypatch.delenv("PCC_BUILD_LIBRARY_OBJECTS")
    commands = []
    returncode = 0

    def run(command, **_options):
        commands.append([str(part) for part in command])
        if returncode == 0:
            Path(command[command.index("--out") + 1]).write_bytes(b"objects")
        return SimpleNamespace(returncode=returncode)

    monkeypatch.setattr(hatch_module.subprocess, "run", run)
    build_data: dict[str, object] = {}
    hook.initialize("standard", build_data)

    (command,) = [row for row in commands if row[1].endswith("build_library_objects.py")]
    assert command[command.index("--native") + 1] == str(prebuilt)
    assert command[command.index("--out") + 1] in build_data["force_include"]
    returncode = 1
    with pytest.raises(RuntimeError, match="library modules could not be compiled"):
        hook.initialize("standard", {})


def test_hatch_force_includes_the_verified_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime_root = root / "pcc" / "runtime"
    archive = _write_valid_runtime_archive(runtime_root)
    manifest = manifest_path_for_archive(archive)
    prebuilt = tmp_path / "pcc1"
    prebuilt.write_text("native", encoding="utf-8")
    prebuilt.chmod(0o755)
    hook = _new_build_hook(hatch_module, root)
    monkeypatch.setattr(hook, "_discard_wrong_target_archives", lambda _root: None)
    monkeypatch.setattr(hook, "_run_make", lambda *_args, **_kwargs: archive)
    monkeypatch.setattr(hook, "_archive_target_id", lambda: "test-target")
    monkeypatch.setattr(hook, "_validate_prebuilt_pcc1", lambda _path: True)
    monkeypatch.setenv("PCC_BUILD_PCC1", str(prebuilt))
    monkeypatch.delenv("PCC_BUILD_SKIP", raising=False)
    monkeypatch.delenv("PCC_BUILD_TARGET", raising=False)
    build_data: dict[str, object] = {}

    hook.initialize("standard", build_data)

    assert build_data["force_include"][str(manifest)] == (
        "pcc/runtime/libpy_runtime_pcc_py.a.provenance.json"
    )
    capi_inventory = capi_inventory_path_for_archive(archive)
    assert build_data["force_include"][str(capi_inventory)] == (
        "pcc/runtime/libpy_runtime_pcc_py.a.capi_syms"
    )
    wheel_markers = [
        Path(source)
        for source, destination in build_data["force_include"].items()
        if destination == "pcc/runtime/libpy_runtime_pcc_py.a.wheel"
    ]
    assert len(wheel_markers) == 1
    marker_lines = wheel_markers[0].read_text(encoding="utf-8").splitlines()
    assert marker_lines[0] == "pcc.runtime-wheel-artifact.v2"
    assert marker_lines[1] == "target=test-target"
    from pcc.frontends.python.pipeline_runtime_archive import wheel_stamp_matches

    installed_marker = Path(str(archive) + ".wheel")
    installed_marker.write_bytes(wheel_markers[0].read_bytes())
    assert wheel_stamp_matches(str(archive), "test-target")


def test_hatch_wrong_target_cleanup_removes_the_manifest_sidecar(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime_root = root / "pcc" / "runtime"
    archive = _write_valid_runtime_archive(runtime_root)
    manifest = manifest_path_for_archive(archive)
    capi_inventory = capi_inventory_path_for_archive(archive)
    target_stamp = Path(str(archive) + ".target")
    target_stamp.write_text("wrong-target\n", encoding="utf-8")
    hook = _new_build_hook(hatch_module, root)
    monkeypatch.setattr(hook, "_archive_target_id", lambda: "wanted-target")

    hook._discard_wrong_target_archives(runtime_root)

    assert not archive.exists()
    assert not target_stamp.exists()
    assert not manifest.exists()
    assert not capi_inventory.exists()


@pytest.mark.parametrize(
    "damage",
    ["missing", "invalid", "capi-missing", "capi-replaced"],
)
def test_hatch_forces_rebuild_for_untrusted_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    damage: str,
) -> None:
    hatch_module = _load_hatch_build(monkeypatch)
    root = tmp_path / "source"
    runtime_root = root / "pcc" / "runtime"
    archive = _write_valid_runtime_archive(runtime_root)
    manifest = manifest_path_for_archive(archive)
    if damage == "missing":
        manifest.unlink()
    elif damage == "invalid":
        manifest.write_text('{"invalid": true}\n', encoding="utf-8")
    elif damage == "capi-missing":
        capi_inventory_path_for_archive(archive).unlink()
    else:
        capi_inventory_path_for_archive(archive).write_text(
            "PyRuntime_ReplacedWheelAnchor\n",
            encoding="ascii", newline="\n",
        )
    prebuilt = tmp_path / "pcc1"
    prebuilt.write_text("native", encoding="utf-8")
    prebuilt.chmod(0o755)
    hook = _new_build_hook(hatch_module, root)
    forces: list[bool] = []

    def fake_make(_runtime_dir, _target, _backend, *, force=False):
        forces.append(force)
        return _write_valid_runtime_archive(runtime_root, return_value=2)

    monkeypatch.setattr(hook, "_discard_wrong_target_archives", lambda _root: None)
    monkeypatch.setattr(hook, "_run_make", fake_make)
    monkeypatch.setattr(hook, "_archive_target_id", lambda: "test-target")
    monkeypatch.setattr(hook, "_validate_prebuilt_pcc1", lambda _path: True)
    monkeypatch.setenv("PCC_BUILD_PCC1", str(prebuilt))
    monkeypatch.delenv("PCC_BUILD_SKIP", raising=False)
    monkeypatch.delenv("PCC_BUILD_TARGET", raising=False)
    build_data: dict[str, object] = {}

    hook.initialize("standard", build_data)

    assert forces == [True]
    verify_runtime_archive_manifest(archive, runtime_root=runtime_root)
    assert str(manifest) in build_data["force_include"]


def _packaged_wheel(root, *, version="1.0", content=b"number = 42\n", valid=True):
    """Small PEP 427 archive for exercising the wheel hook and both installers."""
    import base64
    import hashlib
    import zipfile
    from pcc.package.metadata import pcc_native_wheel_tag

    stem = "site_demo-" + version
    tag = pcc_native_wheel_tag()
    wheel = root / f"{stem}-{tag}.whl"
    metadata = f"Metadata-Version: 2.2\nName: site-demo\nVersion: {version}\n"
    header = f"Wheel-Version: 1.0\nRoot-Is-Purelib: false\nTag: {tag}\n"
    rows = []
    with zipfile.ZipFile(wheel, "x") as archive:
        for path, data in (
            ("site_demo/__init__.py", content),
            (stem + ".dist-info/METADATA", metadata.encode()),
            (stem + ".dist-info/WHEEL", header.encode()),
        ):
            archive.writestr(path, data)
            digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("=")
            rows.append(f"{path},sha256={digest},{len(data)}\n")
        record = stem + ".dist-info/RECORD"
        rows.append(record + ",,\n")
        archive.writestr(record, "".join(rows if valid else rows[1:]))
    return wheel


def test_library_build_uses_only_the_frozen_wheel_and_its_portable_members(tmp_path, monkeypatch, capsys):
    import hashlib
    import zlib
    from scripts import build_library_objects as builder

    module = _load_hatch_build(monkeypatch)
    hook = _new_build_hook(module, tmp_path)
    original = tmp_path / "inputs"
    original.mkdir()
    example = b"Example\n>>> show('/home/example/site-packages/module')\n"
    wheel = _packaged_wheel(original, content=b'"""' + example + b'"""\nnumber = 42\n')
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    monkeypatch.setenv("PCC_BUILD_WHEELHOUSE", str(original))
    monkeypatch.delenv("PCC_BUILD_LIBRARY_OBJECTS")
    search = list(sys.path)
    folder = hook._package_wheels(tmp_path, {"tag": module._native_wheel_tag()})
    assert folder == tmp_path / "wheels" and sys.path == search
    wheel.write_bytes(b"the original directory has changed")

    class BeforeCompile(Exception):
        pass

    def observe(command, **options):
        assert command[command.index("--wheelhouse") + 1] == str(folder)
        raise BeforeCompile

    with monkeypatch.context() as patch:
        patch.setattr(module.subprocess, "run", observe)
        with pytest.raises(BeforeCompile):
            hook._library_objects(tmp_path, tmp_path / "pcc1", tmp_path, folder)

    work = tmp_path / "build"
    work.mkdir()
    environment = {"VIRTUAL_ENV": "outer", "HOME": "outer", "PCC_PACKAGE_SITE": "outer"}
    programs, places = builder.prepare_wheelhouse(folder, work, environment)
    place = f"<wheel>/{digest}/site_demo/__init__.py"
    assert programs == ["site_demo"] and set(places) == {place}
    assert "VIRTUAL_ENV" not in environment and environment["HOME"] == str(work / "home")
    site = Path(environment["PCC_PACKAGE_SITE"])
    assert site.parent == work
    receipt = json.loads((site / "site_demo/pcc-package.json").read_text())
    assert receipt["artifact_sha256"] == digest and receipt["install_success"]
    assert receipt["cache_record"] is None and receipt["wheel_layout"] == "site"
    assert str(site / "site_demo/__init__.py") in receipt["wheel_files"]

    cache = tmp_path / "objects"
    key = cache / "ab" / "abc"
    key.mkdir(parents=True)
    (key / "module.pcm").write_bytes(b"object\t" + place.encode() + b"\n\n" + example)
    (key / "exports.pcx").write_text(json.dumps(["exports", place]) + "\n" + json.dumps(example.decode()))
    (key / "other.pcm").write_text("object\t" + place.replace(digest, "a" * 64) + "\n")
    (key / "absent.pcx").write_text(json.dumps(["exports", place.replace("__init__", "other")]))
    assert not builder.kept_library_files(cache)
    kept = builder.kept_library_files(cache, places)
    assert [row[1] for row in kept] == ["exports.pcx", "module.pcm"]
    for _, name, packed in kept:
        assert zlib.decompress(packed) == (key / name).read_bytes()
    for name, leak in (("module.pcm", b"/old/site-packages/site_demo/"), ("exports.pcx", b"/home/old/")):
        path = key / name
        clean = path.read_bytes()
        path.write_bytes(clean + leak)
        remaining = builder.kept_library_files(cache, places)
        assert {row[1] for row in remaining} == {"exports.pcx", "module.pcm"} - {name}
        assert f"omitting nonportable record: {place} ({name})" in capsys.readouterr().err
        path.write_bytes(clean)


@pytest.mark.parametrize("driver", ["host", "bootstrap"])
def test_bundled_native_wheel_is_resolved_at_install_time(tmp_path, monkeypatch, capsys, driver):
    import hashlib
    from pcc.driver import cli_bootstrap as cli
    from pcc.package import install, pip_shim, wheel_payload

    module = _load_hatch_build(monkeypatch)
    hook = _new_build_hook(module, tmp_path)
    root = tmp_path / "inputs"
    root.mkdir()
    wheel = _packaged_wheel(root)
    monkeypatch.setenv("PCC_BUILD_WHEELHOUSE", str(root))
    data = {"tag": module._native_wheel_tag()}
    hook._package_wheels(tmp_path, data)
    ((frozen, member),) = data["force_include"].items()
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    assert member == "pcc/runtime/wheels/" + digest + "/" + wheel.name
    wheel.write_bytes(b"changed after packaging")
    bundled = tmp_path / member
    bundled.parent.mkdir(parents=True)
    shutil.copyfile(frozen, bundled)
    monkeypatch.setattr(wheel_payload, "_bundled_wheel_dir", lambda: str(bundled.parents[1]))
    monkeypatch.chdir(tmp_path)
    from pcc.package.environment import default_package_site

    cache = tmp_path / "cache"
    monkeypatch.delenv("PCC_ENVIRONMENT", raising=False)
    monkeypatch.delenv("PCC_PACKAGE_SITE", raising=False)
    monkeypatch.setenv("VIRTUAL_ENV", str(tmp_path / ".venv"))
    monkeypatch.setenv("PCC_PACKAGE_CACHE", str(cache))
    site = Path(default_package_site())
    assert site.is_relative_to(tmp_path / ".venv" / ".pcc")

    def run(name):
        args = ["install", name, "--no-index", "--json"]
        if driver == "host":
            return pip_shim.pip_install_plan(args)
        capsys.readouterr()
        cli._run_native_pip_shim_from_pcc1(args)
        return json.loads(capsys.readouterr().out)

    assert not site.exists()
    assert not run("site-demo==2.0")["ok"]
    assert not site.exists()
    answer = run("site-demo")
    assert answer["ok"] and not answer["acquisitions"], answer
    item, = answer["installs"]
    assert item["resolved_from"] == "bundled-wheel"
    assert item["install_action"] == "installed" and item["cache_record"] is None
    assert item["artifact_sha256"] == digest and Path(item["source_path"]) == bundled
    package = site / "site_demo" / "__init__.py"
    assert package.read_text() == "number = 42\n"
    before = package.stat()
    assert run("site_demo==1.0")["installs"][0]["install_action"] == "already-satisfied"
    assert (before.st_ino, before.st_mtime_ns) == (package.stat().st_ino, package.stat().st_mtime_ns)
    assert not list(cache.rglob("*.whl")) and not list(cache.rglob("pcc-package.json"))
    assert not (cache / "site_demo" / "__init__.py").exists()

    def resolve(**overrides):
        if driver == "host":
            return install._resolve_spec_with_origin("site-demo", cache, **overrides)[0]
        return cli._native_resolve_install_source_result("site-demo", str(cache), **overrides)[0]

    assert resolve(allow_bundled=False) is None
    assert resolve(abi="cpython-compat") is None
    local = _packaged_wheel(tmp_path, version="2.0")
    assert Path(resolve(find_links=[str(tmp_path)])) == local
    monkeypatch.setenv("PCC_PLATFORM_TAG", "other_arch")
    assert resolve() is None
    monkeypatch.delenv("PCC_PLATFORM_TAG")
    bundled.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="invalid bundled wheel"):
        resolve()
    failure = run("site-demo")
    assert not failure["ok"] and "invalid bundled wheel" in failure["error"]
    assert not failure["installs"] and package.read_text() == "number = 42\n"


def test_hatch_rejects_ambiguous_or_unverified_bundles(tmp_path, monkeypatch):
    module = _load_hatch_build(monkeypatch)
    hook = _new_build_hook(module, tmp_path)
    root = tmp_path / "inputs"
    root.mkdir()
    monkeypatch.setenv("PCC_BUILD_WHEELHOUSE", str(root))
    data = {"tag": module._native_wheel_tag()}
    with pytest.raises(ValueError, match="contains no wheels"):
        hook._package_wheels(tmp_path, data)
    wheel = _packaged_wheel(root)
    with pytest.raises(ValueError, match="target does not match"):
        module._check_package_wheel(wheel, "py3-none-other_arch")
    _packaged_wheel(root, version="1.1")
    with pytest.raises(ValueError, match="multiple bundled wheels"):
        hook._package_wheels(tmp_path, data)
    corrupt = _packaged_wheel(root, version="2.0", valid=False)
    with pytest.raises(ValueError, match="incomplete wheel RECORD"):
        module._check_package_wheel(corrupt, data["tag"])
    with pytest.raises(ValueError, match="expected a pcc-native wheel"):
        module._check_package_wheel(root / "sample-1.0-cp315-cp315-win_amd64.whl", data["tag"])
