"""Executable entry for the five frontends using the functional IR."""
import os
from pathlib import Path
import subprocess

import pytest

from pcc.driver import cli_functional_link as linker
from pcc.frontends.python.pipeline_targets import host_target_triple
from pcc.ir.functional import Int, Primitive, Program, Text, compile_program


DARWIN = "arm64-apple-darwin"
LINUX = "x86_64-unknown-linux-gnu"


def _program(target, status):
    steps = [
        (None, Primitive("write", (Primitive("arguments", ()),))),
        (None, Primitive("write_error", (Text(b"on stderr\n"),))),
    ]
    if status:
        steps.append((None, Primitive("exit", (Int(status),))))
    return compile_program(Program(tuple(steps)), target)


@pytest.mark.parametrize("target", (DARWIN, LINUX))
def test_startup_and_program_reach_the_owned_linker_in_one_object(target, tmp_path, monkeypatch):
    """Read the actual emitted objects. The final link is checked separately."""
    from pcc.backend import macho_exec, owned_elf_link, owned_object_emit

    archive = tmp_path / "runtime.a"
    archive.write_bytes(b"checked runtime")
    monkeypatch.setattr(linker, "_runtime", lambda triple: str(archive) if triple == target else None)
    emitted = []
    emit = owned_object_emit.emit_owned_object

    def capture(text, triple):
        emitted.append(text)
        return emit(text, triple)

    def darwin_image(objects, *, archives, entry):
        from pcc.backend.macho_spec import N_EXT, N_TYPE, N_UNDF, parse_object
        assert entry == "_main" and archives == [archive.read_bytes()]
        program, = objects
        symbols = {s["name"]: s["n_type"] & N_TYPE for s in parse_object(program).symbols() if s["n_type"] & N_EXT}
        assert all(symbols[name] != N_UNDF for name in ("_main", "_run"))
        for name in ("_py_gc_init", "_py_gc_collect", "_pcc_rt_object_alloc", "__NSGetArgc", "__NSGetArgv"):
            assert symbols[name] == N_UNDF
        return b"Mach-O"

    def linux_image(*, target, objects, archives, entry, output):
        from pcc.backend.elf_x86_64 import parse_relocatable
        assert target == LINUX and entry == "_start" and archives == [str(archive)]
        path, = objects
        program = Path(path).read_bytes()
        symbols = {s.name: s.section_index for s in parse_relocatable(program).symbols}
        assert symbols["main"] and symbols["run"] and "_start" not in symbols
        assert all(symbols[name] == 0 for name in ("py_gc_init", "py_gc_collect", "pcc_rt_object_alloc"))
        assert b"/proc/self/cmdline" in program
        Path(output).write_bytes(b"ELF")

    monkeypatch.setattr(owned_object_emit, "emit_owned_object", capture)
    monkeypatch.setattr(macho_exec, "link_executable", darwin_image)
    monkeypatch.setattr(owned_elf_link, "link_inputs", linux_image)
    text = str(_program(target, 23))
    assert linker.link_functional_program(text, target) == (b"Mach-O" if target == DARWIN else b"ELF")
    combined, = emitted
    assert combined.startswith(text) and combined.count("call void @run(") == 1
    start = combined.index("call void @py_gc_init()")
    assert start < combined.index("call void @run(") < combined.index("call i64 @py_gc_collect()")


def test_uses_the_installed_runtime_and_host_wheel_verifier(monkeypatch, tmp_path):
    from pcc.driver import paths
    from pcc.frontends.python import owned_runtime_build, pipeline

    for name in ("PCC_SOURCE_ROOT", "PCC_REPO_ROOT", "PCC_PY_STDLIB_ROOT"):
        monkeypatch.delenv(name, raising=False)
    prefix = tmp_path / "installed"
    package = prefix / "lib" / "python3.15" / "site-packages" / "pcc"
    for path in ("__init__.py", "backend/self_backend_dispatch.py", "runtime/libpy_runtime_pcc_py.a"):
        (package / path).parent.mkdir(parents=True, exist_ok=True)
        (package / path).touch()
    monkeypatch.setattr(paths, "native_executable_paths", lambda: [str(prefix / "bin" / "pcc1")])
    monkeypatch.setattr(linker, "__file__", "/builder/pcc/driver/cli_functional_link.py")
    calls = []

    def runtime(directory, target, *, packaged_archive, wheel_matches):
        calls.append((directory, target, packaged_archive, wheel_matches))
        return packaged_archive

    monkeypatch.setattr(owned_runtime_build, "ensure_target_runtime", runtime)
    monkeypatch.setenv("PCC_RUNTIME_BUILD", "owned")
    for target in (DARWIN, LINUX):
        expected = package / "runtime" / "libpy_runtime_pcc_py.a"
        assert linker._runtime(target) == str(expected)
        verifier = pipeline._runtime_archive_wheel_stamp_matches if target == host_target_triple() else None
        assert calls.pop() == (str(expected.parent), target, str(expected), verifier)
    monkeypatch.setenv("PCC_RUNTIME_BUILD", "make")
    with pytest.raises(ValueError, match="owned runtime"):
        linker._runtime(DARWIN)
    assert not calls


def test_rejects_missing_explicit_runtime_without_provisioning(tmp_path, monkeypatch):
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(tmp_path / "missing.a"))
    monkeypatch.setenv("PCC_RUNTIME_BUILD", "owned")
    monkeypatch.delenv("PCC_RUNTIME_DIR", raising=False)
    with pytest.raises(ValueError, match="explicit runtime archive is missing"):
        linker._runtime(DARWIN)


def test_an_unsupported_target_never_requests_an_archive(monkeypatch):
    monkeypatch.setattr(linker, "_runtime", lambda target: pytest.fail("runtime requested"))
    with pytest.raises(ValueError, match="no owned functional program link"):
        linker.link_functional_program("", "riscv64-unknown-linux-gnu")


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if host_target_triple() in (DARWIN, LINUX) else "no program entry for this host")
@pytest.mark.parametrize("status", (0, 23))
def test_native_program_runs_once_with_its_own_arguments(status, tmp_path, monkeypatch, pcc_runtime_archive):
    target = host_target_triple()
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    path = tmp_path / "functional program"
    path.write_bytes(linker.link_functional_program(_program(target, status), target))
    path.chmod(0o755)
    command = [str(path), "two words", "", "世界"]
    process = subprocess.run(command, cwd=tmp_path, env={"PATH": ""}, capture_output=True, timeout=20)
    assert process.returncode == status, process.stderr
    assert process.stdout == b"".join(os.fsencode(arg) + b"\0" for arg in command)
    assert process.stderr == b"on stderr\n"
