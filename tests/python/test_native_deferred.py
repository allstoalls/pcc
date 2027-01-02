import os
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python import native_deferred as driver


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"


def _codegen_manifest(tmp_path, index, count):
    from pcc.frontends.python.pipeline_frontend_workers import write_worker_manifest

    sources = []
    names = []
    for item in range(count):
        source = tmp_path / ("source" + str(item) + ".py")
        source.write_text("value = " + str(item) + "\n")
        (tmp_path / ("module_" + str(item) + ".json")).write_text("{}\n")
        sources.append(str(source))
        names.append("module" + str(item))
    manifest = tmp_path / ("worker" + str(index))
    result = tmp_path / ("result" + str(index))
    write_worker_manifest(
        str(manifest), str(result), str(tmp_path), "", str(tmp_path),
        sources, names, [index], entry_module=names[0], sibling_inits=[],
        ir_scaffold_mode="on", verbose=False,
    )
    return manifest, result


@pytest.mark.parametrize("stdlib", [True, False])
def test_deferred_codegen_preserves_late_extension_imports(tmp_path, monkeypatch, stdlib):
    from pcc.frontends.python import pipeline, pipeline_frontend_workers, pipeline_targets

    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "arm64-apple-darwin")
    monkeypatch.delenv("PCC_MACHO_SEMANTIC_LAYOUT", raising=False)
    # The process also inherits the v1 link plan path. Only the codegen
    # continuation has a module table from which it can recover the loader.
    monkeypatch.setenv("PCC_DEFER_SELF_LINK_PLAN", str(tmp_path / "unused.plan"))
    loader = pipeline._locate_native_stdlib_module_source("_imp")
    assert loader
    if not stdlib:
        loader = tmp_path / "_imp.py"
        loader.write_text("value = 1\n")
    worker = str(tmp_path / "worker")
    pipeline_frontend_workers.write_worker_manifest(
        worker, str(tmp_path / "result"), str(tmp_path), "", str(tmp_path),
        [str(tmp_path / "main.py"), str(loader)], ["main", "_imp"], [0],
        entry_module="main", sibling_inits=[], ir_scaffold_mode="on", verbose=False,
    )
    output = tmp_path / "output"
    calls = []

    def verified_link(cmd, asm, out, archive, extras, verbose, **kwargs):
        assert kwargs["needs_native_extension_exports"]
        calls.append(("verified", out, archive, kwargs["pcc_internal_input_manifest"]))
        output.write_bytes(b"executable")
        output.chmod(0o755)

    def plain_link(out, manifest, archive, extras):
        calls.append(("plain", out, archive, manifest))

    monkeypatch.setattr(pipeline, "_run_self_link_command", verified_link)
    monkeypatch.setattr(driver, "_link", plain_link)
    driver._link_codegen(str(output), "objects", "runtime.a", worker)
    assert calls == [("verified" if stdlib else "plain", str(output), "runtime.a", "objects")]

    if stdlib:
        def reject(*args, **kwargs):
            raise pipeline.PyPipelineError("invalid C-API inventory")

        monkeypatch.setattr(pipeline, "_run_self_link_command", reject)
        with pytest.raises(pipeline.PyPipelineError, match="invalid C-API inventory"):
            driver._link_codegen(str(output), "objects", "runtime.a", worker)
        assert len(calls) == 1


def test_native_entry_rejects_host_python():
    with pytest.raises(RuntimeError, match="host Python is not supported"):
        driver.main()


def test_cli_dispatch_checks_native_owner_and_forwards_plan(monkeypatch, capsys):
    from types import SimpleNamespace
    from pcc.driver import cli_bootstrap as cli

    calls = []
    monkeypatch.setattr(driver, "run", calls.append)
    assert cli.bootstrap_cli_main(["--pcc-native-deferred-worker", "--check"]) == 2
    assert "requires pcc1" in capsys.readouterr().err
    monkeypatch.setattr(cli, "sys", SimpleNamespace(
        implementation=SimpleNamespace(name="pcc"),
    ))
    assert cli.bootstrap_cli_main(["--pcc-native-deferred-worker", "--check"]) == 0
    assert calls == []
    assert cli.bootstrap_cli_main(["--pcc-native-deferred-worker", "/plan with spaces"]) == 0
    assert calls == ["/plan with spaces"]


def test_wrapper_rejects_old_compiler_before_starting_compile(tmp_path):
    touched = tmp_path / "started"
    script = SCRIPTS / "run_pcc_native_deferred.py"
    # ``sys.executable`` answers ``--pcc-native-deferred-worker --check`` with
    # exit 2 ("Unknown option"), which is exactly an old compiler that cannot
    # run the continuation.
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            sys.executable,
            "codegen",
            "link",
            "--",
            sys.executable,
            "-c",
            f"open({str(touched)!r}, 'w').close()",
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 2
    assert "host Python fallback is forbidden" in result.stderr
    assert not touched.exists()


@pytest.mark.parametrize(
    "returncode,detail",
    [
        (2, "returncode=2"),
        (1, "returncode=1"),
        (134, "returncode=134"),
        (-6, "returncode=-6 signal=6"),
        (-11, "returncode=-11 signal=11"),
        (3221225477, "returncode=3221225477"),
    ],
)
def test_wrapper_reports_failed_check_without_guessing_capability(
    monkeypatch, capsys, returncode, detail,
):
    from scripts import run_pcc_native_deferred as wrapper

    compiler = "private compiler path"
    calls = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(
            command, returncode, stdout="private stdout", stderr="private stderr",
        )

    def forbidden(*args):
        pytest.fail("a failed check must stop before plan lookup or continuation")

    monkeypatch.setattr(wrapper.subprocess, "run", fake_run)
    monkeypatch.setattr(wrapper, "_plan_to_resume", forbidden)
    monkeypatch.setattr(wrapper.os, "execv", forbidden)
    assert wrapper.main([compiler, "codegen", "link", "--", "coordinator"]) == 2
    assert calls == [
        ([compiler, "--pcc-native-deferred-worker", "--check"], {"check": False}),
    ]
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        f"native deferred capability check failed ({detail}); "
        "host Python fallback is forbidden\n"
    )


@pytest.mark.parametrize("returncode", [0, 23, -15])
def test_wrapper_preserves_coordinator_status_after_successful_check(
    monkeypatch, capsys, returncode,
):
    from scripts import run_pcc_native_deferred as wrapper

    calls = []
    plans = []

    def fake_run(command, **kwargs):
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, 0 if len(calls) == 1 else returncode)

    def no_plan(*paths):
        plans.append(paths)
        return ""

    monkeypatch.setattr(wrapper.subprocess, "run", fake_run)
    monkeypatch.setattr(wrapper, "_plan_to_resume", no_plan)
    assert wrapper.main(["compiler", "codegen", "link", "--", "coordinator"]) == returncode
    assert calls == [
        (["compiler", "--pcc-native-deferred-worker", "--check"], {"check": False}),
        (["coordinator"], {"check": False}),
    ]
    assert plans == ([("codegen", "link")] if returncode == 0 else [])
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("platform", ["linux"])
def test_wrapper_preserves_same_compiler_continuation_after_successful_check(
    tmp_path, monkeypatch, capsys, platform,
):
    from scripts import run_pcc_native_deferred as wrapper

    codegen = tmp_path / "codegen plan"
    link = tmp_path / "link plan"
    codegen.write_text("unchanged codegen plan")
    link.write_text("unchanged link plan")
    resumed = []

    class ContinuationReached(Exception):
        pass

    def fake_execv(executable, arguments):
        resumed.append((executable, arguments))
        raise ContinuationReached

    monkeypatch.setattr(
        wrapper.subprocess, "run",
        lambda command, **kwargs: subprocess.CompletedProcess(command, 0),
    )
    monkeypatch.setattr(wrapper.sys, "platform", platform)
    monkeypatch.setattr(wrapper.os, "execv", fake_execv)
    with pytest.raises(ContinuationReached):
        wrapper.main(["compiler", str(codegen), str(link), "--", "coordinator"])
    assert resumed == [
        ("compiler", ["compiler", "--pcc-native-deferred-worker", str(codegen)]),
    ]
    assert codegen.read_text() == "unchanged codegen plan"
    assert link.read_text() == "unchanged link plan"
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("phase", ["codegen", "link"])
@pytest.mark.parametrize("status", [0, 23, -15])
@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_wrapper_waits_for_same_compiler_and_retains_status(
    tmp_path, monkeypatch, phase, status, platform,
):
    from scripts import run_pcc_native_deferred as wrapper

    compiler = "private compiler path"
    codegen, link = tmp_path / "codegen plan", tmp_path / "link plan"
    if phase == "codegen":
        codegen.write_text("unchanged")
    link.write_text("unchanged")
    plan = codegen if phase == "codegen" else link
    calls = []

    def run(command, **kwargs):
        assert os.environ["PCC_STAGE2_LINK_PHASE_TIMING"] == "1"
        assert "env" not in kwargs  # The selected deferred process inherits the switch.
        calls.append((command, kwargs))
        return subprocess.CompletedProcess(command, status if len(calls) == 3 else 0)

    monkeypatch.setenv("PCC_STAGE2_LINK_PHASE_TIMING", "1")
    monkeypatch.setattr(wrapper.sys, "platform", platform)
    monkeypatch.setattr(wrapper.os, "execv", lambda *_: pytest.fail("exec discards waited CPU"))
    monkeypatch.setattr(wrapper.subprocess, "run", run)
    args = [compiler, str(codegen), str(link), "--", compiler, "source with spaces"]
    assert wrapper.main(args) == status
    assert calls == [
        ([compiler, "--pcc-native-deferred-worker", "--check"], {"check": False}),
        ([compiler, "source with spaces"], {"check": False}),
        ([compiler, "--pcc-native-deferred-worker", str(plan)], {"check": False}),
    ]


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
@pytest.mark.parametrize("failure", ["", "coordinator", "continuation"], ids=["cpu", "coordinator", "continuation"])
def test_deferred_command_accounts_for_reaped_cpu_and_preserves_signals(tmp_path, failure):
    """Exercise the launcher's OS accounting with a test process, without building a compiler."""
    import signal
    from scripts import bootstrap

    tool = tmp_path / "test driver"
    plan = tmp_path / "codegen plan"
    plan.write_text("fixture")
    tool.write_text(
        f"#!{sys.executable}\n"
        "import os, signal, sys, time\n"
        "if sys.argv[1] == '--pcc-native-deferred-worker':\n"
        "    if sys.argv[2] == '--check': sys.exit(0)\n"
        f"    assert sys.argv[2] == {str(plan)!r}\n"
        "    role = 'continuation'\n"
        "else:\n"
        "    role = 'coordinator'\n"
        "print(role, os.getpgrp(), flush=True)\n"
        f"if role == {failure!r}: os.kill(os.getpid(), signal.SIGTERM)\n"
        f"if role == 'coordinator' and not {failure!r}:\n"
        "    start = time.process_time()\n"
        "    while time.process_time() - start < 0.25: pass\n"
    )
    tool.chmod(0o700)
    before = bootstrap._children_cpu_split()
    result = subprocess.run(
        [sys.executable, str(SCRIPTS / "run_pcc_native_deferred.py"), str(tool),
         str(plan), "", "--", str(tool), "compile"],
        capture_output=True, text=True, timeout=15,
    )
    after = bootstrap._children_cpu_split()
    assert result.returncode == (-signal.SIGTERM if failure else 0), result.stderr
    assert not result.stderr
    group = os.getpgrp()
    expected = [f"coordinator {group}"]
    if failure != "coordinator":
        expected.append(f"continuation {group}")
    assert result.stdout.splitlines() == expected
    if not failure:
        assert sum(after) - sum(before) >= 0.24


def test_bootstrap_rejects_missing_deferred_runtime_before_compilation(tmp_path):
    environment = dict(
        os.environ,
        PCC_RUNTIME_ARCHIVE=str(tmp_path / "absent-runtime.a"),
        PCC_PY_FRONTEND_IR_CACHE_IDENTITY="test",
        PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY="test",
        PCC_BOOTSTRAP_DEFER_FRONTEND_CODEGEN="1",
        PCC_BOOTSTRAP_DEFER_SELF_LINK="1",
    )
    environment.pop("LC_ALL", None)
    script = SCRIPTS / "bootstrap.py"
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--backend",
            "self",
            "--from-stage",
            "2",
            "--stage",
            "2",
            "--out-dir",
            str(tmp_path / "out"),
        ],
        env=environment,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 2
    assert "requires a runtime archive before compilation" in result.stderr
    assert not (tmp_path / "out" / "pcc2").exists()


def test_stage_continuation_inherits_effective_stage_environment(tmp_path, monkeypatch):
    """The deferred continuation sees the coordinator's effective settings.

    The shell version of this test sliced ``run_stage()`` out of
    ``bootstrap.sh``; the driver exposes the same contract as a function, so
    this drives it directly and inspects the environment handed to the
    wrapper process.
    """

    from scripts import bootstrap

    runtime = tmp_path / "runtime.a"
    runtime.touch()
    options = bootstrap.validate_settings(
        bootstrap.Options(
            {
                "PCC_BOOTSTRAP_OUT_DIR": str(tmp_path / "out"),
                "PCC_BOOTSTRAP_PYTHON_IR_PASSES": "off",
                "PCC_PYTHON_IR_PASSES": "default",
                "PCC_BOOTSTRAP_SELF_BACKEND_JOBS": "2",
                "PCC_SELF_BACKEND_JOBS": "1",
                "PCC_RUNTIME_ARCHIVE": str(runtime),
                "PCC_BOOTSTRAP_EXTERNAL_MEMORY_GUARD": "1",
                # Supply the required cap to this no-spawn environment model.
                "PCC_WORKER_TREE_BUDGET_BYTES": str(1024**3),
            }
        )
    )
    options.out_dir.mkdir(parents=True, exist_ok=True)
    captured: dict[str, object] = {}

    def fake_guarded(target, opts, stage, environment):
        captured["target"] = list(target)
        captured["environment"] = dict(environment)
        return 127, None

    monkeypatch.setattr(bootstrap, "_run_guarded", fake_guarded)
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap.run_stage(2, options.stage_output(2), ["compiler"], options)

    environment = captured["environment"]
    assert environment["PCC_PYTHON_IR_PASSES"] == "off"
    assert environment["PCC_SELF_BACKEND_JOBS"] == "2"
    assert environment["PCC_RUNTIME_ARCHIVE"] == str(runtime)
    assert environment["PCC_DIRECT_INDEXED_KERNEL_CAPTURE"] == "1"
    assert environment["PCC_DIRECT_INDEXED_KERNEL_EMIT"] == "1"
    target = captured["target"]
    assert target[0] == sys.executable
    assert str(target[1]).endswith("run_pcc_native_deferred.py")


@pytest.mark.parametrize("auto_pco", [False, True])
@pytest.mark.parametrize("budgeted", [False, True])
def test_native_codegen_orders_results_and_rejects_stale_artifacts(
    tmp_path, monkeypatch, auto_pco, budgeted,
):
    manifests = []
    for index in (1, 0):
        manifest, result = _codegen_manifest(tmp_path, index, 2)
        result.write_text("stale result")
        stem = str(tmp_path / ("module_" + str(index) + ".direct"))
        Path(stem + ".pco").write_bytes(b"stale pco")
        Path(stem + ".pidx").write_bytes(b"stale sidecar")
        manifests.append(str(manifest))
    runtime = tmp_path / "runtime.a"
    runtime.write_bytes(b"archive")
    plan = [
        "pcc.frontend-codegen-plan.v2", "/native/pcc1", str(tmp_path / "output"),
        str(runtime), str(tmp_path / "profile"), str(tmp_path / "inputs"),
        str(tmp_path), "2", "1", "2", "2", "pidx-pco-v1",
    ] + manifests
    calls = []

    def run_one(command):
        import shlex
        arguments = shlex.split(command)
        if "--pcc-python-multi-codegen-worker" in arguments:
            path = arguments[-1]
            index = int(Path(path).read_text().splitlines()[-1])
            result = tmp_path / ("result" + str(index))
            assert not result.exists()
            sidecar = tmp_path / ("module_" + str(index) + ".direct.pidx")
            assert not sidecar.exists()
            sidecar.write_bytes(b"sidecar")
            result.write_text("OK\t" + str(index) + "\tmodule\t0\t0\t0\tunused\tPIDX\t" + str(sidecar) + "\n")
        else:
            assert Path(arguments[-3]).read_bytes() == b"sidecar"
            packed = Path(arguments[-2])
            assert not packed.exists()
            packed.write_bytes(b"packed")

    def run_commands(commands, width):
        calls.append((len(commands), width))
        for command in commands:
            run_one(command)

    def run_resource(commands, tasks, width, budget, *, trace_path):
        calls.append(("resource", len(commands), width))
        assert budget == 6 * 1073741824
        assert trace_path == manifests[0] + ".chained-admission.tsv"
        assert len(tasks) == 4
        assert [task["depends_on"] for task in tasks[2:]] == [0, 1]
        for command in commands:
            run_one(command)

    def old_pool(*args, **kwargs):
        pytest.fail("budgeted execution must use the resource-admission pool")

    linked = []
    monkeypatch.setattr(driver, "_native_worker", lambda _path: None)
    from pcc.frontends.python import deferred_frontend_schedule
    monkeypatch.setattr(deferred_frontend_schedule, "run_worker_processes", run_commands)
    monkeypatch.setattr(deferred_frontend_schedule, "run_resource_worker_processes", run_resource)
    monkeypatch.setattr(deferred_frontend_schedule, "run_chained_worker_processes", old_pool)
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "auto" if auto_pco else "2")
    # Model both policies at the process boundary; these pools do not spawn.
    monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", str(6 * 1073741824) if budgeted else "0")
    monkeypatch.setattr(deferred_frontend_schedule, "parallel_cpu_budget", lambda: 12)
    # Memory admission reads this process's RSS; ordering is the contract here.
    monkeypatch.setattr(deferred_frontend_schedule, "compiled_native_auto_jobs", lambda jobs: jobs)
    monkeypatch.setattr(driver, "_link", lambda *args: linked.append(args))
    driver._codegen(plan)
    assert calls == (
        [("resource", 4, 12 if auto_pco else 2)] if budgeted
        else [(1, 1), (1, 2), (1, 1), (1, 2)]
    )
    assert Path(linked[0][1]).read_text().splitlines()[2:] == [
        "PCO\t" + str(tmp_path / "module_0.direct.pco"),
        "PCO\t" + str(tmp_path / "module_1.direct.pco"),
    ]


@pytest.mark.parametrize("budgeted", [False, True])
def test_native_codegen_rejects_a_sidecar_other_than_the_scheduled_one(
    tmp_path, monkeypatch, budgeted,
):
    manifest, result = _codegen_manifest(tmp_path, 0, 1)
    runtime = tmp_path / "runtime.a"
    runtime.write_bytes(b"archive")
    plan = [
        "pcc.frontend-codegen-plan.v2", "/native/pcc1", str(tmp_path / "output"),
        str(runtime), str(tmp_path / "profile"), str(tmp_path / "inputs"),
        str(tmp_path), "1", "0", "1", "1", "pidx-pco-v1", str(manifest),
    ]

    def run_commands(commands, _width):
        import shlex
        for command in commands:
            arguments = shlex.split(command)
            if "--pcc-python-multi-codegen-worker" in arguments:
                other = tmp_path / "elsewhere.pidx"
                other.write_bytes(b"sidecar")
                result.write_text("OK\t0\tmodule\t0\t0\t0\tunused\tPIDX\t" + str(other) + "\n")
                (tmp_path / "module_0.direct.pidx").write_bytes(b"sidecar")
            else:
                Path(arguments[-2]).write_bytes(b"packed")

    monkeypatch.setattr(driver, "_native_worker", lambda _path: None)
    from pcc.frontends.python import deferred_frontend_schedule
    monkeypatch.setattr(deferred_frontend_schedule, "run_worker_processes", run_commands)
    monkeypatch.setattr(
        deferred_frontend_schedule, "run_resource_worker_processes",
        lambda commands, tasks, width, budget, *, trace_path: run_commands(commands, width),
    )
    monkeypatch.setenv("PCC_WORKER_TREE_BUDGET_BYTES", str(1024**3) if budgeted else "0")
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "1")
    monkeypatch.setattr(driver, "_link", lambda *args: None)
    with pytest.raises(ValueError, match="not the scheduled PCO input"):
        driver._codegen(plan)


def test_native_codegen_refuses_script_worker(tmp_path):
    worker = tmp_path / "python launcher"
    worker.write_text("#!/usr/bin/python3\n")
    worker.chmod(0o755)
    with pytest.raises(ValueError, match="must be a native executable"):
        driver._native_worker(str(worker))


def test_native_unsupported_link_surface_never_resolves_host_python(monkeypatch):
    from types import SimpleNamespace
    from pcc.frontends.python import pipeline_self_backend_link as linker

    monkeypatch.setattr(linker, "sys", SimpleNamespace(
        platform="linux", implementation=SimpleNamespace(name="pcc"),
    ))
    def forbidden():
        pytest.fail("native compiler requested host Python")

    # Plain internal inputs link in process; semantic layout is a surface the
    # in-process owner does not cover, so it reaches the native refusal.
    with pytest.raises(linker.SelfBackendLinkError, match="host Python fallback is forbidden"):
        linker.run_link_command(
            [], "input.s", "out", None, (), False,
            semantic_layout_policy="policy.json",
            target_triple="arm64-apple-darwin23.6.0",
            resolve_self_link_mode=lambda **_kwargs: "pcc",
            validate_pcc_self_link_surface=lambda **kwargs: None,
            repo_root_for_link=forbidden, host_python_command=forbidden,
            build_pcc_link_command=None, log=None, join_strings=None,
        )


def _exit_42_object():
    """The host's packed object of a program that only exits with status 42."""
    from pcc.frontends.python.pipeline_targets import host_target_triple

    if sys.platform == "darwin":
        from pcc.backend.arm64_asm_driver import assemble_file
        from pcc.backend.native_object import NativeObject, encode_native_object

        sections, undefined = assemble_file(
            ".section __TEXT,__text,regular,pure_instructions\n"
            ".globl _main\n.p2align 2\n_main:\n movz w0, #42\n ret\n"
        )
        return encode_native_object(NativeObject.from_sections(sections, undefined=undefined))

    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.ir import ir

    # ELF and COFF compilers pass their object files under the same tag.
    target = host_target_triple()
    module = ir.Module(name="exit_42")
    module.triple = target
    word = ir.IntType(64)
    windows = sys.platform == "win32"
    entry = ir.Function(
        module,
        ir.FunctionType(ir.IntType(32), []) if windows
        else ir.FunctionType(ir.VoidType(), [ir.IntType(8).as_pointer()]),
        name="pcc_windows_start" if windows else "_start",
    )
    builder = ir.IRBuilder(entry.append_basic_block("entry"))
    if windows:
        builder.ret(ir.Constant(ir.IntType(32), 42))
    else:
        exit_number = 93 if target.startswith("aarch64") else 60
        zero = ir.Constant(word, 0)
        builder.syscall6(ir.Constant(word, exit_number), ir.Constant(word, 42), zero, zero, zero, zero, zero)
        builder.unreachable()
    return emit_owned_object(str(module), target)


@pytest.mark.integration
def test_native_deferred_link_plan_executes_under_all_collectors(
    tmp_path, compiler_program_compiler, pcc_runtime_archive,
):
    helper = tmp_path / "native-deferred"
    # Compile the unchanged entry from the compiler package root. Running
    # it as a script in frontends/python puts that directory's types.py
    # ahead of the standard library, unlike the compiler's own entry.
    compiler_program_compiler(
        str(Path(driver.__file__)), str(helper), backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    packed = tmp_path / "main.pco"
    packed.write_bytes(_exit_42_object())
    inputs = tmp_path / "inputs"
    inputs.write_text("pcc.macho-internal-inputs.v1\n1\nPCO\t" + str(packed) + "\n")
    output = tmp_path / ("out" + "0")
    plan = tmp_path / ("plan" + "0")
    plan.write_text("\n".join([
        "pcc.deferred-self-link.v1", str(output), "", str(inputs),
        str(tmp_path / "profile"), "", "0",
    ]) + "\n")
    env = dict(os.environ, PATH="/nonexistent", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    linked = subprocess.run([str(helper), str(plan)], env=env, capture_output=True, timeout=30)
    assert linked.returncode == 0, linked.stderr
    executed = subprocess.run([str(output)], env=env, capture_output=True, timeout=10)
    assert executed.returncode == 42, executed.stderr


@pytest.mark.integration
# Deferral needs the forked frontend workers and the /bin tools below.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
@pytest.mark.parametrize("layout", ["two_modules", "empty_parent", "active_parent"])
def test_pcc1_native_deferred_cli_compiles_and_executes_two_modules(
    tmp_path, native_pcc1_compiler, pcc_runtime_archive, layout,
):
    from pcc.backend.native_object import MAGIC
    from tests.python.process_timeout import run_process_group_timeout

    package = tmp_path / "two_modules"
    package.mkdir()
    # A regular package is itself an input even with an empty initializer.
    expected = {"two_modules.__main__", "two_modules"}
    add = "def add(a: int, b: int) -> int:\n    return a + b\n"
    provider = "two_modules"
    if layout == "two_modules":
        (package / "__init__.py").write_text(add)
    else:
        (package / "__init__.py").write_text("print('init')\n" if layout == "active_parent" else "")
        (package / "lib.py").write_text(add)
        provider = "two_modules.lib"
        expected.add(provider)
    source = package / "__main__.py"
    source.write_text(f"from {provider} import add\nprint(add(20, 22))\n")
    tools = tmp_path / "file-tools"
    tools.mkdir()
    for name in ("ls", "mkdir", "cp", "rm", "sh", "cat"):
        (tools / name).symlink_to("/bin/" + name)
    output = tmp_path / "native output"
    codegen = tmp_path / "codegen plan"
    link = tmp_path / "link plan"
    env = dict(os.environ, PATH=str(tools), PYTHONPATH=str(tmp_path),
               PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive),
               PCC_RUNTIME_CC="/usr/bin/false", PCC_HOST_PYTHON="/usr/bin/false",
               PCC_HOST_PCC="/usr/bin/false", PCC_PY_FRONTEND_JOBS="auto",
               PCC_SELF_BACKEND_JOBS="2", PCC_PYTHON_IR_PASSES="off",
               PCC_DIRECT_INDEXED_KERNEL_CAPTURE="1", PCC_DIRECT_INDEXED_KERNEL_EMIT="1",
               PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK="1",
               PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND="1",
               PCC_DIRECT_INDEXED_NATIVE_OBJECT="1",
               PCC_DEFER_FRONTEND_CODEGEN_PLAN=str(codegen),
               PCC_DEFER_FRONTEND_OUTPUT=str(output), PCC_DEFER_SELF_LINK_PLAN=str(link))
    # A supervised run has measured its process tree against its own budget.
    env.setdefault("PCC_WORKER_TREE_BUDGET_BYTES", "4294967296")
    env.pop("LC_ALL", None)
    script = SCRIPTS / "run_pcc_native_deferred.py"
    result = run_process_group_timeout(
        [sys.executable, str(script), str(native_pcc1_compiler), str(codegen), str(link), "--",
         str(native_pcc1_compiler), "--backend", "self", str(source), "-o", str(output)],
        env=env, timeout=120,
    )
    assert result.returncode == 0, result.stderr
    plan = codegen.read_text().splitlines()
    assert plan[0] == "pcc.frontend-codegen-plan.v2"
    inputs = Path(str(codegen) + ".internal-inputs").read_text().splitlines()
    assert inputs[:2] == ["pcc.macho-internal-inputs.v1", str(len(expected))]
    assert len(plan[12:]) == len(inputs[2:]) == len(expected)
    modules = set()
    for manifest in plan[12:]:
        worker = Path(manifest).read_text().splitlines()
        status, index, name, *_ = Path(worker[1]).read_text().split("\t")
        assert status == "OK" and index == worker[-1]
        modules.add(name)
        obj = Path(plan[6]) / f"module_{index}.direct.pco"
        assert inputs[2 + int(index)] == f"PCO\t{obj}"
        # Linux workers write the object that the linker reads.
        assert obj.read_bytes().startswith(MAGIC if sys.platform == "darwin" else b"\x7fELF")
    assert modules == expected
    executed = subprocess.run([str(output)], env=env, capture_output=True, text=True, timeout=10)
    assert executed.returncode == 0, executed.stderr
    assert executed.stdout == ("init\n42\n" if layout == "active_parent" else "42\n")


@pytest.mark.integration
def test_pcc1_native_deferred_link_entry_executes(
    tmp_path, native_pcc1_compiler,
):
    from tests.python.process_timeout import run_process_group_timeout

    packed = tmp_path / "main.pco"
    packed.write_bytes(_exit_42_object())
    inputs = tmp_path / "inputs"
    inputs.write_text("pcc.macho-internal-inputs.v1\n1\nPCO\t" + str(packed) + "\n")
    output = tmp_path / "out"
    plan = tmp_path / "link.plan"
    plan.write_text("\n".join([
        "pcc.deferred-self-link.v1", str(output), "", str(inputs),
        str(tmp_path / "profile"), "", "0",
    ]) + "\n")
    env = dict(os.environ, PATH="/nonexistent", PCC_HOST_PYTHON="/usr/bin/false", PCC_HOST_PCC="/usr/bin/false")
    linked = run_process_group_timeout(
        [str(native_pcc1_compiler), "--pcc-native-deferred-worker", str(plan)],
        env=env, timeout=30,
    )
    assert linked.returncode == 0, linked.stderr
    executed = subprocess.run([str(output)], env=env, capture_output=True, timeout=10)
    assert executed.returncode == 42, executed.stderr
