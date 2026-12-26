"""Executable acceptance cases for docs/design/pcc-ir-optimization.md.

Run with python -m tests.ir_evolution --list or select cases by name.
Only adapters to real compiler entry points belong in the last column.
Unbound cases stay outside the compiler and cannot pass as identity passes.
"""

import argparse
from collections.abc import Callable
from dataclasses import dataclass, replace
import os
from pathlib import Path
import tempfile
from unittest.mock import patch

from pcc.analysis.ownership import effects as instruction_effects
from pcc.analysis.ownership.runtime_calls import runtime_call
from pcc.backend.self_backend_indexed_codec import (
    decode_indexed_module_file,
    encode_indexed_module_file,
)
from pcc.backend.self_backend_ir import PARSED_INSTRUCTION_KINDS
from pcc.backend.self_backend_kernel import get_indexed_function_kernel
from pcc.backend.self_backend_verify import verify_parsed_module
from pcc.backend.target_objects import emit_indexed_assembly
from pcc.frontends.c.parse import make_c_parser
from pcc.frontends.c.structured_projection import project_translation_unit_function
from pcc.frontends.python.compiled_owned_passes import run_owned_passes
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.structured_projection import project_module_function
from pcc.frontends.python.type_infer import infer_module
from pcc.ir import ir
from pcc.ir.structured.cpu import lower_cpu
from pcc.ir.structured.effects import permits
from pcc.ir.structured.interpreter import execute, execute_indexed, execute_ir
from pcc.ir.structured.kernel import lower_fill, lower_map
from pcc.ir.structured.model import Builder, Function, Operation, verify
from pcc.ir.structured.passes import run
from pcc.ir.structured.uses import uses
from pcc.kernel_ir.cpu_reference import execute_static_fill_reference
from pcc.kernel_ir.ir import (
    BufferParam, KernelFunc, KernelModule, KernelOp, ScalarType, validate_kernel,
)
from tests.owned_ir_validation import verify_ir_text


def _text_dce(optimize):
    head = "declare i32 @observe(i32)\ndefine i32 @f(i32 %x) {\nentry:\n"
    live = "  %v0 = add i32 %x, %x\n"
    tail = "  %ignored = call i32 @observe(i32 %v0)\n  ret i32 %v0\n}\n"
    dead = "".join(f"  %v{i+1} = mul i32 %v{i}, %v{i}\n" for i in range(64))
    expected = head + live + tail
    result = optimize(head + live + dead + tail)
    assert result == expected, "remove the entire dead chain and keep the observable call"
    assert optimize(result) == result, "the second invocation must be stable"
    verify_ir_text(result)
    # A parameter can be read-only while the callee writes its third argument.
    # Only the second declaration gives permission to discard the call.
    params = "ptr dereferenceable(4) %p, ptr readonly %src, ptr %out"
    calls = f"""declare i32 @copy({params}) nounwind willreturn
declare i32 @inspect({params}) nounwind willreturn memory(read)
define i32 @observe_copy(ptr %p, ptr %src, ptr %out) {{
entry:
  %ignored = call i32 @copy(ptr %p, ptr %src, ptr %out)
  %discard = call i32 @inspect(ptr %p, ptr %src, ptr %out)
  %read = load i32, ptr %out
  ret i32 %read
}}
"""
    result = optimize(calls)
    assert result == "".join(line for line in calls.splitlines(True) if "%discard" not in line), (
        "only a function-wide memory proof can make a call removable"
    )
    verify_ir_text(result)


def _round_trip(parsed):
    with tempfile.TemporaryDirectory() as directory:
        path = str(Path(directory) / "program.pidx")
        encode_indexed_module_file(path, parsed)
        return decode_indexed_module_file(path)


def _capture(direct):
    flag = "1" if direct else "0"
    return patch.dict(os.environ, {
        "PCC_DIRECT_INDEXED_KERNEL_CAPTURE": flag,
        "PCC_DIRECT_INDEXED_KERNEL_EMIT": flag,
        "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK": "1",
        "PCC_DIRECT_INDEXED_KERNEL_VALIDATE": "0",
        "PCC_TEXT_INDEXED_KERNEL_EMIT": "0",
    })


def _check_cpu_paths(function):
    """Compare the same function through the owned text, direct and codec paths."""
    target = "arm64-apple-darwin"
    with _capture(False):
        text = str(lower_cpu(function, target))
    expected = emit_indexed_assembly(verify_ir_text(text), optimize=False)
    with _capture(True):
        module = lower_cpu(function, target)
        direct = module.direct_indexed_module()
        assert module._direct_indexed_fallback_records == 0
    for name, graph in (("direct", direct), ("decoded", _round_trip(direct))):
        verify_parsed_module(graph)
        assert emit_indexed_assembly(graph, optimize=False) == expected, f"{name} assembly differs"
    return text


def _finish_indexed(finish, module, *, raw_call=None):
    """The consumer must use the records, including when a text path would work."""
    for func in module.functions:
        for block in func.blocks:
            for inst in block._instrs:
                assert inst._direct_record_id >= 0
                assert not inst.text or inst is raw_call
    with patch.object(ir.Module, "__str__", side_effect=AssertionError("rendered indexed IR")):
        graph = finish(module)
    assert module._direct_indexed_fallback_records == 0
    return graph


def _indexed_case(finish, *, eliminate):
    with _capture(True):
        module = ir.Module("uses")
        module.triple = "arm64-apple-darwin"
        i32 = ir.IntType(32)
        signature = ir.FunctionType(i32, [i32])
        observe = ir.Function(module, signature, name="observe")
        func = ir.Function(module, signature, name="f")
        builder = ir.IRBuilder(func.append_basic_block("entry"))
        live = builder.add(func.args[0], func.args[0], name="double")
        dead = live
        for index in range(17):
            dead = builder.mul(dead, dead, name=f"unused{index}")
        builder.call(observe, [live], name="ignored")
        builder.ret(live)
        parsed = _finish_indexed(finish, module)
        verify_parsed_module(parsed)
    restored = _round_trip(parsed)
    verify_parsed_module(restored)
    for graph in (parsed, restored):
        kernel = get_indexed_function_kernel(graph.functions[0])
        count = kernel.instruction_count(0)
        kinds = [PARSED_INSTRUCTION_KINDS[kernel.instruction_kind_id(0, i)]
                 for i in range(count)]
        assert kinds == ["binop"] * (1 if eliminate else 18) + ["call"], kinds
        assert kernel.instruction_use_count(0, 0) == 2
        assert kernel.instruction_use_id(0, 0, 0) == kernel.instruction_use_id(0, 0, 1)
        live_id = kernel.defined_value_id(0, 0)
        for index in range(1, count - 1):
            previous = kernel.defined_value_id(0, index - 1)
            assert kernel.instruction_use_count(0, index) == 2
            assert all(kernel.instruction_use_id(0, index, i) == previous for i in (0, 1))
        assert kernel.instruction_use_count(0, count - 1) == 1
        assert kernel.instruction_use_id(0, count - 1, 0) == live_id
        assert kernel.terminator_use_id(0, 0) == live_id
        assert kernel.value_is_used(live_id)
        assert not kernel.value_is_used(kernel.defined_value_id(0, count - 1))


def _protected_module(*, dead_prefix=False):
    """Live values and effects, with an optional dead chain before the error trigger."""
    module = ir.Module("protected")
    module.triple = "arm64-apple-darwin"
    i32 = ir.IntType(32)
    func = ir.Function(module, ir.FunctionType(i32, [i32, ir.PointerType(i32)]), name="f")
    x, out = func.args
    entry, left, right, error, join = [
        func.append_basic_block(name) for name in ("entry", "left", "right", "error", "join")
    ]
    b = ir.IRBuilder(entry)
    b.cbranch(b.icmp_signed("!=", x, ir.Constant(i32, 0)), left, right)
    b.position_at_end(left)
    saved = b.add(x, ir.Constant(i32, 3), name="error.only")
    failed = b.icmp_signed("<", x, ir.Constant(i32, 0), name="failed")
    assert ir.IRBuilder_try_inline_error_edge(b, failed, error, 42)
    product = b.mul(x, x, name="phi.only")
    b.store(x, out)
    b.load_volatile(out, name="volatile")
    b.fence("seq_cst")
    b.load_atomic(out, "acquire", 4, name="acquire")
    b.store_atomic(x, out, "release", 4)
    b.branch(join)
    b.position_at_end(right)
    b.branch(join)
    b.position_at_end(error)
    b.ret(saved)
    b.position_at_end(join)
    result = b.phi(i32, name="merged")
    result.add_incoming(product, left)
    result.add_incoming(x, right)
    b.ret(result)
    if dead_prefix:
        # Insert last so surviving SSA names match the independent reference.
        b.position_at_start(left)
        unused = b.mul(x, x, name="unused")
        b.sub(unused, x, name="discard")
    return module


def _protected_records(graph):
    """Compare semantic operands, flags and CFG edges independently of the codec."""
    assert len(graph.functions) == 1
    kernel = get_indexed_function_kernel(graph.functions[0])
    left = kernel.block_id("left")
    assert kernel.instruction_count(left) == 8, "lost a live value or effect"
    span = kernel.inline_error_edge_span(left)
    assert span.second == 1, "missing inline error edge"
    edge = span.first
    assert kernel.inline_error_edge_source_block(edge) == left
    assert kernel.inline_error_edge_trigger(edge) == 1, "wrong error trigger"
    assert kernel.inline_error_edge_target(edge) == kernel.block_id("error")
    assert kernel.inline_error_edge_source_line(edge) == 42, "lost error location"
    assert kernel.inline_error_edge_cleanup_plan(edge) == 0
    assert kernel.inline_error_edge_payload(edge) == -1
    assert kernel.inline_error_edge_condition(edge) == kernel.defined_value_id(left, 1)
    for index in range(3):
        assert kernel.value_is_used(kernel.defined_value_id(left, index)), "lost non-local use"
    assert kernel.instruction_is_volatile(left, 4)
    blocks = []
    for index in range(len(kernel.block_names)):
        block = kernel.diagnostic_block(index)
        blocks.append((block.name, block.phis, tuple(block.instructions), block.terminator))
    return blocks


def _indexed_preservation(finish, *, dead_prefix=False):
    with _capture(True):
        reference = _protected_module().direct_indexed_module()
        parsed = _finish_indexed(finish, _protected_module(dead_prefix=dead_prefix))
    expected = _protected_records(reference)
    assembly = emit_indexed_assembly(reference, optimize=False)
    for name, graph in (("direct", parsed), ("decoded", _round_trip(parsed))):
        assert _protected_records(graph) == expected, f"{name} changed a live value or effect"
        verify_parsed_module(graph)
        assert emit_indexed_assembly(graph, optimize=False) == assembly, f"{name} behavior differs"


def _indexed_uses(finish):
    _indexed_case(finish, eliminate=False)
    _indexed_preservation(finish)
    # Raw calls have to publish local IDs even without the parser's second pass.
    with _capture(True):
        module = ir.Module("callback")
        module.triple = "arm64-apple-darwin"
        i64 = ir.IntType(64)
        signature = ir.FunctionType(i64, [ir.PointerType(ir.IntType(8)), i64])
        fn = ir.Function(module, signature, name="apply")
        callback, x = fn.args
        callback.name, x.name = "callback", "x"
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        result = ir.IRBuilder_next_value(builder, "value", i64)
        record = ir.IRBuilder_emit_raw(builder, f"{result} = call i64 (i64) {callback}(i64 {x})")
        ir.IRBuilder_publish_direct_raw_call(
            builder, record, str(result), i64, str(callback), ("i64",), (str(x),),
        )
        builder.ret(result)
        parsed = _finish_indexed(finish, module, raw_call=record)
    for graph in (parsed, _round_trip(parsed)):
        verify_parsed_module(graph)
        kernel = get_indexed_function_kernel(graph.functions[0])
        header = kernel.call_header(kernel.instruction_call_id(0, 0))
        assert kernel.instruction_use_count(0, 0) == 2
        callee, argument = (kernel.instruction_use_id(0, 0, i) for i in range(2))
        assert kernel.call_arg(header.fourth).second == argument, "missing local argument ID"
        assert (kernel.value_name(callee), kernel.value_name(argument)) == ("callback", "x")

    # A function pointer and its argument remain live up to the jump.
    # With discretionary sibling calls disabled, only a requirement can
    # select the branch. The codec must preserve both the uses and the flag.
    with _capture(True):
        module = ir.Module("tail_callback")
        module.triple = "arm64-apple-darwin"
        fn = ir.Function(module, signature, name="apply")
        callback, x = fn.args
        callback.name, x.name = "callback", "x"
        builder = ir.IRBuilder(fn.append_basic_block("entry"))
        target = builder.bitcast(callback, ir.FunctionType(i64, [i64]).as_pointer())
        builder.ret_tail_call(target, [x])
        parsed = _finish_indexed(finish, module)
    for graph in (parsed, _round_trip(parsed)):
        verify_parsed_module(graph)
        kernel = get_indexed_function_kernel(graph.functions[0])
        last = kernel.instruction_count(0) - 1
        assert kernel.instruction_use_count(0, last) == 2
        assert kernel.instruction_use_id(0, last, 1) == kernel.value_id("x")
        assembly = emit_indexed_assembly(graph, optimize=False)
        assert [line.strip() for line in assembly.splitlines()].count("br x16") == 1, "lost required jump"


def _indexed_publication(generate):
    """Observe the first write of each instruction on actual compiler input."""
    from pcc.backend.self_backend_value_arena import CompilerIntArena

    assert generate is L1CodeGen._generate_initial_module, "use the ordinary worker"
    entry = Path(__file__).resolve().parents[1] / "pcc" / "__main__.py"
    first_writes = {}
    capture = ir.Module.direct_indexed_module
    append = CompilerIntArena.append4

    def observe(module):
        for fn in module.functions:
            builder = fn._direct_indexed_builder
            if builder is not None:
                first_writes[builder.seed.instruction_facts] = []

        def record(arena, dest, count, first, second):
            if arena in first_writes:
                first_writes[arena].append((dest, count, first, second))
            return append(arena, dest, count, first, second)

        with patch.object(CompilerIntArena, "append4", record):
            return capture(module)

    with _capture(True), patch.dict(os.environ, {"PCC_PYTHON_IR_PASSES": "off"}):
        typed = infer_module(parse_and_lift(entry.read_text(), str(entry), "__main__"))
        worker = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
        with patch.object(ir.Module, "direct_indexed_module", observe):
            assert not generate(worker), "unexpected text emission"
        direct = worker._direct_indexed_module
        assert direct is not None and worker.module._direct_indexed_fallback_records == 0
    verify_parsed_module(direct)
    decoded = _round_trip(direct)
    verify_parsed_module(decoded)
    assert [fn.name for fn in direct.functions] == [fn.name for fn in decoded.functions]
    operands = 0
    for fn, restored in zip(direct.functions, decoded.functions):
        kernel = get_indexed_function_kernel(fn)
        frozen = get_indexed_function_kernel(restored)
        written = first_writes[kernel.instruction_facts]
        assert len(written) == len(kernel.instruction_facts) // 4 == len(frozen.instruction_facts) // 4
        for index, initial in enumerate(written):
            fact = kernel.instruction_fact_by_id(index)
            assert initial == (fact.first, fact.second, fact.third, fact.fourth), (
                f"{fn.name} instruction {index} needed operand backpatching"
            )
            assert frozen.instruction_fact_by_id(index) == fact
            operands += fact.second
    assert operands > 0, "no compiler operand uses observed"


def _indexed_dce(finish):
    _indexed_case(finish, eliminate=True)
    _indexed_preservation(finish)
    _indexed_preservation(finish, dead_prefix=True)


def _reject(operation, *args):
    try:
        operation(*args)
    except ValueError as error:
        assert str(error), "provide an actionable diagnostic"
        return
    raise AssertionError(f"accepted invalid input {args!r}")


def _check_operation(phase, opcode, types, result_type):
    args = tuple(Operation("arg", dtype) for dtype in types)
    op = Operation(opcode, result_type, tuple(range(len(args))))
    if phase == "build":
        builder = Builder()
        for arg in args:
            builder.emit(arg)
        builder.emit(op)
    else:
        verify(Function(args + (op,), len(args)))


def _constraints(check):
    # The same declaration should serve construction and verification.
    for phase in ("build", "verify"):
        check(phase, "add", ("i32", "i32"), "i32")
        check(phase, "add", ("i64", "i64"), "i64")
        _reject(check, phase, "add", ("i32",), "i32")
        _reject(check, phase, "add", ("i32", "i64"), "i32")
        _reject(check, phase, "add", ("i32", "i32"), "i64")
        _reject(check, phase, "add", ("ptr", "ptr"), "ptr")


def _effects(allowed):
    for action in ("erase", "duplicate", "move"):
        assert allowed(action, "add i32 %a, %b") is True
        for operation in (
            "call void @py_decref(ptr %p)",
            "call void @unknown(ptr %p)",
            "load volatile i32, ptr %p",
            "store i32 %a, ptr %p",
            "fence seq_cst",
        ):
            assert allowed(action, operation) is False, (action, operation)


def _scalar_effects(allowed):
    for action in ("erase", "duplicate", "move"):
        assert allowed(action, "add") and not allowed(action, "arg")
        assert not allowed(action, "unknown")
    _reject(allowed, "unsupported", "add")


def _square():
    b = Builder()
    x = b.argument("i8")
    summed = b.binary("add", x, b.literal("i8", 0))
    return b.finish(b.binary("mul", summed, summed))


def _ssa(analyze):
    sites = analyze(_square())
    assert sites[2] == ((3, 0), (3, 1)) and sites[3] == ((None, 0),)
    _reject(analyze, Function((Operation("add", "i8", (0, 0)),), 0))


def _scalar_schedule(optimize):
    original = _square()
    result, events = optimize(original, ("identities", "identities"))
    assert [(e.name, e.changed) for e in events] == [
        ("identities", True), ("identities", False),
    ]
    assert result.operations[result.result].operands == (0, 0)
    assert uses(result)[0] == ((result.result, 0), (result.result, 1))
    assert original == _square()
    _reject(optimize, original, ("missing",))


def _scalar_execution(evaluate):
    original = _square()
    result, _ = run(original, ("identities",))
    for value in (0, 11, 255):
        assert evaluate(original, (value,)) == evaluate(result, (value,)) == value**2 % 256
    _reject(evaluate, original, ())


def _c_frontend(lower):
    # Only a proved unsigned lane may wrap modulo 2^32.
    function = lower("unsigned f(unsigned x) { return (x + 1u) * x; }")
    verify(function)
    assert [op.dtype for op in function.operations if op.opcode == "arg"] == ["i32"]
    assert function.operations[function.result].dtype == "i32"
    for x in (0, 6, 65537, 4294967295):
        assert execute(function, (x,)) == (x + 1) * x % (1 << 32)
    _check_cpu_paths(function)
    _reject(lower, "unsigned f(volatile unsigned *p) { return *p; }")


def _python_frontend(lower):
    signature = "import pcc\ndef f(x: pcc.i64) -> pcc.i64:\n"
    for increment in (1, 7):
        function = lower(signature + f"    return x + {increment}\n")
        verify(function)
        arguments = [op.dtype for op in function.operations if op.opcode == "arg"]
        result = function.operations[function.result]
        assert arguments == ["i64"] and result.dtype == "i64", "expected i64 -> i64"
        for x in (0, 41, 123, 255, 1 << 40, -1, (1 << 63) - 1):
            expected = (x + increment) % (1 << 64)
            assert execute(function, (x,)) == expected, f"wrong i64 addition {x} + {increment}"
        _check_cpu_paths(function)
    positional = lower(
        "import pcc\ndef f(x: pcc.i64, /, y: pcc.i64) -> pcc.i64:\n    return y - x\n"
    )
    assert execute(positional, (5, 47)) == 42, "the positional-only separator is not an operand"
    _check_cpu_paths(positional)
    # A scalar projection cannot discard observable work or narrow Python int.
    _reject(lower, signature + "    print(x)\n    return x + 1\n")
    _reject(lower, "def f(x: int) -> int:\n    return x + 1\n")
    # Only the pcc markers select a lane; a rebound i64 is Python int.
    _reject(lower, "class Local:\n    i64 = int\ndef f(x: Local.i64) -> Local.i64:\n    return x * 4\n")
    _reject(lower, "i64 = int\ndef f(x: i64) -> i64:\n    return x * 4\n")
    _reject(lower, "(i64 := int)\ndef f(x: i64) -> i64:\n    return x * 4\n")


_FOLD = """declare void @observe(i32)
define i32 @f(i32 %x) {
entry:
  %a = add i32 %x, 0
  %b = mul i32 %a, 1
  call void @observe(i32 %a)
  ret i32 %b
}
"""


def _rewrite(rewrite):
    result = rewrite(_FOLD)
    assert "call void @observe(i32 %x)" in result and "ret i32 %x" in result
    assert "%a" not in result and "%b" not in result
    assert rewrite(result) == result
    verify_ir_text(result)


def _schedule(run):
    source = _FOLD.replace("  ret", "  %dead = sub i32 %x, 2\n  ret")
    result, events = run(source, ("instsimplify", "dce", "dce"))
    assert [(e["pass"], e["changed"]) for e in events] == [
        ("instsimplify", True), ("dce", True), ("dce", False),
    ]
    assert "ret i32 %x" in result and "call void @observe(i32 %x)" in result
    assert "%dead" not in result
    verify_ir_text(result)
    _reject(run, source, ("missing-pass",))


def _interpret(execute):
    program = """define i8 @f(i1 %flag, i8 %x) {
entry:
  br i1 %flag, label %left, label %right
left:
  %sum = add i8 %x, 1
  br label %exit
right:
  br label %exit
exit:
  %result = phi i8 [ %sum, %left ], [ %x, %right ]
  ret i8 %result
}
"""
    assert execute(program, (1, 255), 32) == 0
    assert execute(program, (0, 255), 32) == 255
    _reject(execute, program, (1, 1), 1)
    _reject(execute, _FOLD, (1,), 32)


def _control_flow(lower):
    signature = "import pcc\ndef f(x: pcc.i64, n: pcc.i64) -> pcc.i64:\n"
    function = lower(signature + """    total: pcc.i64 = 1
    while n > 0:
        if x < 0:
            total = total - x
        else:
            total = total * x
        n = n - 1
        if total == 81:
            return total + n
    return total
""")
    verify(function)
    for x, n in ((3, 0), (3, 3), (3, 9), (-2, 5), (1 << 40, 2), (7, -1)):
        total, left, early = 1, n, None
        while left > 0:
            total = total - x if x < 0 else total * x
            left -= 1
            if total == 81:
                early = total + left
                break
        expected = (total if early is None else early) % (1 << 64)
        assert execute(function, (x, n)) == expected, f"f({x}, {n})"
        assert execute_ir(str(lower_cpu(function, "arm64-apple-darwin")), (x, n)) == expected
    assert len(uses(function)) == len(function.operations)
    optimized, _ = run(function, ("identities", "fold-constants"))
    assert execute(optimized, (3, 9)) == execute(function, (3, 9))
    _check_cpu_paths(function)
    _reject(execute, function, (0, 1 << 40))
    _reject(lower, signature + "    while n > 0:\n        y = x\n        n = n - 1\n    return y\n")
    _reject(lower, signature + "    if x > 0:\n        return n\n")
    _reject(lower, signature + "    while n > 0:\n        print(n)\n        n = n - 1\n    return x\n")


def _kernel_reference(execute):
    out = BufferParam("out", ScalarType.I32, rank=2, shape=(2, 3))
    fill = KernelOp("fill", ("out",), {"value": -7})
    func = KernelFunc("fill", params=(out,), body=(fill,))
    module = validate_kernel(KernelModule("matrix", funcs=(func,)))
    reference = execute(module)
    assert reference.outputs["out"] == ((-7, -7, -7), (-7, -7, -7))
    assert not reference.runtime_launch_executed
    invalid = KernelFunc("escape", params=([1, 2],), body=(fill,))
    _reject(validate_kernel, KernelModule("invalid", funcs=(invalid,)))


def _c_projection(source):
    # The existing C parser produces the translation unit; the frontend
    # owner projects its function ``f`` for the host target.
    return project_translation_unit_function(make_c_parser().parse(source, "c_input.c"), "f")


def _owned_schedule(text, names):
    # The dispatcher reports each finished step to its observer.
    events = []
    return run_owned_passes(text, list(names), observe=events.append), events


def _python_projection(source):
    # The existing parser and type checker produce the typed module; the
    # frontend owner projects its function ``f``.
    module = infer_module(parse_and_lift(source, "python_input.py", "python_input"))
    return project_module_function(module, "f")


def _dual_lowering(lower):
    for shape, value in (((2, 3), 17), ((1, 2), -4)):
        builder = Builder()
        source = builder.finish(builder.binary(
            "add", builder.literal("i32", value - 1), builder.literal("i32", 1),
        ))
        _reject(lower, source, shape)
        folded, events = run(source, ("fold-constants",))
        assert events[0].changed
        cpu = _check_cpu_paths(folded)
        assert f"ret i32 {value}" in cpu
        module = lower(folded, shape)
        expected = tuple((value,) * shape[1] for _ in range(shape[0]))
        validate_kernel(module)
        assert execute_static_fill_reference(module).outputs["out"] == expected


def _reference_execution(text, arguments, budget):
    return execute_ir(text, arguments, budget=budget)


def _runtime_calls(describe):
    """Exercise the declaration, polling policy and optimizer of the same calls."""
    from pcc.frontends.python.codegen.runtime_abi import declare_runtime
    from pcc.frontends.python.codegen.runtime_call_effects import (
        ENTRY_POLL_RUNTIME_FUNCTIONS, NO_SAFEPOINT_RUNTIME_FUNCTIONS,
    )

    with _capture(False):
        module = ir.Module("runtime_calls")
        module.triple = "arm64-apple-darwin"
        runtime = declare_runtime(module)
        i64, ptr = ir.IntType(64), ir.PointerType(ir.IntType(8))
        fn = ir.Function(module, ir.FunctionType(i64, [ptr]), name="probe")
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        arg, = fn.args
        calls = {
            "py_tuple_len": [arg], "py_err_occurred": [],
            "py_gc_get_count": [ir.Constant(ir.IntType(32), 0)],
            "py_set_len": [arg], "py_list_len": [arg], "py_decref": [arg],
        }
        for name, args in calls.items():
            b.call(runtime[name], args)
        b.ret(ir.Constant(i64, 0))
        text = str(module)
    # A readonly query need not be a verified, bounded leaf. A name alone
    # never gives permission to erase a call in an unrelated module.
    for name in (*calls, "pcc_gc_load_ptr", "pcc_worker_cpu_sampler_handler", "unknown"):
        facts = describe(name)
        assert facts.no_safepoint == (name in NO_SAFEPOINT_RUNTIME_FUNCTIONS), name
        assert facts.entry_poll == (name in ENTRY_POLL_RUNTIME_FUNCTIONS), name
        if name in runtime:
            assert set(runtime[name].attributes._attrs) == set(facts.attributes), name
    assert describe("py_tuple_len").no_safepoint
    assert not describe("py_err_occurred").no_safepoint
    assert describe("pcc_gc_load_ptr").entry_poll
    assert describe("py_decref").ownership == "release"
    assert describe("py_incref").ownership == "retain"
    assert not describe("unknown").attributes
    result = run_owned_passes(text, ["dce"])
    for name in calls:
        needle = "@" + name + "("
        assert text.count(needle) == 2, name
        expected = 1 if name in ("py_tuple_len", "py_err_occurred") else 2
        assert result.count(needle) == expected, f"wrong retained calls for {name}"
    assert not instruction_effects.permits("erase", "%r = call i64 @py_tuple_len(ptr %p)")


def _indexed_execution(evaluate):
    """Run the same values through both frontend projections and all three CPU forms."""
    programs = (
        (_python_projection(
            "import pcc\ndef f(x: pcc.i64, n: pcc.i64) -> pcc.i64:\n"
            "    while n > 0:\n        x = (x + 0) * 3\n        n = n - 1\n    return x\n"
        ), [((7, 0), 7), ((-5, 3), (-135) % (1 << 64)), ((1 << 62, 2), 1 << 62)]),
        (_c_projection("unsigned f(unsigned x) { return (x + 1u) * x; }"),
         [((5,), 30), ((0xffffffff,), 0), ((65536,), 65536)]),
    )
    for source, examples in programs:
        optimized, _ = run(source, ("identities", "fold-constants"))
        for fn in (source, optimized):
            text = _check_cpu_paths(fn)
            with _capture(True):
                direct = _finish_indexed(ir.Module.direct_indexed_module, lower_cpu(fn, "arm64-apple-darwin"))
            for graph in (direct, _round_trip(direct)):
                for args, expected in examples:
                    assert execute(fn, args) == execute_ir(text, args) == expected
                    assert evaluate(graph, args, 4096) == expected
                _reject(evaluate, graph, examples[0][0], 0)
    # A scalar graph can have transfers invisible in the ordinary terminators.
    # Never silently ignore an unsupported implicit exceptional edge.
    with _capture(True):
        module = ir.Module("conditional_error")
        module.triple = "arm64-apple-darwin"
        i32 = ir.IntType(32)
        fn = ir.Function(module, ir.FunctionType(i32, [i32]), name="guarded")
        b = ir.IRBuilder(fn.append_basic_block("entry"))
        error = fn.append_basic_block("error")
        condition = b.icmp_signed("<", fn.args[0], ir.Constant(i32, 0))
        assert ir.IRBuilder_try_inline_error_edge(b, condition, error, 9)
        b.ret(fn.args[0])
        b.position_at_end(error)
        b.ret(ir.Constant(i32, 42))
        direct = module.direct_indexed_module()
    for graph in (direct, _round_trip(direct)):
        verify_parsed_module(graph)
        for arg in (-1, 7):
            _reject(evaluate, graph, (arg,), 64)


def _python_consumer(generate):
    """Require ordinary codegen to consume the projected value, even under a test substitution."""
    assert generate is L1CodeGen.generate, "use the ordinary frontend entry point"
    source = (
        "import pcc\ndef f(x: pcc.i64) -> pcc.i64:\n    return x + 37\n"
        "def wide(x: int) -> int:\n    return x * 4\n"
    )
    finish = Builder.finish

    def substitute(builder, *args, **kwargs):
        original = finish(builder, *args, **kwargs)
        ops = tuple(replace(op, value=53) if op.opcode == "const" and op.value == 37 else op
                    for op in original.operations)
        return replace(original, operations=ops)

    for hook, expected, forbidden in ((finish, 37, 53), (substitute, 53, 37)):
        with _capture(False), patch.object(Builder, "finish", hook):
            typed = infer_module(parse_and_lift(source, "consumer.py", "consumer"))
            host = L1CodeGen(typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on")
            text = str(generate(host, typed))
        assert "define external ptr @user_consumer_wide(ptr " in text, "narrowed ordinary int"
        header = "define external i64 @user_consumer_f(i64 "
        assert header in text
        body = text.split(header, 1)[1].split("\n}", 1)[0]
        additions = [line for line in body.splitlines() if " = add i64 " in line]
        assert any(line.endswith(f", {expected}") for line in additions), "unused projection"
        assert not any(line.endswith(f", {forbidden}") for line in additions), "duplicate lowering"


def _kernel_map(lower):
    """Go beyond a constant fill. Compare each input lane with the scalar interpreter."""
    from pcc.kernel_ir.cpu_reference import execute_static_indexed_reference

    b = Builder()
    x = b.argument("i32")
    shifted = b.binary("sub", x, b.literal("i32", 2))
    fn = b.finish(b.binary("mul", shifted, x))

    def compare(function, data):
        shape = (len(data), len(data[0]))
        expected = tuple(tuple(execute(function, (v,)) for v in row) for row in data)
        module = lower(function, shape)
        validate_kernel(module)
        result = execute_static_indexed_reference(module, {"src": data})
        bits = tuple(tuple(v & 0xffffffff for v in row) for row in result.outputs["out"])
        assert bits == expected and not result.runtime_launch_executed

    for rows, cols in ((1, 1), (2, 3), (3, 11)):
        compare(fn, tuple(tuple(row * cols + col - 3 for col in range(cols)) for row in range(rows)))
    # Reuse an actual frontend projection. The signed buffer carries the same
    # 32 bits as the C unsigned lane, including overflowing sums and products.
    projected = _c_projection("unsigned f(unsigned x) { return (x + 1u) * x; }")
    compare(projected, ((0, -1, 65537), (-2147483648, 2147483647, 3)))
    for shape in ((0, 4), (1, 1 << 32), (True, 1)):
        _reject(lower, fn, shape)
    b = Builder()
    _reject(lower, b.finish(b.binary("add", b.argument("i32"), b.argument("i32"))), (1, 1))
    _reject(lower, _python_projection(
        "import pcc\ndef f(x: pcc.i64) -> pcc.i64:\n    return x + 1\n"
    ), (2, 3))


@dataclass(frozen=True)
class Case:
    name: str
    check: Callable
    adapter: Callable | None = None
    owner: str = ""
    requires: tuple[str, ...] = ()
    defer_reason: str = ""


CASES = (
    Case("constraints", _constraints, _check_operation),
    Case("ssa", _ssa, uses),
    Case("scalar-effects", _scalar_effects, permits),
    Case("scalar-schedule", _scalar_schedule, run),
    Case("scalar-execution", _scalar_execution, execute),
    Case("dual-lowering", _dual_lowering, lower_fill),
    Case("text-rewrite", _rewrite, lambda text: run_owned_passes(text, ["instsimplify"])),
    Case("text-dce", _text_dce, lambda text: run_owned_passes(text, ["dce"])),
    Case("indexed-uses", _indexed_uses, ir.Module.direct_indexed_module),
    Case("kernel-reference", _kernel_reference, execute_static_fill_reference),
    Case("python-input", _python_frontend, _python_projection, owner="pcc/frontends/python",
         requires=("constraints", "scalar-execution")),
    Case("c-input", _c_frontend, _c_projection, owner="pcc/frontends/c",
         requires=("constraints", "scalar-execution")),
    Case("effects", _effects, instruction_effects.permits, owner="pcc/analysis/ownership",
         requires=("scalar-effects",)),
    Case("schedule", _schedule, _owned_schedule, owner="pcc/frontends/python/compiled_owned_passes.py",
         requires=("scalar-schedule", "text-rewrite")),
    Case("interpret", _interpret, _reference_execution, owner="pcc/ir/structured/interpreter.py",
         requires=("ssa", "scalar-execution")),
    Case("control-flow", _control_flow, _python_projection, owner="pcc/ir/structured",
         requires=("constraints", "ssa", "scalar-execution", "python-input")),
    Case("runtime-calls", _runtime_calls, runtime_call, owner="pcc/analysis/ownership",
         requires=("effects", "text-dce")),
    Case("indexed-execution", _indexed_execution,
         lambda graph, args, budget: execute_indexed(graph, args, budget=budget),
         owner="pcc/ir/structured/interpreter.py",
         requires=("interpret", "control-flow", "c-input", "indexed-uses")),
    Case("python-consumer", _python_consumer, L1CodeGen.generate, owner="pcc/frontends/python",
         requires=("runtime-calls", "indexed-execution", "python-input")),
    Case("kernel-map", _kernel_map, lower_map, owner="pcc/ir/structured/kernel.py",
         requires=("indexed-execution", "kernel-reference", "dual-lowering")),
    Case("indexed-publication", _indexed_publication, L1CodeGen._generate_initial_module,
         owner="pcc/ir/direct_indexed_kernel.py",
         requires=("indexed-uses", "indexed-execution", "python-consumer")),
    Case("indexed-dce", _indexed_dce, owner="pcc/ir/direct_indexed_kernel.py",
         requires=("runtime-calls", "indexed-execution", "indexed-uses"),
         defer_reason="measure a material opportunity on current compiler inputs first"),
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="show bindings without running them")
    mode.add_argument("--current", action="store_true", help="exercise all bound checks")
    mode.add_argument("--next", action="store_true", help="verify bindings and select the next case")
    mode.add_argument("--check-round", nargs=2, metavar=("BASE", "CASE"),
                      help="require a new capability or a reproduced repair since a trusted Git commit")
    parser.add_argument("names", nargs="*")
    args = parser.parse_args(argv)
    if not __debug__:
        parser.error("run without -O so the acceptance checks execute")
    if (args.current or args.next or args.check_round) and args.names:
        parser.error("this mode checks the entire baseline")
    known = {case.name for case in CASES}
    if len(known) != len(CASES):
        parser.error("duplicate architecture case")
    unknown = set(args.check_round[1:] if args.check_round else args.names) - known
    if unknown:
        parser.error("unknown case " + ", ".join(sorted(unknown)))
    status = 0
    bound = {case.name for case in CASES if case.adapter is not None}
    passed = set()
    failures = []
    for case in CASES:
        if args.names and case.name not in args.names:
            continue
        if case.adapter is None:
            if args.current or args.next or args.check_round:
                continue
            print("PENDING", case.name, case.owner, "requires", *case.requires)
            if not args.list and status == 0:
                status = 2
        elif args.list:
            print("BOUND", case.name)
        else:
            try:
                available = bound if args.names else passed
                missing = [key for key in case.requires if key not in available]
                if missing:
                    raise ValueError("missing prerequisites " + ", ".join(missing))
                case.check(case.adapter)
            except Exception as error:
                print("FAIL", case.name, type(error).__name__, str(error))
                failures.append(case.name)
                status = 1
            else:
                passed.add(case.name)
                print("PASS", case.name)
    if args.check_round:
        base, name = args.check_round
        if failures:
            return 1
        if name not in passed:
            print("PENDING", name, "cannot complete a round")
            return 1
        from tests.ir_round import check_round

        try:
            check_round(base, name, CASES)
        except Exception as error:
            print("FAIL round", name, type(error).__name__, str(error))
            return 1
    if args.next:
        if failures:
            print("REPAIR", failures[0])
        else:
            pending = [case for case in CASES if case.adapter is None]
            eligible = [case for case in pending if passed.issuperset(case.requires)]
            ready = [case for case in eligible if not case.defer_reason]
            for case in eligible:
                if case.defer_reason:
                    print("DEFER", case.name, case.defer_reason)
            for case in ready:
                print("READY", case.name, case.owner)
            if ready:
                print("NEXT", ready[0].name, ready[0].owner)
            elif eligible:
                print("REVIEW-GOALS docs/design/pcc-ir-optimization.md#independent-work-and-integration-order")
            elif pending:
                print("BLOCKED", pending[0].name, "requires", *pending[0].requires)
                status = 2
            else:
                print("HOST-COMPLETE")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
