"""Owned package actions and shared host/native command semantics."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.backend import macho_spec
from pcc.driver import cli_bootstrap
from pcc.package import build_exec

# The build runs for the host.
OBJECT_MAGIC = b"\xcf\xfa\xed\xfe" if sys.platform == "darwin" else b"\x7fELF"


def _source(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (root / "answer.c").write_text("int answer(void) { return 42; }\n")
    return root


def test_owned_c_plan_never_discovers_or_invokes_host_toolchain(tmp_path, monkeypatch):
    root = _source(tmp_path)
    monkeypatch.setattr(build_exec, "toolchain_report", lambda **kw: pytest.fail("host toolchain discovery"))
    monkeypatch.setattr(build_exec.subprocess, "run", lambda *a, **k: pytest.fail("plan executed a child"))
    report = build_exec.execute_build_actions("demo", root, abi_mode="cpython-compat")
    assert report["ok"] is True
    assert report["build_ownership"] == "owned"
    assert report["host_free_build_claim"] is False  # a plan is not execution proof
    assert report["actions"][0]["command"][:3] == [sys.executable, "-m", "pcc"]
    assert "--backend=self" in report["actions"][0]["command"]
    assert report["actions"][0]["execution_owner"] == "pcc"
    assert not (root / "build").exists()


def test_owned_c_action_emits_an_object_without_external_tools(tmp_path, monkeypatch):
    from pcc.backend.elf_x86_64 import parse_relocatable

    root = _source(tmp_path)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("PCC_HOST_PYTHON", str(tmp_path / "denied-python"))
    monkeypatch.setenv("PCC_HOST_PCC", str(tmp_path / "denied-pcc"))
    report = build_exec.execute_build_actions("demo", root, execute=True, abi_mode="cpython-compat", timeout=30)
    assert report["ok"], report
    action = report["actions"][0]
    assert action["status"] == "passed"
    data = Path(action["output"]).read_bytes()
    if sys.platform == "darwin":
        assert "_answer" in {symbol["name"] for symbol in macho_spec.parse_object(data).symbols() if symbol["n_sect"]}
    else:
        obj = parse_relocatable(data)
        assert obj.machine in {62, 183}
        assert any(symbol.name == "answer" and symbol.section_index != 0 for symbol in obj.symbols)
    assert report["compiler_execution"] == "cpython-hosted"
    assert report["host_free_build_claim"] is False


def test_owned_compile_commands_preserve_paths_defines_and_outputs(tmp_path, monkeypatch):
    root = _source(tmp_path)
    include = root / "headers with spaces"
    include.mkdir()
    (include / "value.h").write_text("#define OFFSET 2\n")
    (root / "answer.c").write_text('#include "value.h"\nint answer(void) { return VALUE + OFFSET; }\n')
    (root / "compile_commands.json").write_text(json.dumps([{
        "directory": str(root), "file": "answer.c",
        "arguments": ["cc", "-I", "headers with spaces", "-DVALUE=40", "-c", "answer.c", "-o", "objects with spaces/answer.o"],
    }]))
    monkeypatch.setenv("PATH", "")
    report = build_exec.execute_build_actions("demo", root, execute=True, from_compile_commands=True, abi_mode="cpython-compat")
    assert report["ok"], report
    assert Path(report["actions"][0]["output"]) == root / "objects with spaces" / "answer.o"
    assert Path(report["actions"][0]["output"]).read_bytes().startswith(OBJECT_MAGIC)
    command = report["actions"][0]["command"]
    assert "--cpp-arg=-I" + str(include) in command
    assert "--cpp-arg=-DVALUE=40" in command


@pytest.mark.parametrize("extra, code", [
    ({"link_output": "module.so"}, "PCC-PKG-OWNED-SHARED-LINK-UNAVAILABLE"),
    ({"regenerate_cython": True}, "PCC-PKG-OWNED-CYTHON-UNAVAILABLE"),
    ({"run_f2py": True}, "PCC-PKG-OWNED-F2PY-UNAVAILABLE"),
])
def test_owned_unimplemented_boundaries_never_run_external_tools(tmp_path, monkeypatch, extra, code):
    root = _source(tmp_path)
    monkeypatch.setattr(build_exec.subprocess, "run", lambda *a, **k: pytest.fail("external fallback"))
    report = build_exec.execute_build_actions("demo", root, execute=True, abi_mode="cpython-compat", **extra)
    assert report["ok"] is False
    assert code in [row["code"] for row in report["diagnostics"]]
    assert report["host_free_build_claim"] is False
    assert not any(row["status"] == "passed" for row in report["actions"])


def test_owned_extension_rejects_unadmitted_outputs_before_compilation(tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline_targets

    root = _source(tmp_path).resolve()
    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "arm64-apple-darwin")
    monkeypatch.setattr(build_exec.subprocess, "run", lambda *a, **k: pytest.fail("unexpected child"))
    suffix = build_exec.pcc_native_extension_suffix("macosx_arm64")
    saved = root / ("old" + suffix)
    saved.write_bytes(b"input")
    for output, options in [
        (saved, {}),
        (root.parent / ("outside" + suffix), {}),
        ("../escape" + suffix, {}),
        ("other.so", {}),
        ("other" + suffix, {"libraries": ["blas"]}),
        ("other" + suffix, {"library_dirs": ["lib"]}),
    ]:
        report = build_exec.execute_build_actions("demo", root, execute=True, link_output=output, **options)
        assert not report["ok"]
        assert report["diagnostics"][0]["code"] == "PCC-PKG-OWNED-SHARED-LINK-UNAVAILABLE"
        assert not (root / "build").exists()
    assert saved.read_bytes() == b"input"


@pytest.mark.pcc_gate(platforms=("darwin",))
def test_owned_extension_reuses_verified_linker_for_fresh_objects(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.diagnostics.artifact_inspect import inspect_artifact
    from tests.integration.test_pcc1_hostless_distribution import _write_native_sdist

    _write_native_sdist(tmp_path)
    root = tmp_path / "hostless-native-1.0"
    _, output = cli_bootstrap._native_single_package_extension_target(str(root))
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    monkeypatch.setenv("PCC_SELF_LINK", "cc")
    monkeypatch.setenv("PATH", "")
    report = build_exec.execute_build_actions("hostless-native", root, execute=True, link_output=output)
    assert report["ok"], report["actions"]
    assert [row["kind"] for row in report["actions"]] == ["c_compile", "native_link"]
    compile_row, link_row = report["actions"]
    assert compile_row["output"] == link_row["command"][-1]
    assert Path(link_row["executed_command"][link_row["command"].index("--emit-shared") + 1]).name == Path(output).name
    assert report["linkage"]["native_package_claim"] is True
    assert report["linkage"]["links_libpython"] is False
    assert report["host_free_build_claim"] is False  # This invocation used host pcc0.
    assert inspect_artifact(root / output)["kind"] == "shared-library"


def test_failed_owned_compile_never_links_a_stale_object(tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline_targets

    root = _source(tmp_path).resolve()
    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "arm64-apple-darwin")
    calls = []

    def failed_compile(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 1, "", "compile error")

    monkeypatch.setattr(build_exec.subprocess, "run", failed_compile)
    output = "answer" + build_exec.pcc_native_extension_suffix("macosx_arm64")
    obj = root / "build/pcc-package/owned/answer.c.o"
    obj.parent.mkdir(parents=True)
    obj.write_bytes(b"stale")
    report = build_exec.execute_build_actions("demo", root, execute=True, link_output=output)
    assert not report["ok"] and len(calls) == 1
    assert [row["status"] for row in report["actions"]] == ["failed", "blocked"]
    assert obj.read_bytes() == b"stale"
    assert not (root / output).exists()


def test_native_entry_uses_shared_parser_without_corrupting_package_name(tmp_path, monkeypatch, capsys):
    received = []
    def execute(name, path, **kwargs):
        received.append((name, path, kwargs))
        return {"ok": True, "name": name, "jobs": kwargs["jobs"]}
    monkeypatch.setattr(build_exec, "execute_build_actions", execute)
    report = tmp_path / "report.json"
    args = ["demo", "--path", str(tmp_path), "--jobs", "2", "--timeout=7", "--build-mode", "host", "--meson-target=selected", "--report", str(report), "--json"]
    assert cli_bootstrap._run_native_package_build_exec_from_pcc1(args) == 0
    assert received[0][0] == "demo"
    assert received[0][2]["jobs"] == 2
    assert received[0][2]["timeout"] == 7
    assert received[0][2]["build_mode"] == "host"
    assert received[0][2]["meson_target"] == "selected"
    assert json.loads(report.read_text()) == json.loads(capsys.readouterr().out)


@pytest.mark.parametrize("args", [["--unknown-option"], ["--jobs"], ["--jobs=0"], ["--timeout=-1"], ["--build-mode=invalid"], ["another-name"]])
def test_native_entry_rejects_invalid_options_without_executing(tmp_path, monkeypatch, capsys, args):
    monkeypatch.setattr(build_exec, "execute_build_actions", lambda *a, **k: pytest.fail("invalid request executed"))
    assert cli_bootstrap._run_native_package_build_exec_from_pcc1(["demo", "--path", str(tmp_path), *args]) == 2
    assert "error:" in capsys.readouterr().err


def test_native_eager_selection_reaches_the_shared_executor(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(build_exec, "execute_eager_meson_extensions", lambda *a, **k: calls.append((a, k)) or {"ok": True})
    assert cli_bootstrap._run_native_package_build_exec_from_pcc1(["demo", "--path", str(tmp_path), "--eager-meson-extensions", "--build-mode=owned", "--jobs=2", "--timeout=9"]) == 0
    assert calls[0][0] == ("demo", str(tmp_path))
    assert calls[0][1]["jobs"] == 2 and calls[0][1]["timeout"] == 9
    assert calls[0][1]["build_mode"] == "owned"
    assert json.loads(capsys.readouterr().out)["ok"]


def test_owned_timeout_does_not_publish_a_stale_object(tmp_path, monkeypatch):
    root = _source(tmp_path)
    old = root / "build/pcc-package/owned/answer.c.o"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"old output")
    def timeout(command, **kwargs):
        assert kwargs["timeout"] == 1
        raise subprocess.TimeoutExpired(command, 1)
    monkeypatch.setattr(build_exec.subprocess, "run", timeout)
    report = build_exec.execute_build_actions("demo", root, execute=True, timeout=1, abi_mode="cpython-compat")
    assert not report["ok"]
    assert report["actions"][0]["status"] == "timeout"
    assert old.read_bytes() == b"old output"


def _meson_fixture(root, *, generated=False):
    build = root / "build/pcc-package/meson-build"
    build.mkdir(parents=True)
    other = root / "other.c"
    other.write_text("int other(void) { return 7; }\n")
    (root / "compile_commands.json").write_text(json.dumps([
        {"directory": str(root), "file": str(root / "answer.c"), "arguments": ["cc", "-c", str(root / "answer.c"), "-o", str(build / "answer.o")]},
        {"directory": str(root), "file": str(other), "arguments": ["cc", "-c", str(other), "-o", str(build / "other.o")]},
    ]))
    (build / "build.ninja").write_text(
        "build answer.o: c_COMPILER " + str(root / "answer.c") + (" | generated.h" if generated else "") + "\n"
        "build other.o: c_COMPILER " + str(other) + "\n"
        "build chosen: phony answer.o\n"
        + ("build generated.h: CUSTOM_COMMAND generator.py\n" if generated else "")
    )
    return build


def test_owned_meson_target_replays_only_selected_c_source_without_ninja(tmp_path, monkeypatch):
    root = _source(tmp_path)
    build = _meson_fixture(root)
    monkeypatch.setenv("PATH", "")
    report = build_exec.execute_build_actions("demo", root, execute=True, from_compile_commands=True, meson_target="chosen", abi_mode="cpython-compat")
    assert report["ok"], report
    assert len(report["actions"]) == 1
    assert report["actions"][0]["source"] == str(root / "answer.c")
    output = Path(report["actions"][0]["output"])
    assert output.read_bytes().startswith(OBJECT_MAGIC)
    assert output.parent.name == "owned-target"
    assert not (build / "other.o").exists()
    assert not (build / "answer.o").exists()


def test_owned_meson_generated_dependency_is_explicit_and_never_runs_ninja(tmp_path, monkeypatch):
    root = _source(tmp_path)
    _meson_fixture(root, generated=True)
    monkeypatch.setattr(build_exec.subprocess, "run", lambda *a, **k: pytest.fail("generated command fallback"))
    report = build_exec.execute_build_actions("demo", root, execute=True, from_compile_commands=True, meson_target="chosen", abi_mode="cpython-compat")
    assert not report["ok"]
    assert "PCC-PKG-OWNED-GENERATED-COMMAND-UNAVAILABLE" in [row["code"] for row in report["diagnostics"]]
    assert report["host_free_build_claim"] is False


def _direct_c_extension(tmp_path):
    from tests.integration.test_pcc1_hostless_distribution import _write_native_sdist

    _write_native_sdist(tmp_path)
    root = (tmp_path / "hostless-native-1.0").resolve()
    (root / "hostless_native/__init__.py").write_text("from . import _native\n")
    build = root / "build/pcc-package/meson-build"
    info = build / "meson-info"
    info.mkdir(parents=True)
    target = "hostless_native/_native.cpython-315-darwin.so"
    obj = target + ".p/_native.c.o"
    source = "../../../hostless_native/_native.c"
    (info / "intro-targets.json").write_text(json.dumps([
        {"name": "_native", "type": "shared module", "filename": [str(build / target)]},
    ]))
    (build / "compile_commands.json").write_text(json.dumps([
        {"directory": str(build), "file": source, "arguments": ["cc", "-DTEST=1", "-o", obj, "-c", source]},
    ]))
    (build / "build.ninja").write_text(
        f"build {obj}: c_COMPILER {source}\n ARGS = -DTEST=1\n"
        f"build {target}: c_LINKER {obj}\n"
    )
    return root, build, target, obj


def test_eager_meson_c_target_plans_a_fresh_owned_link(tmp_path, monkeypatch):
    from pcc.frontends.python import pipeline_targets

    root, build, target, obj = _direct_c_extension(tmp_path)
    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "arm64-apple-darwin")
    monkeypatch.setattr(build_exec, "current_platform_tag", lambda: "macosx_arm64")
    monkeypatch.setattr(build_exec.subprocess, "run", lambda *a, **kw: pytest.fail("plan ran a command"))
    eager = build_exec.execute_eager_meson_extensions("hostless-native", root)
    assert eager["ok"] and not eager["host_free_build_claim"]
    selected, = eager["targets"]
    assert selected["target"] == target and selected["action_count"] == 2
    report = build_exec.execute_build_actions("hostless-native", root, meson_target=target,
                                             from_compile_commands=True, link_output=selected["output"])
    compile_row, link = report["actions"]
    assert report["ok"] and [compile_row["kind"], link["kind"]] == ["c_compile", "native_link"]
    assert "--target=arm64-apple-darwin" in compile_row["command"]
    assert "--cpp-arg=-DTEST=1" in compile_row["command"]
    assert link["command"][-1] == compile_row["output"] != str(build / obj)
    assert link["output"] == str(build / "hostless_native" / ("_native" + build_exec.pcc_native_extension_suffix("macosx_arm64")))
    assert not Path(link["output"]).exists()


@pytest.mark.parametrize("case", [
    "foreign-obj", "archive", "link-flag", "other-rule", "implicit", "generated", "unrecorded-args",
    "duplicate", "output-mismatch", "wrong-target", "wrong-name", "wrong-directory",
])
def test_unproved_meson_links_stop_before_compilation(tmp_path, monkeypatch, case):
    from pcc.frontends.python import pipeline_targets

    root, build, target, obj = _direct_c_extension(tmp_path)
    monkeypatch.setattr(pipeline_targets, "host_target_triple", lambda: "arm64-apple-darwin")
    monkeypatch.setattr(build_exec.subprocess, "run", lambda *a, **kw: pytest.fail("unexpected compiler"))
    path = build / "build.ninja"
    graph = path.read_text()
    output = build / "hostless_native" / ("_native" + build_exec.pcc_native_extension_suffix("macosx_arm64"))
    if case == "foreign-obj":
        graph = graph.rstrip() + " prebuilt.o\n"
    elif case == "archive":
        graph = graph.rstrip() + " libdep.a\n"
    elif case == "link-flag":
        graph += " LINK_ARGS = -lmissing\n"
    elif case == "other-rule":
        graph = graph.replace("c_LINKER", "cpp_LINKER")
    elif case == "implicit":
        graph = graph.replace("c_LINKER ", "c_LINKER | ")
    elif case == "generated":
        graph = graph.replace("\n ARGS =", " | generated.h\n ARGS =")
        graph += "build generated.h: CUSTOM_COMMAND generate.py\n"
    elif case == "unrecorded-args":
        graph = graph.replace("-DTEST=1", "-DTEST=2")
    elif case == "duplicate":
        graph += f"build {target}: c_LINKER {obj}\n"
    elif case == "output-mismatch":
        db = build / "compile_commands.json"
        db.write_text(db.read_text().replace(obj, "other.o"))
    elif case == "wrong-target":
        target = "elsewhere/" + Path(target).name
    elif case == "wrong-name":
        output = output.with_name(output.name.replace("_native.", "_other."))
    elif case == "wrong-directory":
        output = build / output.name
    path.write_text(graph)
    report = build_exec.execute_build_actions("hostless-native", root, execute=True, meson_target=target,
                                             from_compile_commands=True, link_output=output)
    assert not report["ok"] and not report["host_free_build_claim"]
    codes = [row["code"] for row in report["diagnostics"]]
    assert "PCC-PKG-OWNED-SHARED-LINK-UNAVAILABLE" in codes
    if case == "generated":
        assert "PCC-PKG-OWNED-GENERATED-COMMAND-UNAVAILABLE" in codes
    assert not output.exists() and not (build.parent / "owned-target").exists()


@pytest.mark.pcc_gate(platforms=("darwin",))
def test_eager_meson_c_target_links_a_native_extension(tmp_path, monkeypatch, pcc_runtime_archive):
    root, build, _target, obj = _direct_c_extension(tmp_path)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    report = build_exec.execute_eager_meson_extensions("hostless-native", root, execute=True)
    assert report["ok"], report
    row, = report["targets"]
    assert row["action_count"] == 2 and Path(row["output"]).is_file()
    assert row["linkage"]["native_package_claim"] and not row["linkage"]["links_libpython"]
    assert not (build / obj).exists()
    assert not report["host_free_build_claim"]  # host pcc0 drove these actions


def test_native_wrapper_returns_same_owned_plan_as_shared_api(tmp_path):
    root = _source(tmp_path)
    shared = build_exec.execute_build_actions("demo", root, abi_mode="cpython-compat")
    native = json.loads(cli_bootstrap._native_build_exec_json("demo", str(root), [], [], [], False, False, False, None, [], "cpython-compat", False, False, False, False))
    assert native == shared


def _macho_program(answer):
    from pcc.backend import macho_exec
    from pcc.backend.arm64_asm_driver import assemble_file
    from pcc.backend.native_object import NativeObject
    sections, undefined = assemble_file(
        ".section __TEXT,__text,regular,pure_instructions\n.globl _main\n.p2align 2\n_main:\n  b _answer\n")
    return macho_exec.link_executable([NativeObject.from_sections(sections, undefined=undefined), answer])


def test_owned_object_executes_its_actual_c_function(tmp_path, monkeypatch):
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.owned_elf_link import assemble

    root = _source(tmp_path)
    monkeypatch.setenv("PATH", "")
    report = build_exec.execute_build_actions("demo", root, execute=True, abi_mode="cpython-compat")
    assert report["ok"], report
    data = Path(report["actions"][0]["output"]).read_bytes()
    obj = None if sys.platform == "darwin" else parse_relocatable(data)
    if obj is None:
        target = ""
    elif obj.machine == 62:
        target = "x86_64-unknown-linux-gnu"
        assembly = ".intel_syntax noprefix\n.text\n.globl _start\n_start:\n  call answer\n  mov rdi, rax\n  mov eax, 60\n  syscall\n"
    else:
        target = "aarch64-unknown-linux-gnu"
        assembly = ".text\n.globl _start\n_start:\n  bl answer\n  mov x8, #93\n  svc #0\n"
    image = (link_static_executable([assemble(assembly, target), obj], entry="_start")
             if target else _macho_program(data))
    executable = tmp_path / "answer"
    executable.write_bytes(image)
    executable.chmod(0o755)
    result = subprocess.run([str(executable)], timeout=10, capture_output=True)
    assert result.returncode == 42, result.stderr


def test_owned_compile_command_structured_argv_and_joined_output_are_authoritative(tmp_path):
    root = _source(tmp_path)
    (root / "compile_commands.json").write_text(json.dumps([{
        "directory": str(root), "file": "answer.c",
        "command": "untrusted-tool --different-command",
        "arguments": ["cc", "-c", "answer.c", "-oobjects with spaces/answer.o"],
    }]))
    report = build_exec.execute_build_actions("demo", root, from_compile_commands=True, abi_mode="cpython-compat")
    assert report["ok"]
    assert report["actions"][0]["output"] == str(root / "objects with spaces/answer.o")
    assert "untrusted-tool" not in report["actions"][0]["command"]


def test_owned_capi_projection_removes_recorded_cpython_includes(tmp_path):
    root = _source(tmp_path)
    (root / "compile_commands.json").write_text(json.dumps([{
        "directory": str(root), "file": "answer.c",
        "arguments": ["cc", "-I/usr/include/python3.15", "-c", "answer.c", "-o", "answer.o"],
    }]))
    report = build_exec.execute_build_actions("demo", root, from_compile_commands=True)
    assert report["ok"], report
    command = report["actions"][0]["command"]
    assert not any("python3.15" in token for token in command[3:])
    assert any("pcc-capi-include" in token for token in command)
    assert not (root / "build").exists()


def test_shared_build_exec_help_does_not_require_a_source_path(capsys):
    assert cli_bootstrap._run_native_package_build_exec_from_pcc1(["--help"]) == 0
    output = capsys.readouterr().out
    assert "--build-mode owned|host" in output and "--jobs N" in output
