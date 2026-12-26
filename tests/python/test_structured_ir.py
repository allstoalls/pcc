"""Checks for the opt-in typed IR boundary in docs/design/pcc-ir-optimization.md."""

import pytest

from pcc.ir.structured.model import (
    COMPARISONS, Block, Builder, Edge, Function, Operation, verify,
)
from pcc.ir.structured.uses import uses


def test_use_sites_include_both_operands_and_return():
    builder = Builder()
    x = builder.argument("i32")
    y = builder.binary("add", x, x)
    function = builder.finish(y)
    assert uses(function) == (((y, 0), (y, 1)), ((None, 0),))
    with pytest.raises(ValueError, match="type"):
        builder.binary("mul", x, builder.literal("i64", 1))
    with pytest.raises(ValueError, match="type"):
        verify(Function((Operation("arg", "i32"), Operation("add", "i64", (0, 0))), 1))


def test_rewrite_updates_duplicate_uses_and_preserves_wrapping_arithmetic():
    from pcc.ir.structured.interpreter import execute
    from pcc.ir.structured.passes import run

    b = Builder()
    x = b.argument("i8")
    identity = b.binary("add", x, b.literal("i8", 0))
    source = b.finish(b.binary("mul", identity, identity))
    optimized, events = run(source, ("identities", "identities"))
    assert [event.changed for event in events] == [True, False]
    assert optimized.operations[optimized.result].operands == (x, x)
    assert uses(optimized)[x] == ((optimized.result, 0), (optimized.result, 1))
    assert source.operations[source.result].operands == (identity, identity)
    for value in (-1, 0, 9, 200, 255):
        assert execute(source, (value,)) == execute(optimized, (value,)) == value**2 % 256
    with pytest.raises(ValueError, match="budget"):
        execute(source, (1,), budget=1)
    with pytest.raises(ValueError, match="pass"):
        run(source, ("unknown",))


def test_constant_expression_reaches_both_existing_backends():
    from pcc.ir.structured.cpu import lower_cpu
    from pcc.ir.structured.kernel import lower_fill
    from pcc.ir.structured.passes import run
    from pcc.kernel_ir.cpu_reference import execute_static_fill_reference
    from pcc.kernel_ir.metal_finalize import emit_metal_source
    from tests.owned_ir_validation import verify_ir_text

    b = Builder()
    source = b.finish(b.binary("mul", b.literal("i32", 6), b.literal("i32", 7)))
    with pytest.raises(ValueError, match="constant"):
        lower_fill(source, (2, 3))
    result, events = run(source, ("fold-constants",))
    assert events[0].changed
    cpu = lower_cpu(result, "arm64-apple-darwin")
    verify_ir_text(str(cpu))
    assert "ret i32 42" in str(cpu)
    kernel = lower_fill(result, (2, 3))
    assert execute_static_fill_reference(kernel).outputs["out"] == ((42, 42, 42),) * 2
    source_text = emit_metal_source(kernel)
    assert "out[gid]" in source_text and "42" in source_text and "6u" in source_text
    for bad_shape in ((0, 1), (True, 3), (1,), (1 << 30, 32)):
        with pytest.raises(ValueError, match="shape"):
            lower_fill(result, bad_shape)


@pytest.mark.parametrize("width", (8, 16, 32, 64))
@pytest.mark.parametrize("opcode", ("add", "sub", "mul"))
def test_folding_matches_fixed_width_reference(width, opcode):
    from pcc.ir.structured.interpreter import execute
    from pcc.ir.structured.passes import run

    dtype = f"i{width}"
    b = Builder()
    left = b.literal(dtype, (1 << width) - 1)
    right = b.literal(dtype, 3)
    source = b.finish(b.binary(opcode, left, right))
    result, events = run(source, ("fold-constants", "fold-constants"))
    assert [event.changed for event in events] == [True, False]
    assert result.operations[result.result].value == execute(source, ())
    assert execute(source, ()) == execute(result, ())


def test_bad_replacements_cannot_escape_the_rewriter():
    from pcc.ir.structured.rewrite import rewrite

    b = Builder()
    wide = b.argument("i64")
    x = b.argument("i32")
    source = b.finish(b.binary("add", x, x))
    for invalid in (wide, -1, 9, Operation("arg", "i32"), Operation("call", "i32")):
        with pytest.raises(ValueError, match="replacement"):
            rewrite(source, lambda op, defs: invalid)
    assert source.operations[source.result] == Operation("add", "i32", (x, x))


def test_unknown_operations_and_invalid_constants_stop_before_lowering():
    b = Builder()
    for op in (
        Operation("call", "i32"), Operation("const", "i32", value=True),
        Operation("const", "i8", value=256), Operation("const", "i8", value=-129),
        Operation("arg", "object"), Operation("mul", "i32", (0, 1)),
    ):
        with pytest.raises(ValueError):
            b.emit(op)
    assert b.literal("i32", 1) == 0
    with pytest.raises(ValueError):
        b.argument("i32")


def _power():
    """x to the power n by repeated multiplication, for an unsigned n."""
    b = Builder()
    x, n = b.argument("i32"), b.argument("i32")
    one = b.literal("i32", 1)
    left, total = b.begin("i32", "i32")
    more = b.compare("ne", left, b.literal("i32", 0))
    b.begin()
    product = b.binary("mul", total, b.binary("add", x, b.literal("i32", 0)))
    rest = b.binary("sub", left, one)
    b.begin()
    b.ret(3, total)
    b.jump(0, 1, n, one)
    b.branch(1, more, Edge(2), Edge(3))
    b.jump(2, 1, rest, product)
    return b.finish()


def test_expression_embedding_refuses_incompatible_inputs_before_emission():
    from pcc.ir import ir
    from pcc.ir.structured.cpu import emit_expression

    module = ir.Module("embedding")
    i32 = ir.IntType(32)
    fn = ir.Function(module, ir.FunctionType(i32, [i32]), name="caller")
    b = ir.IRBuilder(fn.append_basic_block("entry"))
    source = Builder()
    x = source.argument("i32")
    expression = source.finish(source.binary("mul", x, x))
    with pytest.raises(ValueError, match="single block"):
        emit_expression(_power(), b, [fn.args[0], fn.args[0]])
    with pytest.raises(ValueError, match="count"):
        emit_expression(expression, b, [])
    with pytest.raises(ValueError, match="i32"):
        emit_expression(expression, b, [ir.Constant(ir.IntType(64), 1)])
    assert not b.block.instructions
    value = emit_expression(expression, b, fn.args)
    assert [inst.opname for inst in b.block.instructions] == ["mul"]
    b.ret(value)


def test_a_loop_keeps_its_edges_through_rewriting_and_lowering():
    from pcc.ir.structured.cpu import lower_cpu
    from pcc.ir.structured.interpreter import execute, execute_ir
    from pcc.ir.structured.passes import run

    source = _power()
    optimized, events = run(source, ("identities", "identities"))
    assert [event.changed for event in events] == [True, False]
    assert len(optimized.operations) == len(source.operations) - 1
    text = str(lower_cpu(optimized, "arm64-apple-darwin"))
    for x, n in ((3, 0), (3, 5), (0xFFFFFFFF, 7), (65537, 4)):
        expected = pow(x, n, 1 << 32)
        assert execute(source, (x, n)) == execute(optimized, (x, n)) == expected
        assert execute_ir(text, (x, n)) == expected
    # Exits are users too: the header parameter leaves the loop and is returned.
    left, total = 3, 4
    assert uses(source)[left] == ((6, 0), (10, 0))
    assert uses(source)[total] == ((9, 0), (~3, 0))
    assert uses(source)[2] == ((10, 1), (~0, 1))
    assert uses(source)[6] == ((~1, 0),)
    with pytest.raises(ValueError, match="budget"):
        execute(source, (3, 1 << 30), budget=1000)


def test_an_edge_reads_every_argument_before_it_writes_a_parameter():
    from pcc.ir.structured.cpu import lower_cpu
    from pcc.ir.structured.interpreter import execute, execute_ir

    b = Builder()
    x, y, n = (b.argument("i8") for _ in range(3))
    first, second, left = b.begin("i8", "i8", "i8")
    zero = b.literal("i8", 0)
    done = b.compare("eq", left, zero)
    b.begin()
    rest = b.binary("sub", left, b.literal("i8", 1))
    b.begin()
    b.jump(0, 1, x, y, n)
    b.branch(1, done, Edge(3), Edge(2))
    b.jump(2, 1, second, first, rest)
    function = b.finish(b.binary("sub", first, second))
    text = str(lower_cpu(function, "arm64-apple-darwin"))
    for n in range(3):
        expected = (9 - 4 if n % 2 == 0 else 4 - 9) & 255
        assert execute(function, (9, 4, n)) == execute_ir(text, (9, 4, n)) == expected


@pytest.mark.parametrize("predicate", COMPARISONS)
def test_comparisons_agree_across_folding_execution_and_lowering(predicate):
    from pcc.ir.structured.cpu import lower_cpu
    from pcc.ir.structured.interpreter import execute, execute_ir
    from pcc.ir.structured.passes import run

    for left, right in ((0, 0), (1, 2), (2, 1), (255, 1), (127, 128), (-1, 255)):
        b = Builder()
        condition = b.compare(predicate, b.literal("i8", left), b.literal("i8", right))
        b.begin()
        b.ret(1, b.literal("i8", 1))
        b.begin()
        b.ret(2, b.literal("i8", 0))
        b.branch(0, condition, Edge(1), Edge(2))
        source = b.finish()
        folded, events = run(source, ("fold-constants",))
        assert events[0].changed and folded.operations[2].opcode == "const"
        signed = [(v & 255) - (256 if v & 128 and predicate[0] == "s" else 0) for v in (left, right)]
        relation = {"eq": "==", "ne": "!=", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}
        expected = int(eval(f"{signed[0]} {relation[predicate[-2:]]} {signed[1]}"))
        for function in (source, folded):
            assert execute(function, ()) == expected
            assert execute_ir(str(lower_cpu(function, "arm64-apple-darwin")), ()) == expected


def test_verification_refuses_malformed_control_flow():
    good = _power()
    ops, blocks = good.operations, good.blocks
    entry, header, body, last = blocks

    def broken(index, block):
        return Function(ops, None, (*blocks[:index], block, *blocks[index + 1:]))

    swapped = Function((*ops[:3], Operation("add", "i32", (0, 0)), *ops[4:]), None, blocks)
    split = Builder()
    condition = split.compare("eq", split.literal("i8", 1), split.literal("i8", 1))
    split.begin()
    split.begin()
    split.ret(1, 1)
    split.ret(2, 0)
    cases = {
        "result": Function(ops, 0, blocks),
        "single block": Function(ops[:3], None, (Block(3, 0),)),
        "outside": broken(1, Block(2, header.value, header.edges)),
        "last block": Function((*ops, Operation("const", "i32", value=1)), None, blocks),
        "precede the body": Function((*ops[:7], Operation("arg", "i32"), *ops[8:]), None, blocks),
        "start a block": swapped,
        "needs a return": broken(1, Block(header.end, header.value, header.edges * 2)),
        "fit its exit": broken(2, Block(body.end, 4, body.edges)),
        "test an i1": broken(1, Block(header.end, 3, header.edges)),
        "return an integer": broken(3, Block(last.end, 6)),
        "invalid target": broken(2, Block(body.end, None, (Edge(0, (0, 0)),))),
        "passes": broken(2, Block(body.end, None, (Edge(1, (10,)),))),
        "one block twice": broken(1, Block(header.end, 6, (Edge(2), Edge(2)))),
        "unreachable": broken(1, Block(header.end, None, (Edge(3),))),
        "earlier SSA": broken(0, Block(entry.end, None, (Edge(1, (1, 9)),))),
        # The product exists only after the loop body has run.
        "dominate": broken(3, Block(last.end, 9)),
    }
    for message, function in cases.items():
        with pytest.raises(ValueError, match=message):
            verify(function)
    with pytest.raises(ValueError, match="entry block"):
        verify(Function((Operation("arg", "i8"), Operation("arg", "i8")), None, (
            Block(1, None, (Edge(1),)), Block(2, 1),
        )))
    with pytest.raises(ValueError, match="never returns"):
        verify(Function((Operation("arg", "i8"),), None, (
            Block(1, None, (Edge(1),)), Block(1, None, (Edge(1),)),
        )))
    with pytest.raises(ValueError, match="no exit"):
        split.finish()
    split.branch(0, condition, Edge(1), Edge(2))
    verify(split.finish())
    with pytest.raises(ValueError, match="already has an exit"):
        split.literal("i8", 1)
    with pytest.raises(ValueError, match="begin declares"):
        split.emit(Operation("param", "i8"))
    returns = Builder()
    condition = returns.compare("eq", returns.literal("i8", 1), returns.literal("i8", 1))
    returns.begin()
    returns.ret(1, returns.literal("i8", 1))
    returns.begin()
    returns.ret(2, returns.literal("i16", 1))
    returns.branch(0, condition, Edge(1), Edge(2))
    with pytest.raises(ValueError, match="both i8 and i16"):
        returns.finish()


def test_kernel_fill_and_scalar_types_refuse_conditions():
    from pcc.ir.structured.kernel import lower_fill

    with pytest.raises(ValueError, match="control flow"):
        lower_fill(_power(), (2, 3))
    b = Builder()
    flag = b.literal("i1", 1)
    for op in (
        Operation("arg", "i1"), Operation("add", "i1", (flag, flag)),
        Operation("eq", "i1", (flag, flag)), Operation("eq", "i8", (flag, flag)),
    ):
        with pytest.raises(ValueError, match="type"):
            b.emit(op)
