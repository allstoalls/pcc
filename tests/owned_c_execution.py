"""Compile and execute C regressions through the public owned PCC API."""

import builtins
import os
import platform
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path
from unittest.mock import patch

import pcc
from pcc import build


def compile_and_run_owned_c(source: str, *, timeout: int = 30):
    """Keep semantic assertions independent of an external LLVM/cc toolchain."""
    with tempfile.TemporaryDirectory(prefix="pcc_owned_c_test_") as tmpdir:
        source_path = Path(tmpdir) / "program.c"
        source_path.write_text(source, encoding="utf-8")
        # Host PCC owns preprocessing, object emission and linking. Any child
        # process during build would bypass this regression's ownership proof.
        with patch(
            "subprocess.Popen",
            side_effect=AssertionError("owned C fixture invoked a build subprocess"),
        ):
            artifact = build(
                source_path,
                kind="exe",
                backend="self",
                optimize=0,
                out_dir=Path(tmpdir) / "output",
                use_compile_cache=False,
            )
        assert artifact.backend == "self"
        return subprocess.run(
            [artifact.output_path],
            capture_output=True,
            text=True,
            timeout=timeout,
        )


def compile_owned_c_with_runtime(
    source: Path, executable: Path, *, runtime_archive: Path, cpp_args=(),
):
    """Emit a C runtime control using an explicitly admitted current archive.

    Unlike the general C helper, this path never provisions a runtime. The
    caller executes the artifact separately so one build can exercise all GCs.
    """
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.runtime_fixture_provenance import _verified_test_runtime_archive

    root = Path(pcc.__file__).resolve().parents[1]
    archive, _manifest = _verified_test_runtime_archive(
        runtime_archive, runtime_root=root / "pcc/runtime",
    )
    original_import = builtins.__import__

    def checked_import(name, *args, **kwargs):
        if name == "llvmlite" or name.startswith("llvmlite."):
            raise AssertionError("owned C runtime control imported " + name)
        return original_import(name, *args, **kwargs)

    def forbidden(*args, **kwargs):
        raise AssertionError("owned C runtime control attempted an external process or runtime build")

    with (
        patch.dict(os.environ, {
            "PCC_RUNTIME_ARCHIVE": str(archive),
            "PCC_TEST_NO_NATIVE_PROVISIONING": "1",
        }),
        patch("builtins.__import__", checked_import),
        patch("subprocess.Popen", forbidden),
        patch("pcc.frontends.python.owned_runtime_build.build_runtime_archive", forbidden),
    ):
        evaluator = CEvaluator(backend="self", target_triple=host_target_triple())
        units = evaluator.compile_translation_units(
            [TranslationUnit(str(source), str(source), source.read_text())],
            use_system_cpp=False, use_compile_cache=False,
            include_dirs=[str(root / "pcc/runtime/include"), str(root / "utils/fake_libc_include")],
            cpp_args=list(cpp_args),
        )
        # ELF/PE executables always link the target runtime; a Mach-O C
        # executable links only libSystem unless the archive is named.
        link_args = [] if any(
            name in evaluator.target_triple for name in ("linux", "windows")
        ) else [str(archive)]
        evaluator.emit_executable(units, str(executable), link_args=link_args)
    return executable


# How ``nm`` prints a C function's name on this host.
C_SYMBOL_PREFIX = "_" if sys.platform == "darwin" else ""


def run_c_build(command, *, check=False, **options):
    """Build a C program that links the runtime archive, like ``subprocess.run``.

    macOS runs the given ``cc`` command. A Linux or Windows runtime brings its
    own startup code, threads and C library, which cannot share an image with
    the host's, so pcc compiles the same sources and links them there.
    """
    if sys.platform == "darwin":
        return subprocess.run(command, check=check, **options)
    result = _run_owned_c_build([str(part) for part in command])
    if check:
        result.check_returncode()
    return result


def _run_owned_c_build(command):
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.runtime_fixture_provenance import _verified_test_runtime_archive

    root = Path(pcc.__file__).resolve().parents[1]
    includes, defines, sources, objects, output, archive = [], [], [], [], None, None
    parts = iter(command[1:])
    for part in parts:
        if part == "-o":
            output = next(parts)
        elif part == "-I":
            includes.append(next(parts))
        elif part.startswith("-I"):
            includes.append(part[2:])
        elif part.startswith("-D"):
            defines.append(part)
        elif part.endswith(".c"):
            sources.append(part)
        elif part.endswith(".o"):
            objects.append(part)
        elif part.endswith(".a"):
            assert archive is None, "one runtime archive: " + repr(command)
            archive = part
        else:
            # Libraries the owned link always has, and compiler settings
            # that do not change the program.
            assert part in {"-lm", "-ldl", "-pthread", "-g", "-O0", "-O2", "-fno-builtin"} or part.startswith(
                ("-std=", "-W")
            ) and not part.startswith("-Wl,"), "unsupported C build option " + part
    if archive is None:
        archive = os.environ["PCC_RUNTIME_ARCHIVE"]
    # A cached runtime sits inside its own copy of the sources.
    runtime_root = Path(archive).resolve().parent
    if not (runtime_root / "py").is_dir():
        runtime_root = root / "pcc/runtime"
    admitted, _manifest = _verified_test_runtime_archive(archive, runtime_root=runtime_root)
    evaluator = CEvaluator(backend="self", target_triple=host_target_triple())
    try:
        with patch.dict(os.environ, {
            "PCC_RUNTIME_ARCHIVE": str(admitted), "PCC_TEST_NO_NATIVE_PROVISIONING": "1",
        }):
            units = evaluator.compile_translation_units(
                [TranslationUnit(os.path.basename(name), name, Path(name).read_text(encoding="utf-8"))
                 for name in sources],
                use_system_cpp=False, use_compile_cache=False,
                include_dirs=includes + [str(root / "utils/fake_libc_include")],
                cpp_args=defines,
            )
            evaluator.emit_executable(units, output, link_args=objects)
    except Exception as error:
        detail = "".join(traceback.format_exception(error))
        return subprocess.CompletedProcess(command, 1, "", detail)
    return subprocess.CompletedProcess(command, 0, "", "")


# Names that Windows code needs besides its own: a function probes a large frame
# through one of the first two, and finds thread-local storage through the third.
COMPILER_SUPPORT = frozenset({"chkstk", "pcc_chkstk", "tls_index"}) if sys.platform == "win32" else frozenset()


def run_assembler(command, **options):
    """Run a ``clang -c`` command over the self backend's output or its IR.

    Its arm64 assembly is written for pcc's own assembler, whose directives
    match Darwin's; on Linux that assembler writes the ELF object. There clang
    must also inline atomics instead of calling libgcc's helpers. The x86-64
    assembly names thread storage as GNU's assembler does, which clang does not
    read, and carries ELF symbol directives on every system. So on Linux and on
    Windows pcc's assembler writes that object too.
    """
    if sys.platform == "win32":
        source = next(part for part in command if part.endswith((".s", ".ll", ".c")))
        text = Path(source).read_text(encoding="utf-8")
        # LLVM reads a Windows va_list as a plain pointer; pcc's is a structure.
        if source.endswith(".s") or source.endswith(".ll") and " va_arg " in text:
            from pcc.backend.owned_object_emit import emit_owned_object
            from pcc.backend.target_objects import encode_assembly_object
            from pcc.frontends.python.pipeline_targets import host_target_triple

            encode = encode_assembly_object if source.endswith(".s") else emit_owned_object
            Path(command[command.index("-o") + 1]).write_bytes(encode(text, host_target_triple()))
            return subprocess.CompletedProcess(command, 0, "", "")
    if sys.platform == "linux" and platform.machine() not in ("aarch64", "arm64"):
        for index, part in enumerate(command):
            if part.endswith(".s"):
                from pcc.backend.target_objects import encode_assembly_object
                from pcc.frontends.python.pipeline_targets import host_target_triple

                Path(command[command.index("-o") + 1]).write_bytes(
                    encode_assembly_object(Path(part).read_text(encoding="utf-8"), host_target_triple()))
                return subprocess.CompletedProcess(command, 0, "", "")
            if part.endswith(".ll"):
                # The names clang 18 knows. Later versions still read them.
                text = Path(part).read_text(encoding="utf-8")
                renamed = text.replace("@llvm.va_start.p0(", "@llvm.va_start(").replace(
                    "@llvm.va_end.p0(", "@llvm.va_end(")
                if renamed != text:
                    copy = Path(part).with_suffix(".renamed.ll")
                    copy.write_text(renamed, encoding="utf-8")
                    command = [*command[:index], str(copy), *command[index + 1:]]
    if sys.platform != "linux" or platform.machine() not in ("aarch64", "arm64"):
        return subprocess.run(command, **options)
    source = next(part for part in command if part.endswith((".s", ".ll", ".c")))
    output = command[command.index("-o") + 1]
    if source.endswith(".ll") and " va_arg " in Path(source).read_text(encoding="utf-8"):
        # LLVM reads every AArch64 va_list as a plain pointer; ELF's is a structure.
        from pcc.backend.owned_object_emit import emit_owned_object
        from pcc.frontends.python.pipeline_targets import host_target_triple

        Path(output).write_bytes(emit_owned_object(Path(source).read_text(encoding="utf-8"), host_target_triple()))
        return subprocess.CompletedProcess(command, 0, "", "")
    if not source.endswith(".s"):
        return subprocess.run([*command, "-mno-outline-atomics"], **options)
    from pcc.backend.arm64_elf_driver import assemble_file
    from pcc.backend.elf_x86_64 import emit_relocatable

    Path(output).write_bytes(emit_relocatable(assemble_file(Path(source).read_text(encoding="utf-8"))))
    return subprocess.CompletedProcess(command, 0, "", "")


def linux_runtime_objects(directory, *modules):
    """Objects of runtime modules that a program linked by the system linker still needs.

    macOS's C library and linker provide the same functions, so the list is empty there.
    """
    if sys.platform != "linux":
        return []
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.python.pipeline_targets import host_target_triple
    from tests.runtime_build_cache import runtime_module_ir

    objects = []
    for name in modules:
        path = Path(directory) / (name + ".o")
        path.write_bytes(emit_owned_object(
            runtime_module_ir(os.environ.get("PCC_RUNTIME_ARCHIVE", ""), name), host_target_triple()))
        objects.append(str(path))
    return objects
