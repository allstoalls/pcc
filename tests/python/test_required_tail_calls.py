"""`musttail` calls release the frame on every target, or the function is refused."""
import subprocess

import pytest

from pcc.backend import BackendUnavailable
from pcc.backend.owned_object_emit import emit_owned_object
from pcc.backend.self_backend_dispatch import emit_self_asm
from pcc.ir.compat import ir
from tests.java.object_execution import DARWIN, HOST, LINUX, UNAVAILABLE

I32, I64 = ir.IntType(32), ir.IntType(64)
POINTER = ir.IntType(8).as_pointer()
TARGETS = {
    DARWIN: "br x16", "aarch64-unknown-linux-gnu": "br x16", LINUX: "jmp rax", "x86_64-pc-windows-msvc": "jmp rax",
}


def countdown(target, steps, *, extra=0, local=False, direct=False, floating=False):
    """step(self, n, sum) calls itself through its first argument, a code pointer.

    `floating` adds n to the sum as a double: the typed x86-64 route leaves such a function to the ordinary one.
    """
    module = ir.Module(name="tail")
    module.triple = target
    dtype = ir.FunctionType(I64, [POINTER, I64, I64] + [I64] * extra)
    step = ir.Function(module, dtype, "step")
    builder = ir.IRBuilder(step.append_basic_block("entry"))
    done, more = step.append_basic_block("done"), step.append_basic_block("more")
    if local:
        builder.store(step.args[1], builder.alloca(I64))
    builder.cbranch(builder.icmp_signed("==", step.args[1], ir.Constant(I64, 0)), done, more)
    builder.position_at_end(done)
    builder.ret(step.args[2])
    builder.position_at_end(more)
    rest = builder.sub(step.args[1], ir.Constant(I64, 1))
    if floating:
        double = ir.DoubleType()
        total = builder.fptosi(builder.fadd(builder.sitofp(step.args[2], double), builder.sitofp(step.args[1], double)), I64)
    else:
        total = builder.add(step.args[2], step.args[1])
    builder.ret_tail_call(step if direct else builder.bitcast(step.args[0], dtype.as_pointer()),
                          [step.args[0], rest, total, *step.args[3:]])
    main = ir.Function(module, ir.FunctionType(I32, []), "main")
    builder = ir.IRBuilder(main.append_basic_block("entry"))
    result = builder.call(step, [step.bitcast(POINTER), ir.Constant(I64, steps), ir.Constant(I64, 0)]
                          + [ir.Constant(I64, 0)] * extra)
    right = builder.icmp_signed("==", result, ir.Constant(I64, steps * (steps + 1) // 2))
    builder.ret(builder.select(right, ir.Constant(I32, 7), ir.Constant(I32, 1)))
    return module


@pytest.mark.parametrize("target", TARGETS)
def test_an_indirect_tail_call_is_a_jump(target):
    assembly = emit_self_asm(str(countdown(target, 3)), target)
    assert [line.strip() for line in assembly.splitlines()].count(TARGETS[target]) == 1
    assert emit_owned_object(str(countdown(target, 3)), target)


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("direct", [True, False])
def test_a_function_with_a_floating_value_makes_tail_calls(target, direct):
    module = str(countdown(target, 3, direct=direct, floating=True))
    lines = [line.strip() for line in emit_self_asm(module, target).splitlines()]
    calls = [line for line in lines if line.startswith(("call ", "bl ", "blr "))]
    assert len(calls) == 1, "main calls step, and step jumps"
    assert emit_owned_object(module, target)


def test_the_unwind_rows_follow_the_released_frame(monkeypatch):
    monkeypatch.setenv("PCC_SELF_X86_64_UNWIND_TABLES", "1")
    lines = [line.strip() for line in emit_self_asm('''target triple = "x86_64-unknown-linux-gnu"
declare void @note()
define i64 @step(ptr %next, i64 %n) {
entry:
  call void @note()
  %rest = sub i64 %n, 1
  %result = musttail call i64 (ptr, i64) %next(ptr %next, i64 %rest)
  ret i64 %result
}
''', LINUX).splitlines()]
    jump = next(position for position, line in enumerate(lines) if line == "jmp rax")
    assert lines[jump - 8:jump + 2] == [
        ".cfi_remember_state", "pop rbx", ".cfi_restore 3", "pop r12", ".cfi_restore 12",
        "pop rbp", ".cfi_def_cfa 7, 8", ".cfi_restore 6", "jmp rax", ".cfi_restore_state"]
    start = lines.index("step:")
    assert lines[start + 1:start + 11] == [
        ".cfi_startproc", "push rbp", ".cfi_def_cfa_offset 16", ".cfi_offset 6, -16", "mov rbp, rsp",
        ".cfi_def_cfa_register 6", "push r12", ".cfi_offset 12, -24", "push rbx", ".cfi_offset 3, -32"]


def test_a_function_without_a_frame_keeps_the_unwind_rows_of_its_caller(monkeypatch):
    monkeypatch.setenv("PCC_SELF_X86_64_UNWIND_TABLES", "1")
    lines = [line.strip() for line in emit_self_asm(str(countdown(LINUX, 3, floating=True)), LINUX).splitlines()]
    start, end = lines.index("step:"), lines.index(".size step, .-step")
    assert lines[start + 1] == ".cfi_startproc" and lines[end - 1] == ".cfi_endproc"
    assert not [line for line in lines[start:end] if "rsp" in line or line.startswith((".cfi_def", ".cfi_off"))]


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("shape", [{"extra": 6}, {"local": True}, {"extra": 6, "floating": True},
                                   {"local": True, "floating": True}])
def test_a_call_that_needs_the_frame_is_refused(target, shape):
    with pytest.raises(BackendUnavailable, match="required tail call in 'step'"):
        emit_owned_object(str(countdown(target, 3, **shape)), target)


@pytest.mark.parametrize("target", TARGETS)
def test_the_name_of_the_callee_does_not_matter(target):
    module = ir.Module(name="names")
    module.triple = target
    callee = ir.Function(module, ir.FunctionType(I64, [I64]), "user_continuation_of_step")
    caller = ir.Function(module, ir.FunctionType(I64, [I64]), "caller")
    builder = ir.IRBuilder(caller.append_basic_block("entry"))
    builder.ret_tail_call(callee, [builder.add(caller.args[0], ir.Constant(I64, 1))])
    assert emit_owned_object(str(module), target)


def test_the_requirement_is_part_of_the_text():
    assert "musttail call i64" in str(countdown(DARWIN, 3))


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("direct", [True, False])
def test_indexed_required_call_survives_the_codec(target, direct):
    from pcc.backend.self_backend_parse import parse_self_backend_module
    from pcc.backend.target_objects import emit_indexed_assembly, encode_assembly_object
    from tests.ir_evolution import _capture, _finish_indexed, _round_trip

    with _capture(False):
        source = str(countdown(target, 3, direct=direct))
    with _capture(True):
        parsed = _finish_indexed(ir.Module.direct_indexed_module, countdown(target, 3, direct=direct))
    expected = encode_assembly_object(emit_indexed_assembly(parse_self_backend_module(source)), target)
    for graph in (parsed, _round_trip(parsed)):
        assembly = emit_indexed_assembly(graph, optimize=False)
        assert encode_assembly_object(assembly, target) == expected


@pytest.mark.parametrize("target", TARGETS)
def test_indexed_required_call_cannot_keep_a_local_frame(target):
    from pcc.backend.target_objects import emit_indexed_assembly
    from tests.ir_evolution import _capture, _round_trip

    with _capture(True):
        graph = countdown(target, 3, local=True).direct_indexed_module()
    with pytest.raises(BackendUnavailable, match="required tail call in 'step'"):
        emit_indexed_assembly(_round_trip(graph), optimize=True)


@pytest.mark.parametrize("retain_text", [True, False])
@pytest.mark.parametrize("void", [True, False])
def test_known_answer_cannot_move_the_requirement_to_an_earlier_call(monkeypatch, retain_text, void):
    from pcc.backend.self_backend_call_flags import CALL_FLAG_REQUIRED_TAIL
    from pcc.backend.self_backend_kernel import get_indexed_function_kernel
    from pcc.backend.self_backend_verify import verify_parsed_module
    from pcc.ir.ir import DIRECT_ANSWER_ARGUMENT, DIRECT_ANSWER_NOTHING
    from tests.ir_evolution import _capture

    with _capture(True):
        if retain_text:
            monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_VALIDATE", "1")
        module = ir.Module("known_answer")
        module.triple = DARWIN
        signature = ir.FunctionType(ir.VoidType() if void else I64, [I64])
        original = ir.Function(module, signature, "original")
        callee = ir.Function(module, signature, "answer")
        callee.direct_answer = DIRECT_ANSWER_NOTHING if void else DIRECT_ANSWER_ARGUMENT
        caller = ir.Function(module, signature, "caller")
        builder = ir.IRBuilder(caller.append_basic_block("entry"))
        builder.call(original, caller.args)
        builder.position_at_start(builder.block)
        with pytest.raises(ValueError, match="must end its block"):
            builder.ret_tail_call(callee, caller.args)
        builder.position_at_end(builder.block)
        builder.ret_tail_call(callee, caller.args)
        if retain_text:
            assert str(module).count("musttail call ") == 1
        graph = module.direct_indexed_module()
        assert module._direct_indexed_fallback_records == 0
    verify_parsed_module(graph)
    kernel = get_indexed_function_kernel(graph.functions[0])
    assert kernel.instruction_count(0) == 2
    assert [bool(kernel.call_flags(kernel.instruction_call_id(0, index)) & CALL_FLAG_REQUIRED_TAIL)
            for index in range(2)] == [False, True]


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("shape", [{}, {"floating": True}, {"floating": True, "direct": True}])
def test_five_million_calls_use_one_frame(tmp_path, shape):
    obj = emit_owned_object(str(countdown(HOST, 5_000_000, **shape)), HOST)
    _run_countdown(obj, tmp_path)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_five_million_indexed_calls_use_one_frame(tmp_path):
    from pcc.backend.target_objects import emit_indexed_assembly, encode_assembly_object
    from tests.ir_evolution import _capture, _round_trip

    with _capture(True):
        parsed = countdown(HOST, 5_000_000).direct_indexed_module()
    obj = encode_assembly_object(emit_indexed_assembly(_round_trip(parsed)), HOST)
    if HOST == DARWIN:
        from pcc.backend.native_object import decode_packed_native_object
        obj = decode_packed_native_object(obj)
    _run_countdown(obj, tmp_path)


def _run_countdown(obj, tmp_path):
    if HOST == DARWIN:
        from pcc.backend import macho_exec
        image = macho_exec.link_executable([obj])
    else:
        from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
        from pcc.backend.x86_64_asm_driver import assemble_file
        start = ".intel_syntax noprefix\n.text\n.globl _start\n_start:\n  call main\n  mov edi, eax\n  mov eax, 60\n  syscall\n"
        image = link_static_executable([assemble_file(start), parse_relocatable(obj)], entry="_start")
    program = tmp_path / "program"
    program.write_bytes(image)
    program.chmod(0o755)
    assert subprocess.run([str(program)], timeout=20).returncode == 7
