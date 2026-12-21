"""Checks for the opt-in typed IR boundary in docs/design/pcc-ir-optimization.md."""

import pytest

from pcc.ir.structured.model import Builder, Function, Operation, verify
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
