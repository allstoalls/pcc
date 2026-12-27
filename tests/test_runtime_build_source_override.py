from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat
import sys
from types import SimpleNamespace

import pytest

from pcc.frontends.python import owned_runtime_build
from tests import runtime_build_cache as cache
from tests.test_runtime_archive_consumers import _write_valid_runtime_archive, built_snapshot


_SOURCE_FILES = {
    "pcc/runtime/Makefile": "all:\n",
    "pcc/runtime/src/py_tuple.c": "tuple-c\n",
    "pcc/runtime/py/py_tuple.py": "tuple-python\n",
    "pcc/runtime/include/py_runtime.h": "header\n",
    "pcc/frontends/python/lowering.py": "compiler\n",
    "pcc/backend/emit.py": "backend\n",
}


@pytest.fixture
def runtime_sources(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    for name, content in reversed(tuple(_SOURCE_FILES.items())):
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content.encode("utf-8"))
    runtime = repo / "pcc" / "runtime"
    external = tmp_path / ".frozen-source" / "py_runtime"
    shutil.copytree(runtime, external)
    pcc_bin = repo / ".venv" / "bin" / "pcc"
    pcc_bin.parent.mkdir(parents=True)
    pcc_bin.write_text("fixture compiler launcher\n", encoding="utf-8")
    monkeypatch.setattr(cache, "_REPO_ROOT", repo)
    monkeypatch.setattr(cache, "_RUNTIME_DIR", runtime)
    monkeypatch.setattr(cache, "sys", SimpleNamespace(version="fixture-python", executable=sys.executable))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path / "home"))
    for name in (*cache._PCC_PY_ARCHIVE_ENV_KEYS, "PCC_THREADED_RUNTIME_ARCHIVE"):
        monkeypatch.delenv(name, raising=False)
    # A CI job reserves native provisioning; only a test's fake build passes.
    real_subprocess, real_admission = cache.subprocess, cache.require_native_provisioning_allowed

    def admit_only_a_fake_build():
        if cache.subprocess is real_subprocess:
            real_admission()

    monkeypatch.setattr(cache, "require_native_provisioning_allowed", admit_only_a_fake_build)
    return SimpleNamespace(repo=repo, runtime=runtime, external=external, pcc_bin=pcc_bin)


def test_default_runtime_key_preserves_v4_serialization(runtime_sources, monkeypatch):
    # The v4 fixture pins exact source bytes and the serialized launcher
    # path. A Windows rooted path otherwise gains the current drive and
    # backslashes, which are deliberately part of a real local cache key.
    frozen = Path("/frozen/pcc")
    realpath = cache.os.path.realpath
    def fixed_path(path, *args, **kwargs):
        return "/frozen/pcc" if path == frozen else realpath(path, *args, **kwargs)
    monkeypatch.setattr(cache.os.path, "realpath", fixed_path)
    # v4 sorted Path objects before serializing their logical POSIX names.
    # Windows Path ordering is case-insensitive, so include/ sorts before
    # Makefile, unlike POSIX. Both historical hashes are intentional; do
    # not invalidate existing local caches by changing the production sort.
    expected = "35cde34f4eb2747d1fde381e" if os.name == "nt" else "7a7329e45c09cd208ce0c982"
    assert cache._pcc_runtime_source_key(frozen) == expected


@pytest.mark.parametrize("flavour, expected", [
    ("posix", "7a7329e45c09cd208ce0c982"),
    ("windows", "35cde34f4eb2747d1fde381e"),
])
def test_v4_serialization_pins_both_path_orderings(flavour, expected):
    import hashlib
    from pathlib import PurePosixPath, PureWindowsPath

    path_type = PureWindowsPath if flavour == "windows" else PurePosixPath
    digest = hashlib.sha256(b"fixture-python/frozen/pcc")
    for name in cache._PCC_PY_ARCHIVE_ENV_KEYS:
        digest.update(name.encode("utf-8"))
    # Reproduce the two historical pathname orderings without changing the
    # current host's filesystem or launcher path.
    for name in sorted(_SOURCE_FILES, key=path_type):
        digest.update(name.encode("utf-8"))
        digest.update(_SOURCE_FILES[name].encode("utf-8"))
    assert digest.hexdigest()[:24] == expected


def test_real_launcher_path_remains_in_the_runtime_key(runtime_sources):
    original = runtime_sources.pcc_bin
    other = original.with_name("other-pcc")
    other.write_bytes(original.read_bytes())
    assert cache._pcc_runtime_source_key(original) != cache._pcc_runtime_source_key(other)


def test_identical_external_runtime_uses_same_logical_source_key(runtime_sources):
    sources = runtime_sources
    assert cache._pcc_runtime_source_key(
        sources.pcc_bin, runtime_source=sources.external,
    ) == cache._pcc_runtime_source_key(sources.pcc_bin)
    assert cache._pcc_runtime_cache_key(
        sources.pcc_bin, variant="pcc-py", runtime_source=sources.external,
    ) == cache._pcc_runtime_cache_key(sources.pcc_bin, variant="pcc-py")


def test_runtime_override_hashes_selected_tuple_and_current_compiler(runtime_sources):
    sources = runtime_sources
    original = cache._pcc_runtime_source_key(sources.pcc_bin, runtime_source=sources.external)
    (sources.runtime / "py" / "py_tuple.py").write_text("working-tree variant\n")
    assert cache._pcc_runtime_source_key(sources.pcc_bin, runtime_source=sources.external) == original
    (sources.external / "py" / "py_tuple.py").write_text("tuple control\n")
    tuple_changed = cache._pcc_runtime_source_key(sources.pcc_bin, runtime_source=sources.external)
    assert tuple_changed != original
    (sources.repo / "pcc" / "frontends" / "python" / "lowering.py").write_text("compiler changed\n")
    assert cache._pcc_runtime_source_key(sources.pcc_bin, runtime_source=sources.external) != tuple_changed


def test_source_keys_follow_the_sources_of_a_checkout_in_a_dot_directory(runtime_sources, tmp_path, monkeypatch):
    repo = tmp_path / ".claude" / "worktrees" / "task"
    shutil.copytree(runtime_sources.repo, repo)
    monkeypatch.setattr(cache, "_REPO_ROOT", repo)
    monkeypatch.setattr(cache, "_RUNTIME_DIR", repo / "pcc" / "runtime")
    keys = (
        lambda: cache._pcc_runtime_source_key(runtime_sources.pcc_bin),
        cache.self_host_source_key.__wrapped__,
    )
    original = [key() for key in keys]
    assert original[0] == cache._pcc_runtime_source_key(
        runtime_sources.pcc_bin, runtime_source=runtime_sources.external)
    (repo / "pcc" / "runtime" / "py" / "py_tuple.py").write_text("changed\n")
    changed = [key() for key in keys]
    assert changed[0] != original[0] and changed[1] != original[1]
    hidden = repo / "pcc" / "runtime" / ".scratch" / "note.py"
    hidden.parent.mkdir()
    hidden.write_text("not a source\n")
    assert [key() for key in keys] == changed


@pytest.mark.parametrize("threaded", (False, True))
def test_runtime_override_copies_readonly_source_into_writable_verified_staging(
    runtime_sources, monkeypatch, threaded,
):
    # ``threaded`` selects the helper; both build the one threaded runtime.
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    sources = runtime_sources
    selected_tuple = sources.external / "py" / "py_tuple.py"
    selected_tuple.write_text("frozen tuple control\n", encoding="utf-8")
    stale = sources.external / "build_py"
    stale.mkdir()
    (stale / "py_tuple.o").write_bytes(b"stale object")
    (sources.external / "libpy_runtime_pcc_py.a").write_bytes(b"stale archive")
    (sources.external / "libpy_runtime_pcc_py.a.provenance.json").write_text("stale receipt")
    all_sources = [sources.external, *sources.external.rglob("*")]
    old_modes = {path: stat.S_IMODE(path.stat().st_mode) for path in all_sources}
    for path in all_sources:
        path.chmod(0o555 if path.is_dir() else 0o444)
    builds = []

    def fake_build(command, **kwargs):
        staging = built_snapshot(command)
        builds.append(staging)
        assert staging != sources.external and staging != sources.runtime
        assert (staging / "py" / "py_tuple.py").read_text() == "frozen tuple control\n"
        assert not (staging / "build_py").exists()
        assert not (staging / "libpy_runtime_pcc_py.a").exists()
        assert not (staging / "libpy_runtime_pcc_py.a.provenance.json").exists()
        for path in (staging, *staging.rglob("*")):
            assert path.stat().st_mode & stat.S_IWUSR, path
            if path.is_dir():
                assert path.stat().st_mode & stat.S_IXUSR, path
        # The compiled copy has the same bytes at a path of its own.
        compiled = Path(command[command.index("--runtime-dir") + 1])
        assert compiled not in (staging, sources.external, sources.runtime)
        assert (compiled / "py" / "py_tuple.py").read_text() == "frozen tuple control\n"
        assert kwargs["env"]["PYTHONPATH"].split(os.pathsep)[0] == str(sources.repo)
        assert "PCC_WITH_THREADS" not in kwargs["env"]
        _write_valid_runtime_archive(staging)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(cache, "subprocess", SimpleNamespace(run=fake_build))
    builder = cache.cached_threaded_pcc_python_runtime if threaded else cache.cached_pcc_python_runtime
    try:
        runtime = builder(runtime_source=sources.external)
        assert builder(runtime_source=sources.external) == runtime
        assert len(builds) == 1
        assert selected_tuple.read_text() == "frozen tuple control\n"
        assert stat.S_IMODE(selected_tuple.stat().st_mode) == 0o444
        assert stat.S_IMODE(sources.external.stat().st_mode) == 0o555
        archive = runtime / "libpy_runtime_pcc_py.a"
        cache.verify_runtime_archive_manifest(archive, runtime_root=runtime)
        variant = "pcc-py"
        assert cache._pcc_runtime_cache_is_complete(
            runtime=runtime, archive=archive,
            marker=runtime / (".pcc-" + variant + "-complete"),
            key=cache._pcc_runtime_cache_key(sources.pcc_bin, variant=variant, runtime_source=sources.external),
        )
    finally:
        for path, mode in old_modes.items():
            path.chmod(mode)


def test_runtime_cache_key_binds_shared_codegen_identity(runtime_sources, monkeypatch):
    monkeypatch.setattr(cache, "codegen_checksum", lambda: "1" * 64)
    before = cache._pcc_runtime_cache_key(runtime_sources.pcc_bin, variant="pcc-py")
    monkeypatch.setattr(cache, "codegen_checksum", lambda: "2" * 64)
    after = cache._pcc_runtime_cache_key(runtime_sources.pcc_bin, variant="pcc-py")
    assert before != after


@pytest.mark.parametrize("value", (None, "", "1", "true", "yes", "on", " YES "))
def test_default_runtime_forwards_effective_thread_configuration(tmp_path, monkeypatch, value):
    if value is None:
        monkeypatch.delenv("PCC_WITH_THREADS", raising=False)
    else:
        monkeypatch.setenv("PCC_WITH_THREADS", value)
    expected = owned_runtime_build.runtime_build_config()["threads"]
    assert expected is True
    source = tmp_path / "selected-runtime"
    result = tmp_path / "cached-runtime"
    calls = []

    def record_build(**kwargs):
        calls.append(kwargs)
        return result

    monkeypatch.setattr(cache, "_cached_pcc_python_runtime", record_build)
    assert cache.cached_pcc_python_runtime(runtime_source=source) is result
    assert calls == [{"threaded": expected, "runtime_source": source}]


@pytest.mark.parametrize("value", ("0", "false", "no", "off"))
def test_single_thread_runtime_request_fails_explicitly(monkeypatch, value):
    monkeypatch.setenv("PCC_WITH_THREADS", value)
    with pytest.raises(ValueError, match="single-thread runtime was removed"):
        owned_runtime_build.runtime_build_config()


@pytest.mark.parametrize("threaded", (True,))
def test_default_runtime_follows_configuration_default_changes(monkeypatch, threaded):
    monkeypatch.delenv("PCC_WITH_THREADS", raising=False)
    monkeypatch.setattr(
        owned_runtime_build, "runtime_build_config",
        lambda: {"threads": threaded, "refcount": "atomic"},
    )
    calls = []
    result = Path("selected-default-cache")

    def record_build(**kwargs):
        calls.append(kwargs)
        return result

    monkeypatch.setattr(cache, "_cached_pcc_python_runtime", record_build)
    assert cache.cached_pcc_python_runtime() is result
    assert calls == [{"threaded": threaded, "runtime_source": None}]


def test_threaded_runtime_helper_uses_the_one_build(tmp_path, monkeypatch):
    monkeypatch.delenv("PCC_WITH_THREADS", raising=False)
    calls = []
    source = tmp_path / "selected-runtime"
    result = tmp_path / "threaded-cache"

    def record_build(**kwargs):
        calls.append(kwargs)
        return result

    monkeypatch.setattr(cache, "_cached_pcc_python_runtime", record_build)
    assert cache.cached_threaded_pcc_python_runtime(runtime_source=source) is result
    assert calls == [{"threaded": True, "runtime_source": source}]


def test_every_thread_setting_selects_the_one_threaded_cache_entry(runtime_sources, monkeypatch):
    # Exercise real cache keys, staging, provenance and publication. Only the
    # builder is replaced by tiny host-emitted archive fixtures, not a runtime build.
    # Every runtime is threaded: one entry serves both helpers, and asking for
    # the removed single-thread runtime fails explicitly.
    sources = runtime_sources
    builds = []

    def fake_build(command, **kwargs):
        assert "PCC_WITH_THREADS" not in kwargs["env"]
        builds.append(command)
        _write_valid_runtime_archive(built_snapshot(command), return_value=len(builds))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(cache, "subprocess", SimpleNamespace(run=fake_build))
    monkeypatch.delenv("PCC_WITH_THREADS", raising=False)
    default = cache.cached_pcc_python_runtime(runtime_source=sources.external)
    assert default.name.endswith("-pcc-py")
    monkeypatch.setenv("PCC_WITH_THREADS", "1")
    assert cache.cached_pcc_python_runtime(runtime_source=sources.external) == default
    assert cache.cached_threaded_pcc_python_runtime(runtime_source=sources.external) == default
    monkeypatch.setenv("PCC_WITH_THREADS", "0")
    with pytest.raises(ValueError, match="single-thread runtime was removed"):
        cache.cached_pcc_python_runtime(runtime_source=sources.external)
    assert len(builds) == 1


_MAKE_NOISE = "\n".join(
    "PYTHONPATH=/repo pcc --python-library --emit-llvm=build_py/m%d.ll py/m%d.py" % (i, i)
    for i in range(200)
)
_COMPILE_ERROR = (
    "Error: py/freestanding_allocator.py:0:0: error: PCC-PY-COMPILE-001: "
    "[python-frontend] freestanding module functions require @c_abi_export: _walk\n"
    "  note: exception_type=RuntimeError\n"
    "make[1]: *** [build_py/freestanding_allocator.o] Error 1\n"
)


def _failing_build(builds, output):
    def fake_build(command, **kwargs):
        builds.append(built_snapshot(command))
        return SimpleNamespace(returncode=2, stdout=_MAKE_NOISE + "\n", stderr=output)

    return fake_build


def test_failed_runtime_build_leads_with_its_compiler_diagnostic(runtime_sources, monkeypatch):
    # A broken runtime module used to fail every dependent test with the whole
    # Make log, its one error line buried after hundreds of command lines.
    monkeypatch.setenv("PYTEST_XDIST_TESTRUNUID", "run-a")
    builds = []
    monkeypatch.setattr(
        cache, "subprocess",
        SimpleNamespace(run=_failing_build(builds, _COMPILE_ERROR)),
    )
    with pytest.raises(cache.RuntimeBuildFailed) as failure:
        cache.cached_pcc_python_runtime(runtime_source=runtime_sources.external)
    message = str(failure.value)
    first_lines = message.splitlines()[:3]
    assert any("error: PCC-PY-COMPILE-001" in line for line in first_lines), message
    assert "freestanding module functions require @c_abi_export: _walk" in message
    assert "note: exception_type=RuntimeError" in message
    assert "pcc --python-library" not in message
    log = Path(message.rsplit("full build log: ", 1)[1].strip())
    assert log.read_text(encoding="utf-8") == _MAKE_NOISE + "\n" + _COMPILE_ERROR
    assert len(builds) == 1


def test_compiler_error_fails_the_rest_of_the_run_without_rebuilding(
    runtime_sources, monkeypatch,
):
    # The same sources and compiler give the same compiler error: the rest of
    # this run's dependents (every xdist worker) report it at once instead of
    # each repeating a minutes-long build. The next run builds again.
    builds = []
    monkeypatch.setattr(
        cache, "subprocess",
        SimpleNamespace(run=_failing_build(builds, _COMPILE_ERROR)),
    )
    monkeypatch.setenv("PYTEST_XDIST_TESTRUNUID", "run-a")
    with pytest.raises(cache.RuntimeBuildFailed) as first:
        cache.cached_pcc_python_runtime(runtime_source=runtime_sources.external)
    with pytest.raises(cache.RuntimeBuildFailed) as again:
        cache.cached_pcc_python_runtime(runtime_source=runtime_sources.external)
    assert len(builds) == 1
    assert "not rebuilt" in str(again.value)
    assert "error: PCC-PY-COMPILE-001" in str(again.value).splitlines()[1]
    assert str(first.value).rsplit("full build log: ", 1)[1] == (
        str(again.value).rsplit("full build log: ", 1)[1]
    )
    monkeypatch.setenv("PYTEST_XDIST_TESTRUNUID", "run-b")
    with pytest.raises(cache.RuntimeBuildFailed):
        cache.cached_pcc_python_runtime(runtime_source=runtime_sources.external)
    assert len(builds) == 2


def test_failure_without_a_compiler_diagnostic_is_retried(runtime_sources, monkeypatch):
    # An environmental failure (here a launcher replaced mid-build) may pass
    # on the next attempt; only compiler diagnostics are recorded.
    builds = []
    output = (
        "python: can't open file '/repo/.venv/bin/pcc': [Errno 2] No such file\n"
        "make: *** [libpy_runtime_pcc_py.a] Error 2\n"
    )
    monkeypatch.setattr(cache, "subprocess", SimpleNamespace(run=_failing_build(builds, output)))
    monkeypatch.setenv("PYTEST_XDIST_TESTRUNUID", "run-a")
    for _ in range(2):
        with pytest.raises(cache.RuntimeBuildFailed) as failure:
            cache.cached_pcc_python_runtime(runtime_source=runtime_sources.external)
        assert "can't open file" in str(failure.value).splitlines()[1]
    assert len(builds) == 2


def test_successful_build_clears_an_earlier_runs_failure_record(runtime_sources, monkeypatch):
    builds = []
    monkeypatch.setattr(
        cache, "subprocess",
        SimpleNamespace(run=_failing_build(builds, _COMPILE_ERROR)),
    )
    monkeypatch.setenv("PYTEST_XDIST_TESTRUNUID", "run-a")
    with pytest.raises(cache.RuntimeBuildFailed):
        cache.cached_pcc_python_runtime(runtime_source=runtime_sources.external)

    def fake_build(command, **kwargs):
        builds.append(built_snapshot(command))
        _write_valid_runtime_archive(built_snapshot(command))
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(cache, "subprocess", SimpleNamespace(run=fake_build))
    monkeypatch.setenv("PYTEST_XDIST_TESTRUNUID", "run-b")
    runtime = cache.cached_pcc_python_runtime(runtime_source=runtime_sources.external)
    assert len(builds) == 2
    assert not list(runtime.parent.glob("*.failed.json"))
    monkeypatch.setenv("PYTEST_XDIST_TESTRUNUID", "run-a")
    assert cache.cached_pcc_python_runtime(runtime_source=runtime_sources.external) == runtime
    assert len(builds) == 2


def test_settings_an_archive_depends_on_select_their_own_cache_entry(runtime_sources, monkeypatch):
    def key():
        return cache._pcc_runtime_cache_key(runtime_sources.pcc_bin, variant="pcc-py")

    monkeypatch.delenv("PCC_SELF_BRANCH_PROTECTION", raising=False)
    plain = key()
    for name in (*cache._NOT_ARCHIVE_SETTINGS, "PCC_OUTER_PARALLELISM", "PCC_RUNTIME_BUILD_JOBS"):
        monkeypatch.setenv(name, "1")
        assert key() == plain, name
    monkeypatch.setenv("PCC_SELF_BRANCH_PROTECTION", "1")
    assert key() != plain
    # What the key leaves out does not reach the builder as an input either.
    environment = cache._runtime_build_environment()
    assert environment["PCC_SELF_BRANCH_PROTECTION"] == "1"
    assert not set(cache._NOT_ARCHIVE_SETTINGS) & set(environment)


def test_sources_edited_during_the_lookup_are_not_published(runtime_sources, monkeypatch):
    copy = cache._copy_runtime_sources

    def edit_then_copy(selected, target):
        (runtime_sources.runtime / "py" / "py_tuple.py").write_text("edited\n", encoding="utf-8")
        copy(selected, target)

    monkeypatch.setattr(cache, "_copy_runtime_sources", edit_then_copy)
    monkeypatch.setattr(
        cache, "subprocess",
        SimpleNamespace(run=lambda *_args, **_kwargs: pytest.fail("built sources that the key does not name")),
    )
    with pytest.raises(cache.RuntimeBuildFailed, match="sources changed"):
        cache.cached_pcc_python_runtime()
    cache_root = Path.home() / ".cache/pcc/test-artifacts/runtime-builds"
    assert not list(cache_root.glob("*-pcc-py"))
