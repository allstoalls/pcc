"""Direct object workers must apply the requested owned IR transformations."""

import builtins
import json
from pathlib import Path
import subprocess

from pcc.backend import self_backend_aarch64_darwin as arm_emitter, target_objects as x86_emitter
from pcc.backend.macho_exec import link_executable
from pcc.backend.native_object import decode_packed_native_object
from pcc.backend.self_backend_ir import PARSED_INSTRUCTION_KINDS
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.frontends.python import pipeline
from pcc.frontends.python.pipeline_targets import host_target_triple
from pcc.ir import ir


def test_direct_worker_promotes_memory_before_pco_emission(
    tmp_path, monkeypatch, pcc_runtime_archive,
):
    source = tmp_path / "probe.py"
    source.write_text('''def choose(flag):
    if flag:
        value = 40
    else:
        value = 41
    return value + 1
def choose_loop(flag):
    value = 40
    for k in range(2):
        if flag:
            value += k
    return value + 1
print(choose(True), choose(False))
print(choose_loop(False), choose_loop(True))
''')
    for key in (
        "PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "PCC_DIRECT_INDEXED_KERNEL_EMIT",
        "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK",
        "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND",
    ):
        monkeypatch.setenv(key, "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_NATIVE_OBJECT", "1")
    monkeypatch.delenv("PCC_DIRECT_INDEXED_SIDECAR", raising=False)
    monkeypatch.delenv("PCC_DIRECT_INDEXED_KERNEL_VALIDATE", raising=False)
    import_original = builtins.__import__

    def reject_llvm(name, *args, **kwargs):
        if name == "llvmlite" or name.startswith("llvmlite.") or name == "pcc.ir.binding":
            raise AssertionError("unexpected external optimizer: " + name)
        return import_original(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", reject_llvm)
    target = host_target_triple()
    if target.startswith("x86_64"):
        emitter, emit_name = x86_emitter, "emit_x86_64_streamed_module"
    else:
        emitter, emit_name = arm_emitter, "emit_aarch64_darwin_indexed_transport"
    original = getattr(emitter, emit_name)
    observed = []
    original_capture = ir.Module.direct_indexed_module
    captures = []

    def capture_frontend(module):
        captures.append(module.name)
        return original_capture(module)

    monkeypatch.setattr(ir.Module, "direct_indexed_module", capture_frontend)

    def capture(module, **kwargs):
        functions = {}
        for function in module.functions:
            counts = {"alloca": 0, "load": 0, "store": 0, "phi": 0}
            kernel = get_indexed_function_kernel(function)
            for block_id in range(len(kernel.block_names)):
                block = kernel.block_fact(block_id)
                counts["phi"] += kernel.block_phi_fact(block_id).second
                for index in range(block.first, block.first + block.second):
                    kind = PARSED_INSTRUCTION_KINDS[
                        kernel.instruction_metadata_by_id(index).first
                    ]
                    if kind in counts:
                        counts[kind] += 1
            functions[function.name] = counts
        observed.append(functions)
        return original(module, **kwargs)

    monkeypatch.setattr(emitter, emit_name, capture)
    telemetry = tmp_path / "passes.jsonl"
    monkeypatch.delenv("PCC_PYTHON_IR_PASS_TELEMETRY_PATH", raising=False)
    for mode in ("off", "default", "observed"):
        captures.clear()
        monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off" if mode == "off" else "default")
        if mode == "observed":
            monkeypatch.setenv("PCC_PYTHON_IR_PASS_TELEMETRY_PATH", str(telemetry))
        output = tmp_path / mode
        output.mkdir()
        manifest = output / "worker.manifest"
        result = output / "result.tsv"
        pipeline._write_python_frontend_worker_manifest(
            str(manifest), str(result), str(output), "", "", [str(source)],
            ["probe"], [0], entry_module="probe", sibling_inits=(),
            ir_scaffold_mode="on", verbose=False,
        )
        assert pipeline.run_python_multi_codegen_worker(str(manifest)) == 0, result.read_text()
        assert len(captures) == 1
        assert (output / "module_0.ll").read_text() == ""
        pco = output / "module_0.direct.pco"
        if mode == "observed":
            assert pco.read_bytes() == (tmp_path / "default" / pco.name).read_bytes()
            rows = [json.loads(line) for line in telemetry.read_text().splitlines()]
            assert rows[1]["representation"] == "indexed"
            promoted = [row for row in rows if row["event"] == "decision"
                        and row["module"] == "probe" and row["pass"] == "mem2reg"
                        and row["decision"] == "promoted"]
            assert any(row["function"] == "user_probe_choose" for row in promoted)
            assert any(row["function"] == "user_probe_choose_loop"
                       and row["estimated_phi_operands"] > 0 for row in promoted)
        binary = output / ("program.exe" if "windows" in target else "program")
        if "linux" in target:
            from pcc.backend.owned_elf_link import link_inputs
            link_inputs(target=target, output=str(binary), objects=[str(pco)],
                        archives=[str(pcc_runtime_archive)])
        elif "windows" in target:
            from pcc.backend.owned_pe_link import link_inputs
            link_inputs(output=str(binary), objects=[str(pco)],
                        archives=[str(pcc_runtime_archive)])
        else:
            binary.write_bytes(link_executable(
                [decode_packed_native_object(pco.read_bytes())],
                archives=[Path(pcc_runtime_archive).read_bytes()],
            ))
            binary.chmod(0o755)
        ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=10)
        assert (ran.returncode, ran.stdout) == (0, "41 42\n41 42\n"), (
            mode, ran.stdout, ran.stderr)
    before, after, traced = observed
    assert traced == after
    for name in ("user_probe_choose", "user_probe_choose_loop"):
        for kind in ("alloca", "load", "store"):
            assert after[name][kind] < before[name][kind], observed
    # The frontend now joins the unescaped branch value itself, even with
    # the owned optimizer off. Keep that witness, and use the loop-carried
    # value to require a genuinely new phi from indexed promotion.
    branch = "user_probe_choose"
    loop = "user_probe_choose_loop"
    assert before[branch]["phi"] > 0, observed
    assert after[branch]["phi"] == before[branch]["phi"], observed
    assert after[loop]["phi"] > before[loop]["phi"], observed
    print("direct emitter input:", before, "->", after)


def test_direct_worker_rejects_unowned_pass_instead_of_ignoring_it(tmp_path, monkeypatch):
    source = tmp_path / "probe.py"
    source.write_text("def value():\n    return 42\nprint(value())\n")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "unsupported-pass")
    manifest = tmp_path / "worker.manifest"
    result = tmp_path / "result.tsv"
    pipeline._write_python_frontend_worker_manifest(
        str(manifest), str(result), str(tmp_path), "", "", [str(source)],
        ["probe"], [0], entry_module="probe", sibling_inits=(),
        ir_scaffold_mode="on", verbose=False,
    )
    assert pipeline.run_python_multi_codegen_worker(str(manifest)) == 1
    assert "self optimizer does not own requested passes: unsupported-pass" in result.read_text()
    assert not (tmp_path / "module_0.direct.pco").exists()
