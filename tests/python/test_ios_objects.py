"""Apple mach-o/loader.h, build_version_command and ARM64 C ABI boundaries.

Xcode consumes one library object as an independent ABI reference. PCC
links the other executables itself. Full Python programs need a matching runtime.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.backend import BackendUnavailable, macho_exec, macho_spec as spec
from pcc.backend.macho_link import LinkError, link_relocatable
from pcc.backend.self_backend_target_match import target_os_name
from pcc.driver.cli_core import cli_main
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.python.owned_runtime_build import _compile_runtime_module, ensure_target_runtime, runtime_modules
from pcc.frontends.python.provider_platform import platform_of_target
from pcc.tools.ir_to_obj import ObjectEmissionContractError, emit_object


DEVICE = "arm64-apple-ios17.2.1"
SIMULATOR = DEVICE + "-simulator"
RUNTIME_TARGET = "arm64-apple-ios17.0-simulator"
PROGRAM = """import sys

def collect(values):
    result = []
    for value in values:
        result.append(value * 2)
    return result

items = collect([2, 5, 14])
alias = items
print("total", sum(items), alias is items)
try:
    raise ValueError("caught")
except ValueError as error:
    print(str(error))
print(sys.platform)
"""
ADD = """from pcc import i64
from pcc.extern import c_abi_typed_export

__pcc_freestanding__ = True

@c_abi_typed_export("pcc_ios_add", "i64", ("i64", "i64"))
def add(a: i64, b: i64) -> i64:
    return a + b
"""


def _object(tmp_path, target, source, suffix, *flags):
    src = tmp_path / ("add" + suffix)
    output = src.with_suffix(".o")
    src.write_text(source)
    assert cli_main(["--backend", "self", "--target", target, *flags,
                     "--emit-obj", str(output), str(src)]) == 0
    return output


def _check(data, platform, version, filetype=spec.MH_OBJECT):
    obj = spec.parse_object(data)
    assert obj.header["filetype"] == filetype
    assert obj.header["cputype"] == spec.CPU_TYPE_ARM64
    build, = [cmd.body for cmd in obj.commands if cmd.cmd == spec.LC_BUILD_VERSION]
    assert (build["platform"], build["minos"], build["sdk"]) == (platform, version, 0)
    return obj


@pytest.mark.parametrize("target,platform,version", [
    (DEVICE, spec.PLATFORM_IOS, 0x110201),
    (SIMULATOR, spec.PLATFORM_IOSSIMULATOR, 0x110201),
    ("arm64-apple-darwin", spec.PLATFORM_MACOS, 0x0C0000),
])
def test_python_library_uses_the_requested_apple_abi(tmp_path, monkeypatch, target, platform, version):
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(tmp_path / "absent.a"))
    path = _object(tmp_path, target, ADD, ".py", "--python-library")
    obj = _check(path.read_bytes(), platform, version)
    assert [s["name"] for s in obj.symbols() if s["n_type"] & spec.N_EXT] == ["_pcc_ios_add"]
    text, = [s for s in obj.sections() if s["sectname_str"] == "__text"]
    # ADD X0, X0, X1 followed by RET.
    assert obj.data[text["offset"]:text["offset"] + text["size"]] == bytes.fromhex("0000018b c0035fd6")


def test_regular_module_keeps_its_runtime_imports(tmp_path):
    path = _object(tmp_path, SIMULATOR, "def total(values):\n    return sum(values)\n",
                   ".py", "--python-library")
    obj = _check(path.read_bytes(), spec.PLATFORM_IOSSIMULATOR, 0x110201)
    undefined = {s["name"] for s in obj.symbols() if not s["n_sect"]}
    assert any(name.startswith("_pcc_gc_") for name in undefined)
    assert not any(name.startswith("_Py") for name in undefined)


@pytest.mark.parametrize("target,platform", [(DEVICE, spec.PLATFORM_IOS), (SIMULATOR, spec.PLATFORM_IOSSIMULATOR)])
def test_ios_runtime_uses_apple_services_and_its_own_target(tmp_path, target, platform):
    runtime = Path(__file__).resolve().parents[2] / "pcc" / "runtime"
    names = runtime_modules(str(runtime), target)
    assert {"freestanding_darwin_main", "freestanding_thread_kernel_pthread",
            "freestanding_darwin_posix", "freestanding_errno", "py_print_sys"} <= set(names)
    assert "freestanding_linux_threads" not in names
    for name, symbol in (("freestanding_darwin_main", "_pcc_process_call_main"),
                         ("freestanding_platform_io", "_write"), ("freestanding_errno", "___error")):
        ir = tmp_path / (name + ".ll")
        _compile_runtime_module(name, str(runtime / "py" / (name + ".py")), str(ir), target)
        obj = _check(emit_object(ir.read_text()), platform, 0x110201)
        assert symbol in {s["name"] for s in obj.symbols() if not s["n_sect"]}
    assert b"ios\0" in obj.data


@pytest.mark.parametrize("target,platform", [(DEVICE, 2), (SIMULATOR, 7)])
def test_c_platform_facts_and_external_call(tmp_path, target, platform):
    assert target_os_name(target) == platform_of_target(target) == "ios"
    simulator = int(platform == 7)
    source = f"""
#include <TargetConditionals.h>
#if !defined(__APPLE__) || !defined(__MACH__) || !defined(__arm64__)
#error missing Apple arm64 ABI
#endif
#if !TARGET_OS_IOS || !TARGET_OS_IPHONE || TARGET_OS_OSX || TARGET_OS_MACCATALYST
#error wrong system
#endif
#if TARGET_OS_SIMULATOR != {simulator} || TARGET_OS_EMBEDDED == {simulator}
#error wrong iOS environment
#endif
#if __ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__ != 170201
#error wrong deployment target
#endif
extern long long pcc_ios_add(long long, long long);
long long compute(void) {{ return pcc_ios_add(20, 22); }}
"""
    path = _object(tmp_path, target, source, ".c", "--no-cache")
    obj = _check(path.read_bytes(), platform, 0x110201)
    assert any(s["name"] == "_pcc_ios_add" and not s["n_sect"] for s in obj.symbols())
    assert any(s["name"] == "_compute" and s["n_sect"] for s in obj.symbols())
    assert any(s["nreloc"] for s in obj.sections())
    with pytest.raises(LinkError, match="platform"):
        macho_exec.prepare_executable_object([obj])
    with pytest.raises(LinkError, match="platform"):
        link_relocatable([obj.data])
    with pytest.raises(ValueError, match="explicit runtime archive is missing"):
        ensure_target_runtime(str(tmp_path), target, explicit_archive=str(tmp_path / "missing.a"))


def test_no_implicit_retarget_or_host_assembler(tmp_path, monkeypatch):
    ir = f'target triple = "{DEVICE}"\n'
    _check(emit_object(ir), 2, 0x110201)
    for other in (SIMULATOR, "arm64-apple-ios17.2", "arm64-apple-darwin"):
        with pytest.raises(ObjectEmissionContractError, match="target triple mismatch"):
            emit_object(ir, target_triple=other)
    output = tmp_path / "existing.o"
    output.write_bytes(b"keep")
    evaluator = CEvaluator(target_triple=DEVICE, backend="self")
    unit = ("device", ir, None, ())
    for target, error in ((SIMULATOR, "target identities"), ("arm64-apple-ios16.0", "deployment versions")):
        with pytest.raises(BackendUnavailable, match=error):
            evaluator.emit_compiled_units([unit, ("other", f'target triple = "{target}"\n', None, ())],
                                         emit_obj=str(output), optimize=False)
    monkeypatch.setenv("PCC_SELF_OBJ", "system-as")
    with pytest.raises(BackendUnavailable, match="owned Mach-O"):
        evaluator.emit_compiled_units([unit], emit_obj=str(output), optimize=False)
    assert output.read_bytes() == b"keep"


def test_ios_rejects_c_link_host_execution_and_conflicting_outputs(tmp_path, capsys):
    src = tmp_path / "add.py"
    src.write_text(ADD)
    out = tmp_path / "existing"
    out.write_bytes(b"keep")
    c_src = tmp_path / "program.c"
    c_src.write_text("int main(void) { return 0; }")
    for target in (DEVICE, SIMULATOR):
        assert cli_main(["--target", target, "-o", str(out), str(c_src)]) != 0
        assert "iOS linking" in capsys.readouterr().err
        assert cli_main(["--target", target, str(src)]) != 0
        assert "iOS linking" in capsys.readouterr().err
    assert cli_main(["--target", "arm64-apple-ios14.7", "-o", str(out), str(src)]) != 0
    assert "15 or later" in capsys.readouterr().err
    flags = ["--target", SIMULATOR, "--python-library", "--emit-obj", str(out)]
    for extra in (["-o", str(out)], ["--link-arg", "other.o"], ["--emit-llvm=" + str(out)]):
        assert cli_main([*flags, *extra, str(src)]) != 0
        assert "--emit-obj" in capsys.readouterr().err
    assert out.read_bytes() == b"keep"


def _main_object(target):
    return emit_object(f'target triple = "{target}"\n'
                       'define i32 @main() {\nentry:\n  ret i32 42\n}\n')


def test_simulator_executable_preserves_platform_and_deployment_version():
    obj = _main_object(SIMULATOR)
    image = macho_exec.link_executable([obj], target_triple=SIMULATOR)
    exe = _check(image, spec.PLATFORM_IOSSIMULATOR, 0x110201, spec.MH_EXECUTE)
    commands = {c.cmd for c in exe.commands}
    assert {spec.LC_MAIN, spec.LC_DYLD_CHAINED_FIXUPS, spec.LC_CODE_SIGNATURE} <= commands
    with pytest.raises(LinkError, match="newer iOS"):
        macho_exec.link_executable([obj], target_triple=RUNTIME_TARGET)
    for other in (DEVICE, "arm64-apple-darwin"):
        with pytest.raises(LinkError, match="platform"):
            macho_exec.link_executable([_main_object(other)], target_triple=SIMULATOR)
    with pytest.raises(LinkError, match="unsupported Mach-O executable target"):
        macho_exec.link_executable([obj], target_triple="arm64-apple-ios")
    with pytest.raises(LinkError, match="chained fixups"):
        macho_exec.link_executable([obj], target_triple="arm64-apple-ios14.0-simulator")


def test_device_link_keeps_its_own_platform_and_rejects_foreign_inputs():
    obj = _main_object(DEVICE)
    image = macho_exec.link_executable([obj], target_triple=DEVICE)
    _check(image, spec.PLATFORM_IOS, 0x110201, spec.MH_EXECUTE)
    for other in (SIMULATOR, "arm64-apple-darwin"):
        with pytest.raises(LinkError, match="platform"):
            macho_exec.link_executable([_main_object(other)], target_triple=DEVICE)
    with pytest.raises(LinkError, match="newer iOS"):
        macho_exec.link_executable([obj], target_triple="arm64-apple-ios17.2")


@pytest.mark.parametrize("target", [DEVICE, RUNTIME_TARGET])
def test_ios_program_requires_a_matching_runtime(tmp_path, monkeypatch, capsys, target):
    src = tmp_path / "ordinary.py"
    src.write_text(PROGRAM)
    out = tmp_path / "ordinary"
    out.write_bytes(b"keep")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(tmp_path / "missing.a"))
    assert cli_main(["--target", target, "-o", str(out), str(src)]) != 0
    assert "explicit runtime archive is missing" in capsys.readouterr().err
    assert out.read_bytes() == b"keep"


@pytest.mark.parametrize("target,platform", [(DEVICE, spec.PLATFORM_IOS), (SIMULATOR, spec.PLATFORM_IOSSIMULATOR)])
def test_ios_link_accepts_only_matching_relocatables(tmp_path, target, platform):
    from pcc.backend.ar_writer import write_archive
    from pcc.frontends.python import pipeline

    # Both functions are freestanding. Only the extra input supplies main.
    archive = tmp_path / "empty.a"
    archive.write_bytes(write_archive([]))
    ir = f'target triple = "{target}"\ndefine i32 @other() {{\nentry:\n  ret i32 0\n}}\n'
    obj = tmp_path / "entry.o"
    exe = tmp_path / "test"

    def link(**options):
        pipeline._link_with_self_backend_ir_texts(
            [ir], str(exe), str(archive), False, extra_link_inputs=(str(obj),), **options,
        )

    obj.write_bytes(_main_object(target))
    link()
    original = exe.read_bytes()
    _check(original, platform, 0x110201, spec.MH_EXECUTE)
    with pytest.raises(pipeline.PyPipelineError, match="extensions"):
        link(needs_native_extension_exports=True)
    with pytest.raises(pipeline.PyPipelineError, match="raw linker flags"):
        link(extra_link_args=("-framework", "Metal"))
    for foreign in ("arm64-apple-darwin", DEVICE if target == SIMULATOR else SIMULATOR):
        obj.write_bytes(_main_object(foreign))
        with pytest.raises(pipeline.PyPipelineError, match="different Mach-O platform"):
            link()
    obj.write_bytes(_main_object(target.replace("17.2.1", "18.0")))
    with pytest.raises(pipeline.PyPipelineError, match="newer iOS"):
        link()
    obj.write_bytes(_main_object(target))
    (tmp_path / "test.owned.tmp").hardlink_to(obj)
    with pytest.raises(pipeline.PyPipelineError, match="aliases object input"):
        link()
    assert exe.read_bytes() == original


@pytest.mark.parametrize("target,platform", [(DEVICE, spec.PLATFORM_IOS), (SIMULATOR, spec.PLATFORM_IOSSIMULATOR)])
def test_ios_metal_object_matches_caller(tmp_path, target, platform):
    from pcc.gpu_runtime import metal_host

    path = metal_host.build_device_runtime_object(tmp_path, target_triple=target)
    obj = _check(path.read_bytes(), platform, 0x110201)
    exports = {s["name"] for s in obj.symbols() if s["n_sect"] and s["n_type"] & spec.N_EXT}
    assert {"_pcc_metal_device_launch_packet", metal_host.RUNNER_ENTRY} <= exports
    with pytest.raises(metal_host.MetalHostError, match="Apple arm64"):
        metal_host.build_device_runtime_object(tmp_path, target_triple="aarch64-unknown-linux-gnu")


def _simulator(*, booted=False):
    if not shutil.which("xcrun"):
        return None
    result = subprocess.run(["xcrun", "simctl", "list", "devices", "available", "--json"],
                            capture_output=True, text=True, timeout=30)
    if result.returncode == 0:
        for runtime, devices in json.loads(result.stdout)["devices"].items():
            if ".iOS-" in runtime and int(runtime.split(".iOS-")[1].split("-")[0]) >= 17:
                for device in devices:
                    if not booted or device["state"] == "Booted":
                        return device["udid"]
    return None


@pytest.mark.parametrize("target", [DEVICE, SIMULATOR])
def test_dynamic_script_can_import_declared_providers_on_ios(tmp_path, target):
    from pcc.frontends.python import pipeline, provider_platform

    src = tmp_path / "mobile.py"
    src.write_text("import gc, threading, sys\n"
                   "worker = threading.Thread(target=print)\n"
                   "exec(sys.argv[1], {})\n")
    previous = provider_platform.select_provider_platform(target)
    try:
        assert provider_platform.provider_platform() == "ios"
        paths, names, recursive = pipeline._prepare_single_source_compile_closure(
            str(src), "mobile", emit_llvm_only=False, ir_scaffold_mode="on",
            recursive_stdlib=False, python_library=False)
        modules = set(pipeline._prepare_multi_source_compile_closure(
            paths, names, recursive_stdlib=recursive, ir_scaffold_mode="on")[1])
        assert {"_pcc_eval", "threading", "gc", "os", "posix", "_posix_darwin"} <= modules
        assert not {"nt", "_posix_linux", "_posixsubprocess", "_scproxy"} & modules
    finally:
        provider_platform.restore_provider_platform(previous)


def _simulator_runtime_available(*, booted=False):
    archive = os.environ.get("PCC_RUNTIME_ARCHIVE", "")
    receipt = Path(archive + ".provenance.json")
    if not archive or not receipt.is_file():
        return False
    return (json.loads(receipt.read_text())["target_triple"] == RUNTIME_TARGET
            and bool(_simulator(booted=booted)))


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",), probe=lambda: bool(_simulator()))
def test_pcc_linked_executable_runs_on_simulator(tmp_path):
    exe = tmp_path / "leaf"
    exe.write_bytes(macho_exec.link_executable([_main_object(RUNTIME_TARGET)], target_triple=RUNTIME_TARGET))
    exe.chmod(0o755)
    result = subprocess.run(["xcrun", "simctl", "spawn", "--standalone", _simulator(), str(exe)],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 42, result.stderr


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",), probe=_simulator_runtime_available)
def test_ordinary_python_on_simulator(tmp_path):
    src = tmp_path / "ordinary.py"
    src.write_text(PROGRAM)
    reference = subprocess.run([sys.executable, str(src)], check=True, capture_output=True,
                               text=True, timeout=30)
    assert reference.stdout.splitlines() == ["total 42 True", "caught", sys.platform]
    exe = tmp_path / "ordinary"
    assert cli_main(["--backend", "self", "--target", RUNTIME_TARGET, "-o", str(exe), str(src)]) == 0
    _check(exe.read_bytes(), spec.PLATFORM_IOSSIMULATOR, 0x110000, spec.MH_EXECUTE)
    libraries = subprocess.check_output(["xcrun", "otool", "-L", str(exe)], text=True, timeout=30)
    assert [line.split()[0] for line in libraries.splitlines()[1:]] == ["/usr/lib/libSystem.B.dylib"]
    result = subprocess.run(["xcrun", "simctl", "spawn", "--standalone", _simulator(), str(exe)],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == reference.returncode, result.stderr
    assert result.stdout.splitlines() == reference.stdout.splitlines()[:-1] + ["ios"]


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",),
                      probe=lambda: _simulator_runtime_available(booted=True))
def test_metal_kernel_on_simulator(tmp_path):
    """pcc.gpu.launch must write back only the active elements, including a partial group."""
    from tests.gpu_hardware.test_gpu_kernel_launch import saxpy_case

    source, expected = saxpy_case()
    src = tmp_path / "saxpy.py"
    src.write_text(source)
    exe = tmp_path / "saxpy"
    assert cli_main(["--backend", "self", "--target", RUNTIME_TARGET, "--gpu-backend=metal",
                     "-o", str(exe), str(src)]) == 0
    _check(exe.read_bytes(), spec.PLATFORM_IOSSIMULATOR, 0x110000, spec.MH_EXECUTE)
    (tmp_path / "saxpy.gpu").rename(tmp_path / "hidden")
    # Metal needs services on a booted simulator. Standalone mode disconnects them.
    result = subprocess.run(["xcrun", "simctl", "spawn", _simulator(booted=True), str(exe)],
                            capture_output=True, text=True, timeout=45)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == expected


@pytest.mark.integration
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",), probe=lambda: bool(_simulator()))
def test_xcode_host_calls_pcc_function_on_simulator(tmp_path):
    target = RUNTIME_TARGET
    obj = _object(tmp_path, target, ADD, ".py", "--python-library")
    host = tmp_path / "host.c"
    host.write_text("""
#include <stdio.h>
#include <TargetConditionals.h>
#if !TARGET_OS_IOS || !TARGET_OS_SIMULATOR
#error wrong host
#endif
extern long long pcc_ios_add(long long, long long);
int main(void) {
    printf("%lld\\n", pcc_ios_add(20, 22));
    return pcc_ios_add(-142, 100) != -42;
}
""")
    exe = tmp_path / "host"
    subprocess.run(["xcrun", "--sdk", "iphonesimulator", "clang", "-target", target,
                    str(host), str(obj), "-o", str(exe)], check=True, timeout=30)
    result = subprocess.run(["xcrun", "simctl", "spawn", "--standalone", _simulator(), str(exe)],
                            check=True, capture_output=True, text=True, timeout=30)
    assert result.stdout == "42\n"
