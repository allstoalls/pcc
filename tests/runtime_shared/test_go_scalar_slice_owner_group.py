"""Native owner execution of the bounded Go group, not full internal/cpu."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
TARGET = "x86_64-unknown-linux-gnu"


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_go_scalar_slice_group_native_retirement_and_original_cache_values(tmp_path, monkeypatch):
    import resource
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.frontends.go.scalar_slice_group import compile_locked_data_cache_entry
    from pcc.frontends.go.lowering import function_symbol
    from scripts.ci_validation_java_managed import object_identity
    from tests.go.test_scalar_slice_owner_group import SOURCE, compile_component, locked_inputs
    from tests.owned_runtime_c_fixture import admitted_runtime

    archive = admitted_runtime()
    selected = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    identity = object_identity(ROOT, selected.parent)
    payload = selected.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == identity["sha256"]
    local = tmp_path / selected.name
    local.write_bytes(payload)
    raw = locked_inputs()
    with monkeypatch.context() as patch:
        def forbidden(*args, **kwargs):
            pytest.fail("Go managed source/native link attempted external ownership")
        patch.setattr(subprocess, "Popen", forbidden)
        group, group_symbol = compile_component()
        cache, cache_symbol, cpuid = compile_locked_data_cache_entry(*raw, target_triple=TARGET)
        group_obj, cache_obj, cpu_obj = (tmp_path / name for name in ("group.o", "cache.o", "cpuid.o"))
        group_obj.write_bytes(emit_owned_object(str(group), TARGET))
        cache_obj.write_bytes(emit_owned_object(str(cache), TARGET))
        cpu_obj.write_bytes(cpuid)
        fixture = Path(__file__).with_name("fixtures") / "go_scalar_slice_owner_group.c"
        evaluator = CEvaluator(backend="self", target_triple=TARGET)
        units = evaluator.compile_translation_units(
            [TranslationUnit(fixture.name, str(fixture), fixture.read_text())],
            use_system_cpp=False, use_compile_cache=False,
            cpp_args=["-DGROUP=" + group_symbol, "-DCACHE=" + cache_symbol,
                      "-DCPUID=" + function_symbol("cpuid", "internal/cpu")],
            include_dirs=[str(ROOT/"pcc/runtime/include"), str(ROOT/"utils/fake_libc_include")])
        executable = tmp_path / "observe-go-scalar-group"
        evaluator.emit_executable(units, str(executable),
            link_args=[str(group_obj),str(cache_obj),str(cpu_obj),str(local),str(archive)])
    cpus = os.sched_getaffinity(0)
    assert cpus
    def limit():
        os.sched_setaffinity(0,{min(cpus)})
        resource.setrlimit(resource.RLIMIT_AS,(64*1024*1024,64*1024*1024))
    result = subprocess.run([str(executable)], capture_output=True, timeout=10, preexec_fn=limit,
                            env={**os.environ, "PCC_GC_BACKEND": "0"})
    assert object_identity(ROOT, selected.parent) == identity
    assert hashlib.sha256(local.read_bytes()).hexdigest() == identity["sha256"]
    (tmp_path / "observed.stdout.bin").write_bytes(result.stdout)
    (tmp_path / "observed.stderr.bin").write_bytes(result.stderr)
    digest = lambda data: hashlib.sha256(data).hexdigest()
    (tmp_path / "observation.json").write_text(json.dumps({
        "exit_code": result.returncode, "stdout_hex": result.stdout.hex(), "stderr_hex": result.stderr.hex(),
        "generic_source_sha256": digest(SOURCE.encode()), "original_cpu_source_sha256": [digest(value) for value in raw],
        "objects_sha256": {path.name: digest(path.read_bytes()) for path in (group_obj,cache_obj,cpu_obj)},
        "executable_sha256": digest(executable.read_bytes()),
        "runtime_sha256": digest(archive.read_bytes()), "companion": identity,
        "selected_cpu": min(cpus),
    },indent=2))
    assert (result.returncode,result.stdout,result.stderr)==(0,b"",b"")


@pytest.mark.integration
@pytest.mark.xdist_group(name="java-managed-reference")
@pytest.mark.pcc_gate(probe=lambda: bool(os.environ.get("PCC_RUNTIME_ARCHIVE")) and
                      (os.environ.get("PCC_CI_REQUIRE_JAVA_MANAGED_INPUT")=="1" or bool(os.environ.get("PCC_JAVA_MANAGED_OBJECT"))) and
                      sys.platform=="linux" and platform.machine()=="x86_64")
def test_same_package_go_managed_cli_owned_startup(tmp_path, monkeypatch, capsys):
    import resource
    import shutil
    import struct
    from pcc.driver.cli_bootstrap import bootstrap_cli_main
    from pcc.tools.runtime_archive_provenance import (
        capi_inventory_path_for_archive, codegen_checksum, manifest_path_for_archive,
    )
    from scripts.ci_validation_java_managed import object_identity
    from tests.go.test_go_managed_cli_program import SOURCE
    from tests.owned_runtime_c_fixture import admitted_runtime

    archive = admitted_runtime()
    companion = Path(os.environ["PCC_JAVA_MANAGED_OBJECT"]).resolve(strict=True)
    identity = object_identity(ROOT, companion.parent)
    digest = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
    archive_digest = digest(archive)
    assert identity["codegen_sha256"] == codegen_checksum()
    assert identity["sha256"] == digest(companion)
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(archive))
    monkeypatch.setenv("PCC_GO_MANAGED_OBJECT", str(companion))

    def forbidden(*args, **kwargs):
        pytest.fail("Go CLI compile/link attempted an external process")

    def compile_cli(name, source, error=None, env=None):
        input_file = tmp_path / (name + ".go")
        output = tmp_path / name
        input_file.write_text(source)
        capsys.readouterr()
        with monkeypatch.context() as local:
            for key, value in (env or {}).items():
                local.setenv(key, value)
            local.setattr(subprocess, "Popen", forbidden)
            status = bootstrap_cli_main([str(input_file), "-o", str(output)])
        captured = capsys.readouterr()
        if error is not None:
            assert status == 1 and not output.exists(), captured
            assert error in captured.err
            return None
        assert status == 0 and output.is_file(), captured
        payload = output.read_bytes()
        assert payload[:6] == b"\x7fELF\x02\x01"
        assert struct.unpack_from("<HH", payload, 16) == (2, 62)  # executable ELF64 x86-64
        return output

    cpus = os.sched_getaffinity(0)
    assert cpus
    def limit():
        os.sched_setaffinity(0, {min(cpus)})
        resource.setrlimit(resource.RLIMIT_AS, (64*1024*1024, 64*1024*1024))

    def execute(binary, expected):
        result = subprocess.run([str(binary)], capture_output=True, timeout=10, preexec_fn=limit)
        assert (result.returncode, result.stdout, result.stderr) == expected

    main = "func main(){println(Observe(77,-4))}"
    positive = SOURCE.replace(main, """func main(){
        println(Observe(0,-2));println(Observe(0,-3));println(Observe(1,0))
        println(Observe(77,-2));println(Observe(77,-3));println(Observe(77,0))
        println(Observe(77,76));println(Observe(77,-4));println(Observe(65536,65535))
    }""")
    execute(compile_cli("managed", positive),
            (0, b"", b"0\n0\n7\n77\n128\n7\n83\n212\n65542\n"))
    for name, index, error in (
        ("negative-index", -1, b"panic: runtime error: index out of range [-1]\n"),
        ("equal-length", 77, b"panic: runtime error: index out of range [77] with length 77\n"),
    ):
        source = SOURCE.replace(main, "func main(){println(Observe(77," + str(index) + "))}")
        execute(compile_cli(name, source), (2, b"", error))

    missing = {"PCC_RUNTIME_ARCHIVE": "", "PCC_GO_MANAGED_OBJECT": ""}
    execute(compile_cli("scalar", "package main\nfunc main(){println(42)}\n", env=missing),
            (0, b"", b"42\n"))
    compile_cli("missing-runtime", SOURCE, "explicit PCC_RUNTIME_ARCHIVE", env=missing)
    compile_cli("source-alias", SOURCE.replace("return a[index]", "b := a; return b[index]"),
                "slice types require shared-runtime backing storage")

    # Leave actual supplied artifacts untouched. Independent copies preserve
    # the real payload and member/source identities while changing only the
    # compiler identity in their adjacent receipts. The admission step, not
    # a missing-file or invalid-object shortcut, must reject both copies.
    stale_hash = "0" * 64 if codegen_checksum() != "0" * 64 else "1" * 64
    old_companion = tmp_path / "old-companion" / companion.name
    old_companion.parent.mkdir()
    shutil.copyfile(companion, old_companion)
    old_receipt = Path(str(old_companion) + ".provenance.json")
    receipt = json.loads(Path(str(companion) + ".provenance.json").read_text())
    receipt["codegen_checksum"] = stale_hash
    old_receipt.write_text(json.dumps(receipt))
    assert digest(old_companion) == identity["sha256"]
    compile_cli("stale-companion", SOURCE, "managed companion source, codegen, target, config or emitter differs",
                env={"PCC_GO_MANAGED_OBJECT": str(old_companion)})

    old_archive = tmp_path / "old-archive" / archive.name
    old_archive.parent.mkdir()
    shutil.copyfile(archive, old_archive)
    shutil.copyfile(capi_inventory_path_for_archive(archive), capi_inventory_path_for_archive(old_archive))
    manifest = json.loads(manifest_path_for_archive(archive).read_text())
    for member in manifest["members"]:
        member["codegen_checksum"] = stale_hash
    manifest_path_for_archive(old_archive).write_text(json.dumps(manifest))
    assert digest(old_archive) == archive_digest
    compile_cli("stale-archive", SOURCE, "managed Go ordinary runtime source, codegen, target or config differs",
                env={"PCC_RUNTIME_ARCHIVE": str(old_archive)})
    assert digest(archive) == archive_digest
    assert object_identity(ROOT, companion.parent) == identity
