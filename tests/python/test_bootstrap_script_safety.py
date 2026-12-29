"""Behavioral safety contracts for the portable bootstrap driver.

``scripts/bootstrap.py`` replaced ``scripts/bootstrap.sh``.  These tests hold
the same contracts the shell text used to encode, but exercise the Python
functions instead of grepping a script:

* a failed stage must not leave a previous run's artifact in place,
* stage boundaries are restartable (``--from-stage``/``--stage``/``--reuse-stage1``),
* default stage execution is memory-guarded and time-bounded,
* a self-backend stage runs through the native deferred wrapper (Python, not
  ``/bin/bash``),
* the fixed point is bytes-or-fail on every format (no normalized acceptance),
* the removed LLVM oracle cannot be selected again.
"""

from __future__ import annotations

import pytest

from scripts import bootstrap
from scripts import file_lock


def _private_performance_lock(monkeypatch, tmp_path):
    # Mocked stages take a lock of their own: the shared performance lock
    # belongs to real heavy jobs and may be held by one right now.
    monkeypatch.setattr(file_lock, "performance_lock_path", lambda root: tmp_path / "performance.lock")


def _options(tmp_path, **environment):
    # The mocked compiler/receipt fixtures have a known guard cap; automatic
    # availability and platform reserve selection have separate fixtures.
    settings = {"PCC_BOOTSTRAP_OUT_DIR": str(tmp_path / "out"),
                "PCC_WORKER_TREE_BUDGET_BYTES": str(1024**3), **environment}
    return bootstrap.validate_settings(bootstrap.Options(settings))


def test_default_backend_is_the_owned_self_backend():
    """No ``uname`` special case: the owned backend is the only backend."""

    assert bootstrap.Options({}).backend == "self"
    explicit = bootstrap.parse_args(["--backend", "self"], bootstrap.Options({}))
    assert explicit.backend == "self"
    assert explicit.backend_explicit is True


def test_clean_removes_the_output_directory(tmp_path):
    options = _options(tmp_path)
    options.out_dir.mkdir(parents=True, exist_ok=True)
    (options.out_dir / "pcc1").write_bytes(b"stage")
    assert bootstrap.main(["--clean", "--out-dir", str(options.out_dir)]) == 0
    assert not options.out_dir.exists()


def test_failed_stage_removes_a_stale_artifact(tmp_path, monkeypatch):
    options = _options(tmp_path)
    options.out_dir.mkdir(parents=True, exist_ok=True)
    stale = options.stage_output(1)
    stale.write_bytes(b"previous stage")

    monkeypatch.setattr(bootstrap, "_run_guarded", lambda *a, **k: (3, None))
    with pytest.raises(bootstrap.BootstrapError) as excinfo:
        bootstrap.run_stage(1, stale, ["python", "-m", "pcc"], options)

    assert excinfo.value.exit_code == 3
    assert not stale.exists(), "a failed stage left a stale artifact in place"


def test_missing_artifact_after_a_successful_command_fails_closed(
    tmp_path, monkeypatch
):
    options = _options(tmp_path)
    options.out_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(bootstrap, "_run_guarded", lambda *a, **k: (0, None))
    with pytest.raises(bootstrap.BootstrapError) as excinfo:
        bootstrap.run_stage(1, options.stage_output(1), ["python", "-m", "pcc"], options)

    assert excinfo.value.exit_code == 127


def test_stage_boundaries_are_restartable(tmp_path):
    options = bootstrap.Options({})
    parsed = bootstrap.parse_args(
        ["--from-stage", "3", "--stage", "3", "--reuse-stage1"], options
    )
    assert parsed.start_stage == 3
    assert parsed.stage_limit == 3
    assert parsed.reuse_stage1 is True

    short = bootstrap.parse_args(["--start-stage", "2", "--stage", "2"], options)
    assert short.start_stage == 2 and short.stage_limit == 2


@pytest.mark.parametrize("archive", ["missing", "present", "automatic"])
def test_separate_stage2_checks_its_named_input_before_lock_admission(tmp_path, monkeypatch, archive):
    runtime = tmp_path / "runtime.a"
    if archive == "present":
        runtime.touch()
    options = _options(
        tmp_path, PCC_RUNTIME_ARCHIVE=str(runtime) if archive != "automatic" else "",
        PCC_BOOTSTRAP_DEFER_FRONTEND_CODEGEN="1",
    )
    options.start_stage = options.stage_limit = 2
    _private_performance_lock(monkeypatch, tmp_path)
    monkeypatch.setattr(bootstrap, "_run_locked_chain", lambda _: pytest.fail("started a second build"))
    if archive == "automatic":
        monkeypatch.setattr(bootstrap, "owned_runtime_archive", lambda _: pytest.fail("unguarded build"))
    message = "requires a runtime archive" if archive == "missing" else "performance lock"
    with file_lock.exclusive_file_lock(tmp_path / "performance.lock"):
        with pytest.raises(bootstrap.BootstrapError, match=message):
            bootstrap.run_chain(options)
    assert not options.out_dir.exists()


def test_locked_chain_io_error_is_not_misreported_as_contention(tmp_path, monkeypatch):
    _private_performance_lock(monkeypatch, tmp_path)

    def fail(_):
        raise BlockingIOError("worker pipe")

    monkeypatch.setattr(bootstrap, "_run_locked_chain", fail)
    with pytest.raises(BlockingIOError, match="worker pipe"):
        bootstrap.run_chain(_options(tmp_path))


def test_chain_runs_only_the_requested_stages(tmp_path, monkeypatch):
    options = _options(tmp_path)
    options.start_stage = 2
    options.stage_limit = 2
    ran: list[int] = []
    _private_performance_lock(monkeypatch, tmp_path)
    monkeypatch.setattr(bootstrap, "cache_identity_environment", lambda *a: None)
    checked = []
    monkeypatch.setattr(bootstrap, "stage_exec_barrier",
                        lambda path, stage, opts: checked.append((path, stage)) or 0)
    monkeypatch.setattr(
        bootstrap, "run_stage", lambda stage, out, cmd, opts: ran.append(stage)
    )

    assert bootstrap.run_chain(options) == 0
    assert checked == [(options.stage_output(1), 1)]
    assert ran == [2]


def test_reuse_stage1_skips_the_host_stage(tmp_path, monkeypatch):
    options = _options(tmp_path)
    options.reuse_stage1 = True
    options.out_dir.mkdir(parents=True, exist_ok=True)
    options.stage_output(1).write_bytes(b"existing pcc1")
    options.start_stage = 2
    options.stage_limit = 2
    ran: list[int] = []
    _private_performance_lock(monkeypatch, tmp_path)
    monkeypatch.setattr(bootstrap, "cache_identity_environment", lambda *a: None)
    checked = []
    monkeypatch.setattr(bootstrap, "stage_exec_barrier",
                        lambda path, stage, opts: checked.append((path, stage)) or 0)
    monkeypatch.setattr(
        bootstrap, "run_stage", lambda stage, out, cmd, opts: ran.append(stage)
    )

    assert bootstrap.run_chain(options) == 0
    assert checked == [(options.stage_output(1), 1)]
    assert ran == [2]


@pytest.mark.parametrize("start", (1, 2))
def test_stage2_never_uses_a_reused_compiler_with_failed_parity(tmp_path, monkeypatch, start):
    options = _options(tmp_path)
    options.reuse_stage1 = True
    options.out_dir.mkdir(parents=True)
    options.stage_output(1).write_bytes(b"stale pcc1")
    options.start_stage = start
    options.stage_limit = 2
    _private_performance_lock(monkeypatch, tmp_path)
    monkeypatch.setattr(bootstrap, "cache_identity_environment", lambda *args: None)
    monkeypatch.setattr(bootstrap, "stage_exec_barrier", lambda *args: 96)
    monkeypatch.setattr(bootstrap, "run_stage", lambda *args: pytest.fail("stage2 started"))
    assert bootstrap.run_chain(options) == 96


def test_default_stage_execution_is_memory_guarded_and_bounded(tmp_path):
    options = _options(
        tmp_path,
        PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES="4294967296",
        PCC_BOOTSTRAP_STAGE_TIMEOUT="1234",
    )
    assert options.external_memory_guard == "0"
    guard_dir = options.out_dir / "stage2.process.guard"
    command = bootstrap._posix_guard_command(guard_dir, options, ["compiler"])

    assert command[1].endswith("run_process_tree_sample.py")
    assert command[command.index("--result") + 1] == str(guard_dir / "result.json")
    assert command[command.index("--max-tree-rss-bytes") + 1] == "4294967296"
    assert command[command.index("--timeout") + 1] == "1234"
    assert command[-2:] == ["--", "compiler"]


@pytest.mark.parametrize("retain", [False, True])
def test_process_rss_history_follows_existing_process_sample_retention(tmp_path, retain):
    environment = {"PCC_BOOTSTRAP_KEEP_PROCESS_SAMPLES": "1"} if retain else {}
    options = _options(tmp_path, **environment)
    command = bootstrap._posix_guard_command(options.out_dir / "guard", options, ["compiler"])
    assert ("--process-rss-history" in command) is retain
    assert command[-2:] == ["--", "compiler"]
    unchanged = bootstrap._posix_guard_command(
        options.out_dir / "guard", _options(tmp_path), ["compiler"],
    )
    assert [part for part in command if part != "--process-rss-history"] == unchanged


def test_two_hour_ci_stage_deadline_preserves_local_default_and_memory_guard(tmp_path):
    assert bootstrap.Options({}).stage_timeout == 1800
    assert bootstrap.SAFE_MAX_STAGE_TIMEOUT == 7200
    options = _options(
        tmp_path, PCC_BOOTSTRAP_STAGE_TIMEOUT="7200",
        PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES="4294967296",
    )
    command = bootstrap._posix_guard_command(options.out_dir / "guard", options, ["compiler"])
    assert command[command.index("--timeout") + 1] == "7200"
    assert command[command.index("--max-tree-rss-bytes") + 1] == "4294967296"


@pytest.mark.parametrize("timeout", ("0", "-1", "7201"))
def test_ci_stage_deadline_remains_positive_and_capped(tmp_path, timeout):
    with pytest.raises(bootstrap.BootstrapError, match="PCC_BOOTSTRAP_STAGE_TIMEOUT"):
        _options(tmp_path, PCC_BOOTSTRAP_STAGE_TIMEOUT=timeout)


def test_stage_smoke_stops_if_native_compiler_cannot_start(tmp_path, monkeypatch, capsys):
    options = _options(tmp_path, PCC_BOOTSTRAP_STAGE_EXEC_DELAY="0")
    options.out_dir.mkdir(parents=True)
    stage_binary = tmp_path / "pcc1"
    commands = []

    def fail_help(command, **kwargs):
        commands.append(command)
        return bootstrap.subprocess.CompletedProcess(command, 9 if "--help" in command else 0)

    monkeypatch.setattr(bootstrap.subprocess, "run", fail_help)
    assert bootstrap.stage_exec_barrier(stage_binary, 1, options) == 9
    assert commands == [[str(stage_binary), "--help"]]
    assert "--help" in capsys.readouterr().err


@pytest.mark.parametrize("inherited,expected", [(0, 4096), (2048, 2048), (8192, 4096)])
def test_split_smoke_keeps_checked_route_and_smaller_guard(inherited, expected):
    from pcc.frontends.python.pipeline_frontend_indexed_stage import require_host_indexed_split

    source = {
        "PCC_HOST_INDEXED_PROCESS_SPLIT": "1",
        "PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES": "4096",
        "PCC_BOOTSTRAP_STAGE1_WORKER_TRACEBACK": "1",
        "PCC_STAGE1_CHECKPOINT_ROOT": "/unavailable",
        "PCC_STAGE2_CHECKPOINT_ROOT": "/unavailable",
    }
    if inherited:
        source["PCC_WORKER_TREE_BUDGET_BYTES"] = str(inherited)
    options = bootstrap.Options(source)
    env = bootstrap._smoke_environment(1, options)
    require_host_indexed_split(env, checkpoint_root="", action_cache_plan=None, artifact_dir="owned")
    assert env["PCC_HOST_INDEXED_PROCESS_SPLIT"] == "1"
    assert env["PCC_WORKER_TREE_BUDGET_BYTES"] == str(expected)
    assert env["PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK"] == "1"
    assert env["PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND"] == "1"
    assert not any("CHECKPOINT" in key or "RERAISE" in key for key in env)
    assert "PCC_DIRECT_INDEXED_KERNEL_CAPTURE" not in source


def test_stage_smoke_uses_an_explicit_runtime_archive(tmp_path, monkeypatch):
    """A compiled stage cannot rebuild the runtime archive, so hand it one.

    Without an explicit archive the native compiler treats the archive as
    unproved, enters the host-Python rebuild path and fails closed with
    "no-libpython function unavailable: ..._acquire_runtime_build_lock" --
    the stage barrier then fails for a reason that has nothing to do with the
    freshly built compiler.
    """

    import subprocess as subprocess_module

    runtime = tmp_path / "libpy_runtime_pcc_py.a"
    runtime.write_bytes(b"archive")
    options = bootstrap.Options(
        {
            "PCC_BOOTSTRAP_OUT_DIR": str(tmp_path / "out"),
            "PCC_RUNTIME_ARCHIVE": str(runtime),
        }
    )
    options.out_dir.mkdir(parents=True, exist_ok=True)
    stage_binary = tmp_path / "pcc1"
    stage_binary.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    stage_binary.chmod(0o755)
    seen: dict[str, str] = {}

    def fake_run(command, **kwargs):
        seen.update(kwargs.get("env") or {})
        stderr = kwargs.get("stderr")
        if hasattr(stderr, "write"):
            stderr.write(b"")
        return subprocess_module.CompletedProcess(command, 0)

    monkeypatch.setattr(bootstrap.subprocess, "run", fake_run)
    monkeypatch.setattr(bootstrap, "_check_smoke_result", lambda *args: 0)
    monkeypatch.setattr(bootstrap.bootstrap_parity, "verify", lambda *args: 0)
    assert bootstrap.stage_exec_barrier(stage_binary, 1, options) == 0
    assert seen["PCC_RUNTIME_ARCHIVE"] == str(runtime)


@pytest.mark.parametrize(
    "program_returncode,program_stderr,expected",
    [
        (9, b"native program failed\n", 9),
        (0, b"pcc runtime: refcount operation on an unmanaged pointer\n", 97),
        (0, b"pcc runtime: object cell freed twice\n", 97),
    ],
    ids=["execution-failed", "execution-ownership-failed", "execution-double-free"],
)
def test_stage_smoke_rejects_a_failed_emitted_program(
    tmp_path, monkeypatch, program_returncode, program_stderr, expected
):
    import subprocess as subprocess_module

    options = _options(
        tmp_path, PCC_BOOTSTRAP_STAGE_EXEC_DELAY="0",
        PCC_BOOTSTRAP_SMOKE_REFCOUNT_AUDIT="0", PCC_BOOTSTRAP_SMOKE_REFCOUNT_PROBE_MODE="0",
    )
    options.out_dir.mkdir(parents=True)
    stage_binary = tmp_path / "pcc1"
    commands = []
    emitted = None

    def fake_run(command, **kwargs):
        nonlocal emitted
        commands.append(list(command))
        if "-o" in command or list(command) == [emitted]:
            assert kwargs["env"]["PCC_GC_REFCOUNT_PROVENANCE_PROBE"] == "2"
        if "-o" in command:
            emitted = command[command.index("-o") + 1]
        if list(command) == [emitted]:
            kwargs["stderr"].write(program_stderr)
            return subprocess_module.CompletedProcess(command, program_returncode)
        return subprocess_module.CompletedProcess(command, 0)

    monkeypatch.setattr(bootstrap.subprocess, "run", fake_run)
    assert bootstrap.stage_exec_barrier(stage_binary, 1, options) == expected
    assert commands[-1] == [emitted]
    assert not list(options.out_dir.glob("stage-smoke.*"))


@pytest.mark.parametrize("code,expected", [(0, 97), (17, 17)])
def test_an_unreadable_audit_cannot_qualify_a_stage(tmp_path, monkeypatch, capsys, code, expected):
    from pathlib import Path
    import subprocess

    options = _options(tmp_path, PCC_BOOTSTRAP_STAGE_EXEC_DELAY="0")
    options.out_dir.mkdir(parents=True)
    original = Path.read_text

    def fail_audit(path, *args, **kwargs):
        if path.name == "smoke.stderr":
            raise OSError("audit unavailable")
        return original(path, *args, **kwargs)

    def run(command, **kwargs):
        return subprocess.CompletedProcess(command, code if "-o" in command else 0)

    monkeypatch.setattr(Path, "read_text", fail_audit)
    monkeypatch.setattr(bootstrap.subprocess, "run", run)
    assert bootstrap.stage_exec_barrier(tmp_path / "pcc1", 1, options) == expected
    assert "could not read ownership audit" in capsys.readouterr().err


def test_smoke_ownership_context_is_first_fault_and_bounded():
    phases = [f"pcc pipeline phase pid=1 name=phase_{i} elapsed_ms=1" for i in range(8)]
    report = "pcc runtime: refcount operation on an unmanaged pointer (PCC_GC_REFCOUNT_PROVENANCE_PROBE=2)"
    operation = "pcc runtime: refcount provenance operation=decref_checked_tail"
    lines = phases + [report, operation, "secret_pointer=0x1234 /private/path"] + phases
    actual = bootstrap._smoke_ownership_context("\n".join(lines))
    assert actual == [
        "  ownership context before: pipeline name=phase_5",
        "  ownership context before: pipeline name=phase_6",
        "  ownership context before: pipeline name=phase_7",
        "  ownership context first fault: refcount operation on an unmanaged pointer",
        "  ownership context operation: decref_checked_tail",
        "  ownership context after: pipeline name=phase_0",
        "  ownership context after: pipeline name=phase_1",
        "  ownership context after: pipeline name=phase_2",
    ]
    assert bootstrap._smoke_ownership_context("no ownership error") == []
    malformed = "pcc pipeline phase pid=2 name=/private/path"
    assert bootstrap._smoke_phase_label(malformed) == ""
    assert bootstrap._smoke_phase_label("pcc pipeline phase name=" + "x" * 81) == ""
    assert bootstrap._smoke_phase_label("pcc pipeline phase name=a name=b") == ""
    assert bootstrap._smoke_phase_label("pcc coarse phase scope=coordinator phase=artifact_link event=begin clock_ok=1") == "coarse scope=coordinator phase=artifact_link event=begin"
    # A later label, or one following a different first fault, is not bound.
    assert not any("operation:" in row for row in bootstrap._smoke_ownership_context("\n".join([report, phases[0], operation])))
    assert not any("operation:" in row for row in bootstrap._smoke_ownership_context("\n".join(["pcc runtime: object cell freed twice", report, operation])))


@pytest.mark.parametrize("returncode,stderr_text,expected", (
    (0, b"ordinary clean smoke\n", 0),
    (0, b"pcc runtime: refcount operation on an unmanaged pointer\n", 97),
    (19, b"pcc runtime: refcount operation on an unmanaged pointer\n", 19),
))
def test_smoke_context_is_failure_only_and_cannot_replace_gate(tmp_path, monkeypatch, returncode, stderr_text, expected):
    import subprocess as subprocess_module
    options = _options(tmp_path, PCC_BOOTSTRAP_STAGE_EXEC_DELAY="0")
    options.out_dir.mkdir(parents=True, exist_ok=True)
    stage_binary = tmp_path / "pcc1"
    seen = []
    def diagnostic(_text):
        seen.append("context")
        raise RuntimeError("diagnostic context failed")
    def fake_run(command, **kwargs):
        if "-o" in command:
            kwargs["stderr"].write(stderr_text)
            return subprocess_module.CompletedProcess(command, returncode)
        return subprocess_module.CompletedProcess(command, 0)
    monkeypatch.setattr(bootstrap, "_smoke_ownership_context", diagnostic)
    monkeypatch.setattr(bootstrap, "_check_smoke_result", lambda *args: 0)
    monkeypatch.setattr(bootstrap.bootstrap_parity, "verify", lambda *args: 0)
    monkeypatch.setattr(bootstrap.subprocess, "run", fake_run)
    assert bootstrap.stage_exec_barrier(stage_binary, 1, options) == expected
    assert seen == (["context"] if expected else [])
    assert not list(options.out_dir.glob("stage-smoke.*"))


def test_stage_smoke_compares_output_and_checks_both_images(tmp_path, monkeypatch):
    from scripts import verify_nolibpython

    images = []
    monkeypatch.setattr(verify_nolibpython, "check_native_linkage", lambda path: images.append(path) or [])
    compiler, program = tmp_path / "pcc2", tmp_path / "smoke"
    old = f"True {2**80 + 42}\n".encode()
    actual = old + b"(True, True, True) (False, True, True)\n"
    assert bootstrap._check_smoke_result(compiler, program, old, "") == 98
    assert bootstrap._check_smoke_result(compiler, program, b"", "") == 98
    assert bootstrap._check_smoke_result(compiler, program, actual, "unexpected") == 98
    assert bootstrap._check_smoke_result(compiler, program, actual, "") == 0
    assert images == [compiler, program]

    def linked(path):
        if path == program:
            raise ValueError("binary links libpython")
        return []

    monkeypatch.setattr(verify_nolibpython, "check_native_linkage", linked)
    assert bootstrap._check_smoke_result(compiler, program, actual, "") == 99


def _owned_runtime(monkeypatch, tmp_path, result=None):
    """Record owned-builder selections; ``result`` is a path or an exception."""

    from pcc.frontends.python import owned_runtime_build

    owned = tmp_path / "pcc" / "runtime" / "build_owned" / "target" / "threads-atomic"
    owned.mkdir(parents=True)
    archive = owned / "libpy_runtime_pcc_py.a"
    archive.write_bytes(b"!<arch>\n")
    calls = []

    def ensure(runtime_dir, target, **keywords):
        calls.append((runtime_dir, target, keywords))
        if isinstance(result, Exception):
            raise result
        return str(archive)

    monkeypatch.setattr(owned_runtime_build, "ensure_target_runtime", ensure)
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    return archive, calls


def test_smoke_archive_defaults_to_the_repo_runtime_archive(tmp_path, monkeypatch):
    # A fresh checkout has no built archive; give the default one to find.
    monkeypatch.setattr(bootstrap, "ROOT", tmp_path)
    assert bootstrap._smoke_runtime_archive(bootstrap.Options({})) == ""
    built = tmp_path / "pcc" / "runtime" / "libpy_runtime_pcc_py.a"
    built.parent.mkdir(parents=True)
    built.write_bytes(b"!<arch>\n")
    archive = bootstrap._smoke_runtime_archive(bootstrap.Options({}))
    assert archive == str(built)
    assert bootstrap._smoke_runtime_archive(
        bootstrap.Options({"PCC_RUNTIME_ARCHIVE": ""})
    ) == str(built)


def test_owned_runtime_refusal_names_the_explicit_override(tmp_path, monkeypatch):
    _owned_runtime(monkeypatch, tmp_path, ValueError("runtime directory not found"))
    with pytest.raises(bootstrap.BootstrapError, match="runtime directory not found.*PCC_RUNTIME_ARCHIVE"):
        bootstrap.owned_runtime_archive({})


def test_stage2_links_the_owned_runtime_archive_without_an_explicit_one(tmp_path, monkeypatch):
    """A fresh checkout has only the archive Stage1's compile left in build_owned."""

    archive, calls = _owned_runtime(monkeypatch, tmp_path)
    # The builder no longer writes this layout; a stale copy is never chosen.
    legacy = tmp_path / "pcc" / "runtime" / "libpy_runtime_pcc_py.a"
    legacy.write_bytes(b"!<arch>\n")
    options = _options(tmp_path)
    options.out_dir.mkdir(parents=True, exist_ok=True)
    seen = []

    def fake_guarded(target, opts, stage, environment):
        seen.append(dict(environment))
        return 127, None

    monkeypatch.setattr(bootstrap, "_run_guarded", fake_guarded)
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap.run_stage(2, options.stage_output(2), ["pcc1"], options)
    assert [call[0] for call in calls] == [str(tmp_path / "pcc" / "runtime")]
    assert seen[0]["PCC_RUNTIME_ARCHIVE"] == str(archive)


def test_stage2_keeps_an_explicit_runtime_archive(tmp_path, monkeypatch):
    _archive, calls = _owned_runtime(monkeypatch, tmp_path)
    explicit = tmp_path / "explicit.a"
    explicit.write_bytes(b"!<arch>\n")
    assert bootstrap.owned_runtime_archive({"PCC_RUNTIME_ARCHIVE": str(explicit)}) == str(explicit)
    assert not calls


def test_self_stage_runs_through_the_python_native_deferred_wrapper(
    tmp_path, monkeypatch
):
    archive = tmp_path / "libpy_runtime_pcc_py.a"
    archive.write_bytes(b"!<arch>\n")
    options = _options(tmp_path, PCC_RUNTIME_ARCHIVE=str(archive),
                       PCC_STAGE2_LINK_PHASE_TIMING="1")
    options.out_dir.mkdir(parents=True, exist_ok=True)
    captured: list[list[str]] = []

    def fake_guarded(target, opts, stage, environment):
        assert environment["PCC_STAGE2_LINK_PHASE_TIMING"] == "1"
        captured.append(list(target))
        return 127, None

    monkeypatch.setattr(bootstrap, "_run_guarded", fake_guarded)
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap.run_stage(2, options.stage_output(2), ["pcc1"], options)

    wrapper = captured[0][1]
    assert wrapper.endswith("run_pcc_native_deferred.py")
    assert "/bin/bash" not in captured[0]


def test_llvm_oracle_backend_is_rejected():
    """The oracle route died with the llvmlite dependency; fail closed."""

    with pytest.raises(SystemExit) as excinfo:
        bootstrap.parse_args(["--backend", "llvm"], bootstrap.Options({}))
    assert excinfo.value.code == 2
    parsed = bootstrap.parse_args(["--backend", "self"], bootstrap.Options({}))
    assert parsed.backend == "self"


def _fixed_point_pair(tmp_path, left: bytes, right: bytes):
    options = bootstrap.Options({"PCC_BOOTSTRAP_OUT_DIR": str(tmp_path / "out")})
    options.out_dir.mkdir(parents=True, exist_ok=True)
    options.stage_output(2).write_bytes(left)
    options.stage_output(3).write_bytes(right)
    return options


def test_fixed_point_accepts_only_identical_bytes(tmp_path, capsys):
    options = _fixed_point_pair(tmp_path, b"\xcf\xfa\xed\xfe stage", b"\xcf\xfa\xed\xfe stage")
    assert bootstrap.verify_fixed_point(options) == 0
    assert "byte-identical" in capsys.readouterr().out


def test_fixed_point_rejects_size_drift(tmp_path):
    options = _fixed_point_pair(tmp_path, b"a" * 16, b"a" * 17)
    assert bootstrap.verify_fixed_point(options) == 1


def test_fixed_point_rejects_same_size_drift_without_normalizing(tmp_path):
    """ELF build-id / PE timestamp / Mach-O UUID differences are failures."""

    options = _fixed_point_pair(
        tmp_path,
        b"\x7fELF" + b"\x00" * 12 + b"build-id-a",
        b"\x7fELF" + b"\x00" * 12 + b"build-id-b",
    )
    assert bootstrap.verify_fixed_point(options) == 2


def test_successful_stage_prints_the_cpu_split_next_to_wall_time(
    tmp_path, monkeypatch, capsys
):
    """A stage1 slowdown must be diagnosable as work vs host load."""

    options = _options(tmp_path)
    options.out_dir.mkdir(parents=True, exist_ok=True)

    def fake_guarded(target, opts, stage, environment):
        output = opts.stage_output(stage)
        output.write_bytes(b"stage binary")
        output.chmod(0o755)
        return 0, None

    monkeypatch.setattr(bootstrap, "_run_guarded", fake_guarded)
    monkeypatch.setattr(bootstrap, "stage_exec_barrier", lambda *a, **k: 0)
    monkeypatch.setattr(
        bootstrap, "_children_cpu_split", iter([(10.0, 1.0), (910.0, 61.0)]).__next__
    )

    bootstrap.run_stage(1, options.stage_output(1), ["python", "-m", "pcc"], options)

    out = capsys.readouterr().out
    assert "PCC_BOOTSTRAP_STAGE_RESULT stage=1" in out
    assert (
        "PCC_BOOTSTRAP_STAGE_CPU stage=1 user_ms=900000 sys_ms=60000 "
        "cpu_ms=960000" in out
    )


def test_retained_profile_load_surrounds_compile_and_barrier(tmp_path, monkeypatch):
    import json

    options = _options(tmp_path, PCC_BOOTSTRAP_PROFILE_DIR=str(tmp_path / "profile"),
                       PCC_BOOTSTRAP_KEEP_PROCESS_SAMPLES="1")
    options.out_dir.mkdir(parents=True, exist_ok=True)
    events = []

    def compile_stage(target, opts, stage, environment):
        events.append("compile")
        opts.stage_output(stage).write_bytes(b"program")
        opts.stage_output(stage).chmod(0o755)
        return 0, None

    def barrier(*_):
        events.append("execute")
        return 0

    samples = iter([(1, 10, 12, 1), (3, 14, 20, 1)])

    def observe():
        events.append("observe")
        return next(samples)

    monkeypatch.setattr(bootstrap, "_run_guarded", compile_stage)
    monkeypatch.setattr(bootstrap, "stage_exec_barrier", barrier)
    monkeypatch.setattr(bootstrap.perf_host_load, "sample", observe)
    bootstrap.run_stage(1, options.stage_output(1), ["python", "-m", "pcc"], options)
    assert events == ["observe", "compile", "execute", "observe"]
    result = json.loads((tmp_path / "profile/stage1.result.json").read_text())
    assert result["host_load"]["seconds"] == 2
    assert result["host_load"]["background_percent"] == pytest.approx(50)


def _chain_writing(tmp_path, monkeypatch, images, **environment):
    """Run the chain with each stage writing ``images[stage]``."""

    options = _options(tmp_path, **environment)
    ran: list[int] = []

    def run_stage(stage, out, cmd, opts):
        ran.append(stage)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(images[stage])

    _private_performance_lock(monkeypatch, tmp_path)
    monkeypatch.setattr(bootstrap, "cache_identity_environment", lambda *a: None)
    monkeypatch.setattr(bootstrap, "run_stage", run_stage)
    return options, ran


def test_stage2_that_reproduces_pcc1_ends_the_chain(tmp_path, monkeypatch, capsys):
    options, ran = _chain_writing(
        tmp_path, monkeypatch, {1: b"compiler", 2: b"compiler", 3: b"never built"}
    )
    assert bootstrap.run_chain(options) == 0
    assert ran == [1, 2]
    assert not options.stage_output(3).exists()
    out = capsys.readouterr().out
    first, second = options.stage_output(1).name, options.stage_output(2).name
    assert f"PCC_BOOTSTRAP_STAGE_IDENTITY stage=2 compiler={first} output={second} identical=1" in out
    assert "OK — Self-host gate passed at stage 2." in out


def test_stage2_drift_sends_the_chain_to_stage3(tmp_path, monkeypatch, capsys):
    options, ran = _chain_writing(
        tmp_path, monkeypatch, {1: b"host-built", 2: b"native", 3: b"native"}
    )
    assert bootstrap.run_chain(options) == 0
    assert ran == [1, 2, 3]
    out = capsys.readouterr().out
    assert "identical=0 drift=size" in out
    assert "stage3 decides the fixed point" in out
    assert "pcc2 and pcc3 are byte-identical" in out


def test_stage3_drift_still_fails_after_stage2_drift(tmp_path, monkeypatch, capsys):
    options, ran = _chain_writing(
        tmp_path, monkeypatch, {1: b"host-built", 2: b"native-a", 3: b"native-b"}
    )
    assert bootstrap.run_chain(options) == 2
    assert ran == [1, 2, 3]
    assert "pcc2 / pcc3: bytes drift" in capsys.readouterr().out


@pytest.mark.parametrize("requirement", ["environment", "argument"])
def test_required_stage3_runs_after_a_reproducing_stage2(tmp_path, monkeypatch, capsys, requirement):
    environment = {"PCC_BOOTSTRAP_REQUIRE_STAGE3": "1"} if requirement == "environment" else {}
    options, ran = _chain_writing(
        tmp_path, monkeypatch, {1: b"compiler", 2: b"compiler", 3: b"compiler"}, **environment
    )
    if requirement == "argument":
        options = bootstrap.parse_args(["--require-stage3"], options)
    assert options.require_stage3 is True
    assert bootstrap.run_chain(options) == 0
    assert ran == [1, 2, 3]
    out = capsys.readouterr().out
    assert "identical=1" in out and "--require-stage3: building pcc3 anyway." in out
    assert "passed at stage 2" not in out


def test_stage2_only_chain_is_unchanged(tmp_path, monkeypatch, capsys):
    """Measurement runs that stop at stage2 read no stage image after it."""

    options, ran = _chain_writing(tmp_path, monkeypatch, {1: b"compiler", 2: b"compiler"})
    options.stage_limit = 2
    monkeypatch.setattr(bootstrap, "compare_files", pytest.fail)
    assert bootstrap.run_chain(options) == 0
    assert ran == [1, 2]
    assert "PCC_BOOTSTRAP_STAGE_IDENTITY" not in capsys.readouterr().out
