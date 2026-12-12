"""The AArch64 Darwin text worker hands the assembler structured instructions.

Stage1 and Stage2 emit every module through ``run_emit_worker`` with a
``.pco`` output. The worker used to render AArch64 assembly text, run the
textual peepholes over it and parse it back in the owned assembler. The
structured transport (the runtime build's route) runs the same verified
emitter and keeps instruction records through assembly. The object bytes
must not change; only the text round trip goes away.
"""

import subprocess
import sys
from pathlib import Path

import pytest

from pcc.backend import arm64_asm_driver
from pcc.backend import self_backend_aarch64_darwin as darwin
from pcc.frontends.python import pipeline
from pcc.frontends.python import pipeline_self_backend_emit as worker
from pcc.ir import ir
from tests.python.pcc1_gate import repo_root


ROOT = Path(repo_root())
COLLECT_FRAME = ROOT / "tests/fixtures/ir/aarch64_collect_frame.ll"

# Exceptions, closures, loops, containers, floats and calls: the frontend
# shapes whose stack maps, cold paths and landing pads the emitter handles.
PYTHON_SOURCE = '''
def scale(values: list, factor: float) -> list:
    out = []
    for value in values:
        out.append(value * factor)
    return out


def lookup(table: dict, key: str) -> int:
    try:
        return table[key]
    except KeyError:
        return -1


def make_counter(start: int):
    total = [start]

    def step(amount: int) -> int:
        total[0] += amount
        return total[0]
    return step


class Box:
    def __init__(self, value: int) -> None:
        self.value = value

    def grow(self, amount: int) -> "Box":
        return Box(self.value + amount)


def run(n: int) -> int:
    counter = make_counter(n)
    box = Box(n)
    acc = 0
    for i in range(n):
        box = box.grow(i)
        acc += counter(i) + lookup({"a": i}, "a" if i % 2 else "b")
    return acc + len(scale([1.0, 2.0], 0.5)) + box.value
'''


def _hfa_module() -> str:
    module = ir.Module(name="structured-worker-hfa")
    module.triple = "arm64-apple-darwin23.6.0"
    pair = ir.ArrayType(ir.DoubleType(), 2)
    function = ir.Function(module, ir.FunctionType(pair, [pair]), name="probe")
    builder = ir.IRBuilder(function.append_basic_block("entry"))
    builder.ret(function.args[0])
    return str(module)


def _loop_module() -> str:
    module = ir.Module(name="structured-worker-loop")
    module.triple = "arm64-apple-darwin23.6.0"
    i64 = ir.IntType(64)
    callee = ir.Function(module, ir.FunctionType(i64, [i64]), name="external_step")
    function = ir.Function(module, ir.FunctionType(i64, [i64]), name="probe_loop")
    entry = function.append_basic_block("entry")
    loop = function.append_basic_block("loop")
    done = function.append_basic_block("done")
    builder = ir.IRBuilder(entry)
    builder.branch(loop)
    builder.position_at_end(loop)
    index = builder.phi(i64, name="index")
    total = builder.phi(i64, name="total")
    stepped = builder.call(callee, [index])
    next_total = builder.add(total, stepped)
    next_index = builder.add(index, ir.Constant(i64, 1))
    index.add_incoming(ir.Constant(i64, 0), entry)
    index.add_incoming(next_index, loop)
    total.add_incoming(ir.Constant(i64, 0), entry)
    total.add_incoming(next_total, loop)
    more = builder.icmp_signed("<", next_index, function.args[0])
    builder.cbranch(more, loop, done)
    builder.position_at_end(done)
    builder.ret(next_total)
    return str(module)


@pytest.fixture(scope="module")
def python_ir(tmp_path_factory) -> str:
    directory = tmp_path_factory.mktemp("structured-worker-python")
    source = directory / "structured_worker_probe.py"
    source.write_text(PYTHON_SOURCE, encoding="utf-8")
    output = directory / "structured_worker_probe.ll"
    run = subprocess.run(
        [sys.executable, "-m", "pcc", "--python-library", "--target=arm64-apple-darwin",
         "--emit-llvm=" + str(output), str(source)],
        cwd=str(ROOT), capture_output=True, text=True, timeout=120,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return output.read_text(encoding="utf-8")


def _text_route_worker(ir_path, result_path, obj_path):
    # No object callback: the text worker renders assembly and assembles it.
    return worker.run_emit_worker(
        str(ir_path), str(result_path), str(obj_path),
        normalize_ir=pipeline._self_backend_ir_text,
        emit_native=pipeline._emit_self_asm_in_process,
    )


def _object_pair(tmp_path, monkeypatch, ir_text):
    source = tmp_path / "input.ll"
    source.write_text(ir_text, encoding="utf-8")
    text_object = tmp_path / "text.pco"
    result = tmp_path / "text.result"
    assert _text_route_worker(source, result, text_object) == 0
    assert result.read_text() == "self-aarch64-darwin-v0\n" + str(text_object)

    def forbidden(*_args, **_kwargs):
        raise AssertionError("AArch64 PCO worker rendered and reassembled assembly text")

    structured_object = tmp_path / "structured.pco"
    result = tmp_path / "structured.result"
    with monkeypatch.context() as guard:
        guard.setattr(arm64_asm_driver, "assemble_file", forbidden)
        guard.setattr(darwin, "emit_aarch64_darwin_asm", forbidden)
        assert pipeline.run_self_backend_emit_worker(
            str(source), str(result), str(structured_object),
        ) == 0
    assert result.read_text() == "self-aarch64-darwin-v0\n" + str(structured_object)
    return text_object.read_bytes(), structured_object.read_bytes()


@pytest.mark.parametrize("stackmap_tables", [False, True], ids=["default", "precise-tables"])
@pytest.mark.parametrize("shape", ["python", "collect-frame", "hfa", "loop", "data-only"])
def test_structured_pco_matches_text_route_bytes(tmp_path, monkeypatch, python_ir, shape, stackmap_tables):
    monkeypatch.delenv("PCC_CODE_PROFILE", raising=False)
    if stackmap_tables:
        monkeypatch.setenv("PCC_PRECISE_STACKMAP_TABLES", "1")
    else:
        monkeypatch.delenv("PCC_PRECISE_STACKMAP_TABLES", raising=False)
    ir_text = {
        "python": lambda: python_ir,
        "collect-frame": lambda: COLLECT_FRAME.read_text(encoding="utf-8"),
        "hfa": _hfa_module,
        "loop": _loop_module,
        "data-only": lambda: 'target triple = "arm64-apple-darwin"\n@only_data = global i64 42\n',
    }[shape]()
    text_object, structured_object = _object_pair(tmp_path, monkeypatch, ir_text)
    assert structured_object == text_object
    assert len(structured_object) > 0


def test_structured_route_declines_other_targets(tmp_path):
    # Linux AArch64 and Windows keep their own object writers.
    module = ir.Module(name="structured-worker-linux")
    module.triple = "aarch64-unknown-linux-gnu"
    i64 = ir.IntType(64)
    function = ir.Function(module, ir.FunctionType(i64, [i64]), name="probe")
    builder = ir.IRBuilder(function.append_basic_block("entry"))
    builder.ret(function.args[0])
    assert pipeline._emit_self_packed_object_in_process(str(module)) is None
