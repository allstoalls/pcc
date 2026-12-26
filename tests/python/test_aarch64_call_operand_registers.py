"""Operands of simple calls may stay in caller-saved registers.

A value whose last use is an operand of a direct, non-variadic call with
only scalar register arguments no longer has to live in x19-x28: the call's
argument setup reads every operand before writing any argument register
(``emit_scalar_register_arguments``, a parallel move that parks one source
of a cycle in x16). Register copies around calls were the largest class of
the self backend's excess executed instructions over clang (docs/status.md,
P0 exact ranking: "args before call", "into argument register" and "result
after call" were 48% of the register copies).

The programs swap, rotate and duplicate arguments that arrive in x0-x2, mix
in constants and values that cross a call, and run natively.
"""
import subprocess

import pytest

from pcc.backend import self_backend_aarch64_darwin_regalloc as regalloc
from pcc.backend.arm64_asm_driver import assemble_file
from pcc.backend.self_backend_aarch64_darwin import (
    emit_aarch64_darwin_asm,
    emit_aarch64_darwin_indexed_module,
    emit_aarch64_darwin_indexed_transport,
)
from pcc.backend.self_backend_parse import parse_self_backend_module


SOURCE = '''target triple = "arm64-apple-darwin"
define i64 @sub2(i64 %a, i64 %b) {
entry:
  %r = sub i64 %a, %b
  ret i64 %r
}
define i64 @mix3(i64 %a, i64 %b, i64 %c) {
entry:
  %t = mul i64 %a, 100
  %u = mul i64 %b, 10
  %v = add i64 %t, %u
  %r = add i64 %v, %c
  ret i64 %r
}
define i64 @swap(i64 %a, i64 %b) {
entry:
  %r = call i64 @sub2(i64 %b, i64 %a)
  ret i64 %r
}
define i64 @rotate(i64 %a, i64 %b, i64 %c) {
entry:
  %r = call i64 @mix3(i64 %b, i64 %c, i64 %a)
  ret i64 %r
}
define i64 @twice(i64 %a, i64 %b) {
entry:
  %r = call i64 @mix3(i64 %b, i64 %b, i64 %a)
  ret i64 %r
}
define i64 @constant(i64 %a, i64 %b) {
entry:
  %r = call i64 @mix3(i64 7, i64 %a, i64 %b)
  ret i64 %r
}
define i64 @survivor(i64 %a, i64 %b) {
entry:
  %x = call i64 @sub2(i64 %b, i64 %a)
  %y = call i64 @mix3(i64 %a, i64 %b, i64 %x)
  ret i64 %y
}
define i32 @main() {
entry:
  %s = call i64 @swap(i64 3, i64 10)
  %r = call i64 @rotate(i64 1, i64 2, i64 3)
  %t = call i64 @twice(i64 4, i64 5)
  %c = call i64 @constant(i64 8, i64 9)
  %v = call i64 @survivor(i64 2, i64 9)
  %ok1 = icmp eq i64 %s, 7
  %ok2 = icmp eq i64 %r, 231
  %ok3 = icmp eq i64 %t, 554
  %ok4 = icmp eq i64 %c, 789
  %ok5 = icmp eq i64 %v, 297
  %a1 = and i1 %ok1, %ok2
  %a2 = and i1 %a1, %ok3
  %a3 = and i1 %a2, %ok4
  %a4 = and i1 %a3, %ok5
  %status = select i1 %a4, i32 0, i32 45
  ret i32 %status
}
'''


def _body(assembly, name):
    lines = assembly.split("\n")
    start = lines.index("_" + name + ":")
    end = start + 1
    while end < len(lines) and not lines[end].startswith(("_", ".p2align", ".section")):
        end += 1
    return lines[start:end]


def test_simple_call_predicate_admits_scalar_direct_calls_only():
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel
    module = parse_self_backend_module(SOURCE)
    function = next(fn for fn in module.functions if fn.name == "swap")
    kernel = get_indexed_function_kernel(function)
    assert regalloc.call_operands_may_use_caller_registers(kernel, 0)


@pytest.mark.parametrize("gap", [1, 4, 16])
def test_liveness_barriers_are_the_only_calls_that_need_classification(monkeypatch, gap):
    """Compare the allocator's real interval decisions with a full instruction scan."""
    from pcc.backend.self_backend_ir import PARSED_INSTRUCTION_KIND_CALL
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel
    from tests.ir_evolution import _round_trip

    body = ["entry:", "  %start = call i64 @one(i64 %arg)"]
    for index in range(gap):
        body.extend([f"  br label %empty{index}", f"empty{index}:"])
    body.extend([
        "  br label %body", "body:",
        "  %value = add i64 %start, %arg",
        "  %stack = call i64 @nine(" + ", ".join(["i64 %value"] * 9) + ")",
        "  %last = call i64 @one(i64 %stack)",
        "  br label %exit", "exit:",
        "  %forward = call i64 @one(i64 %last)", "  ret i64 %forward",
    ])
    graph = parse_self_backend_module(
        'target triple = "arm64-apple-darwin"\n'
        'declare i64 @one(i64)\n'
        'declare i64 @nine(i64, i64, i64, i64, i64, i64, i64, i64, i64)\n'
        'define i64 @calls(i64 %arg) {\n' + "\n".join(body) + "\n}\n"
    )
    for module in (graph, _round_trip(graph)):
        kernel = get_indexed_function_kernel(module.functions[0])
        bases, _, _, _, calls, _, _ = regalloc._function_level_facts(kernel)
        assert len(calls) == 4
        complete = set()
        for block, base in enumerate(bases):
            for index in range(kernel.instruction_count(block)):
                if kernel.instruction_kind_id(block, index) == PARSED_INSTRUCTION_KIND_CALL:
                    call = kernel.instruction_call_id(block, index)
                    if regalloc.call_operands_may_use_caller_registers(kernel, call):
                        complete.add(base + index)
        assert complete == {calls[0], calls[2], calls[3]}

        def unexpected(*args):
            pytest.fail("rescanned instructions to rediscover a call")

        # A forwarding sibling call is removed after the liveness walk.
        for barriers in (calls, calls[:-1], calls[1:3], []):
            with monkeypatch.context() as patch:
                patch.setattr(type(kernel), "instruction_metadata_by_id", unexpected)
                patch.setattr(type(kernel), "instruction_kind_id", unexpected)
                simple = regalloc._simple_call_positions(kernel, bases, barriers)
            assert simple == complete.intersection(barriers)
            precise = regalloc._PreciseCallCrossing(kernel, bases)
            for start in range(calls[-1] + 1):
                for end in range(start, calls[-1] + 1):
                    for crossing in (None, precise):
                        args = (crossing, kernel.value_id("value"), start, end, barriers)
                        needs = regalloc._call_crossing_needs_callee_saved
                        assert needs(*args, simple) == needs(*args, complete)


def test_operands_ending_at_a_simple_call_keep_their_argument_registers():
    assembly = emit_aarch64_darwin_asm(SOURCE, optimize=True)
    swap = _body(assembly, "swap")
    # No callee-saved copy: the swap is one parallel move through x16.
    assert not any("x19" in line for line in swap), swap
    assert "  mov x16, x0" in swap or "  mov x16, x1" in swap, swap
    rotate = _body(assembly, "rotate")
    assert not any("x19" in line for line in rotate), rotate
    # A value used after the first call still crosses it in x19-x28.
    survivor = _body(assembly, "survivor")
    assert any("x19" in line for line in survivor), survivor


def test_native_bytes_equal_the_assembled_text():
    assembly = emit_aarch64_darwin_indexed_module(parse_self_backend_module(SOURCE), optimize=True)
    transport = emit_aarch64_darwin_indexed_transport(
        parse_self_backend_module(SOURCE), optimize=True, structured_instructions=True,
    )
    assert transport.assemble_sections() == assemble_file(assembly)


# owned Darwin arm64 execution
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
@pytest.mark.parametrize("optimize", (False, True))
def test_call_operand_programs_execute(tmp_path, optimize):
    from pcc.backend.macho_exec import link_executable
    from pcc.backend.native_object import NativeObject
    transport = emit_aarch64_darwin_indexed_transport(
        parse_self_backend_module(SOURCE), optimize=optimize, structured_instructions=True,
    )
    sections, undefined = transport.assemble_sections()
    data = NativeObject.from_sections(sections, undefined=undefined).to_macho()
    output = tmp_path / "operands"
    output.write_bytes(link_executable([data], entry="_main"))
    output.chmod(0o755)
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=10)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")


@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_name_only_operands_join_the_parallel_move(tmp_path, monkeypatch):
    """An operand recorded without a value ID is still a register copy.

    The direct indexed capture can hand the call emitter an operand by name
    only. Its materialization copies the operand's allocated register, so it
    must be ordered with the other copies; placed in the load phase it read
    an argument register already overwritten (pcc1's ``Function.__init__``
    passed one value as both arguments of ``Argument(ty, index)``).
    """
    from pcc.backend import self_backend_aarch64_darwin_calls as calls
    from pcc.backend.macho_exec import link_executable
    from pcc.backend.native_object import NativeObject

    original = calls.emit_scalar_register_arguments

    def name_only(func, kernel, entries, module_symbols):
        stripped = [(entry[0], entry[1], entry[2], -1) for entry in entries]
        return original(func, kernel, stripped, module_symbols)

    monkeypatch.setattr(calls, "emit_scalar_register_arguments", name_only)
    assembly = emit_aarch64_darwin_asm(SOURCE, optimize=True)
    swap = _body(assembly, "swap")
    assert "  mov x16, x0" in swap or "  mov x16, x1" in swap, swap
    transport = emit_aarch64_darwin_indexed_transport(
        parse_self_backend_module(SOURCE), optimize=True, structured_instructions=True,
    )
    sections, undefined = transport.assemble_sections()
    data = NativeObject.from_sections(sections, undefined=undefined).to_macho()
    output = tmp_path / "name_only_operands"
    output.write_bytes(link_executable([data], entry="_main"))
    output.chmod(0o755)
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=10)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, "", "")
