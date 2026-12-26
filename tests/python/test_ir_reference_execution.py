"""Reference execution of IR with control flow, and passes compared with it.

LLVM Language Reference: poison flags, shifts by the width or more, division
and the parallel evaluation of PHI nodes. Expected values are written out
here. tests/python/test_ir_metamorph.py compares the same programs with
native execution.
"""

import random

import pytest

from pcc.frontends.python.compiled_owned_passes import run_owned_passes
from pcc.ir.structured.cpu import lower_cpu
from pcc.ir.structured.interpreter import execute, execute_indexed, execute_ir
from pcc.ir.structured.model import Builder
from tests.ir_programs import inputs, program, through_slots
from tests.owned_ir_validation import verify_ir_text


def _function(body, header="define i8 @f(i8 %x, i8 %y)"):
    return f"{header} {{\nentry:\n{body}\n}}\n"


def _expression(text):
    return _function(f"  %r = {text}\n  ret i8 %r")


@pytest.mark.parametrize("expression,x,y,expected", [
    ("add i8 %x, %y", 200, 100, 44), ("add nuw i8 %x, %y", 200, 55, 255),
    ("sub nsw i8 %x, %y", -100, 28, 128), ("mul nsw i8 %x, %y", -2, 64, 128),
    ("shl nsw i8 %x, %y", -1, 7, 128), ("lshr i8 %x, %y", 128, 7, 1),
    ("ashr i8 %x, %y", 128, 7, 255), ("ashr exact i8 %x, 2", 0xF4, 0, 0xFD),
    ("udiv i8 %x, %y", 251, 3, 83), ("sdiv i8 %x, %y", -5, 3, 255),
    ("urem i8 %x, %y", 251, 3, 2), ("srem i8 %x, %y", -5, 3, 254),
    ("srem i8 %x, %y", 5, -3, 2), ("sdiv exact i8 %x, %y", -6, 3, 254),
    ("or disjoint i8 %x, %y", 0xF0, 0x0F, 255), ("xor i8 %x, -1", 0x5A, 0, 0xA5),
    ("select i1 true, i8 %x, i8 poison", 7, 0, 7), ("freeze i8 %x", 9, 0, 9),
])
def test_operations_produce_wrapped_bits(expression, x, y, expected):
    assert execute_ir(_expression(expression), (x, y)) == expected


@pytest.mark.parametrize("expression,x,y", [
    ("add nuw i8 %x, %y", 200, 56), ("add nsw i8 %x, %y", 127, 1),
    ("sub nuw i8 %x, %y", 0, 1), ("sub nsw i8 %x, %y", -128, 1),
    ("mul nuw i8 %x, %y", 16, 16), ("mul nsw i8 %x, %y", 16, 8),
    ("shl i8 %x, %y", 1, 8), ("lshr i8 %x, %y", 1, 255), ("ashr i8 %x, %y", 1, 8),
    ("shl nuw i8 %x, %y", 128, 1), ("shl nsw i8 %x, %y", 64, 1),
    ("lshr exact i8 %x, 1", 3, 0), ("ashr exact i8 %x, 1", 3, 0),
    ("udiv exact i8 %x, %y", 7, 2), ("sdiv exact i8 %x, %y", -7, 2),
    ("or disjoint i8 %x, %y", 3, 1), ("add i8 %x, undef", 0, 0),
    ("freeze i8 poison", 0, 0), ("select i1 undef, i8 %x, i8 %y", 1, 1),
])
def test_poison_reaches_the_result_and_is_refused(expression, x, y):
    with pytest.raises(ValueError, match="result .* no determined value"):
        execute_ir(_expression(expression), (x, y))
    # The same operation without a use of its result has no effect.
    unused = _function(f"  %r = {expression}\n  ret i8 %y")
    assert execute_ir(unused, (x, y)) == y & 0xFF


@pytest.mark.parametrize("expression,x,y", [
    ("udiv i8 %x, %y", 1, 0), ("srem i8 %x, %y", 1, 0), ("sdiv i8 %x, %y", -128, -1),
    ("srem i8 %x, %y", -128, -1), ("urem i8 %x, poison", 1, 1),
])
def test_undefined_division_stops_even_when_it_is_unused(expression, x, y):
    with pytest.raises(ValueError, match="by zero|overflows"):
        execute_ir(_function(f"  %r = {expression}\n  ret i8 %y"), (x, y))


@pytest.mark.parametrize("predicate,expected", [
    ("eq", 0), ("ne", 1), ("ult", 0), ("ule", 0), ("ugt", 1), ("uge", 1),
    ("slt", 1), ("sle", 1), ("sgt", 0), ("sge", 0),
])
def test_compares_and_casts_use_the_declared_width(predicate, expected):
    text = _function(
        f"  %c = icmp {predicate} i8 %x, %y\n  %s = sext i1 %c to i8\n"
        "  %z = zext i1 %c to i16\n  %t = trunc i16 %z to i8\n"
        "  %r = add i8 %s, %t\n  %q = or i8 %r, %t\n  ret i8 %q"
    )
    assert execute_ir(text, (200, 100)) == expected


_SWAP = """define i32 @f(i32 %n) {
entry:
  br label %loop
loop:
  %a = phi i32 [ 1, %entry ], [ %b, %loop ]
  %b = phi i32 [ 2, %entry ], [ %a, %loop ]
  %i = phi i32 [ 0, %entry ], [ %next, %loop ]
  %next = add i32 %i, 1
  %again = icmp ult i32 %next, %n
  br i1 %again, label %loop, label %exit
exit:
  %tens = mul i32 %a, 10
  %r = add i32 %tens, %b
  ret i32 %r
}
"""


def test_phis_read_their_edge_together_and_the_budget_is_exact():
    assert [execute_ir(_SWAP, (n,)) for n in (1, 2, 3)] == [12, 21, 12]
    # One entry branch, six steps for each iteration and three in the exit.
    assert execute_ir(_SWAP, (3,), budget=1 + 3 * 6 + 3) == 12
    with pytest.raises(ValueError, match="budget"):
        execute_ir(_SWAP, (3,), budget=1 + 3 * 6 + 2)
    with pytest.raises(ValueError, match="budget"):
        execute_ir("define i8 @f() {\nentry:\n  br label %spin\nspin:\n  br label %spin\n}\n", ())


def test_indexed_execution_needs_no_text_and_preserves_parallel_phis(monkeypatch):
    from pcc.ir.structured import interpreter
    from tests.ir_evolution import _round_trip

    parsed = verify_ir_text(_SWAP)
    decoded = _round_trip(parsed)

    def no_parser(*args, **kwargs):
        pytest.fail("reparsed text during indexed execution")

    monkeypatch.setattr(interpreter, "parse_self_backend_module", no_parser)
    for graph in (parsed, decoded):
        run = interpreter.execute_indexed
        assert [run(graph, (n,)) for n in (1, 2, 3)] == [12, 21, 12]
        assert run(graph, (3,), budget=22) == 12
        with pytest.raises(ValueError, match="budget"):
            run(graph, (3,), budget=21)


def test_switch_matches_bits_and_numbered_names_are_not_literals():
    text = """define i8 @f(i8 %0) {
  switch i8 %0, label %4 [ i8 -1, label %2 i8 1, label %3 ]
2:
  br label %4
3:
  br label %4
4:
  %5 = phi i8 [ 1, %1 ], [ 2, %2 ], [ %0, %3 ]
  %6 = add i8 %5, 5
  ret i8 %6
}
"""
    assert [execute_ir(text, (value,)) for value in (255, 1, 0)] == [7, 6, 6]


@pytest.mark.parametrize("text,message", [
    (_function("  br i1 undef, label %a, label %a\na:\n  ret i8 %x"), "branch .* determined"),
    (_function("  switch i8 poison, label %a [ i8 1, label %a ]\na:\n  ret i8 %x"),
     "branch .* determined"),
    (_function("  unreachable"), "unreachable"),
    (_function("  ret i8 %missing"), "undefined value"),
    (_function("  %p = phi i8 [ 1, %entry ]\n  ret i8 %p"), "phi"),
    (_function("  ret i8 256"), "literal 256 outside i8"),
    (_function("  ret i8 true"), "constant 'true'"),
    (_function("  %z = zext nneg i8 %x to i32\n  ret i8 %x"), "zext nneg"),
    (_function("  %z = trunc nuw i8 %x to i1\n  ret i8 %x"), "trunc nuw"),
    (_function("  %z = icmp samesign ult i8 %x, 3\n  ret i8 %x"), "samesign"),
    (_function("  %w = add i128 1, 2\n  ret i8 %x"), "above i64"),
    (_function("  ret i8 %x", "define range(i8 0, 4) i8 @f(i8 %x, i8 %y)"), "range"),
    (_function("  %s = alloca i8\n  ret i8 %x"), "alloca"),
    (_function("  %b = bitcast i8 %x to i8\n  ret i8 %b"), "cast bitcast"),
    (_function("  switch i8 %x, label %a [ i8 -1, label %a i8 255, label %b ]\n"
               "a:\n  ret i8 1\nb:\n  ret i8 2"), "repeats a case"),
    ("define float @f(i8 %x, i8 %y) {\nentry:\n  ret float 1.0\n}\n", "float|fp"),
    ("define void @f(i8 %x, i8 %y) {\nentry:\n  ret void\n}\n", "ret_void"),
    ("declare i8 @f(i8, i8)\n", "expected one definition, found 0"),
    ("not IR", "expected one definition, found 0"),
])
def test_unsupported_and_invalid_input_is_refused(text, message):
    with pytest.raises(ValueError, match=message):
        execute_ir(text, (1, 2))


def test_unsupported_calls_are_refused_on_paths_that_do_not_run():
    text = """declare i8 @other(i8)
define i8 @f(i1 %flag, i8 %x) {
entry:
  br i1 %flag, label %calls, label %exit
calls:
  %r = call i8 @other(i8 %x)
  br label %exit
exit:
  ret i8 %x
}
"""
    from tests.ir_evolution import _round_trip

    decoded = _round_trip(verify_ir_text(text))
    for flag in (0, 1):
        with pytest.raises(ValueError, match="call other"):
            execute_ir(text, (flag, 1))
        with pytest.raises(ValueError, match="call other"):
            execute_indexed(decoded, (flag, 1))


def test_arguments_and_the_definition_are_checked():
    text = _expression("add i8 %x, %y")
    for arguments in ((1,), (1, 2, 3), (1, 256), (1, -129), (1, True), (1, 1.0)):
        with pytest.raises(ValueError, match="argument"):
            execute_ir(text, arguments)
    both = text + _expression("mul i8 %x, %y").replace("@f", "@g")
    with pytest.raises(ValueError, match="found 2"):
        execute_ir(both, (3, 5))
    assert (execute_ir(both, (3, 5), name="f"), execute_ir(both, (3, 5), name="g")) == (8, 15)
    parsed = verify_ir_text(both)
    assert execute_indexed(parsed, (3, 5), name="g") == 15
    with pytest.raises(ValueError, match="found 2"):
        execute_indexed(parsed, (3, 5))
    with pytest.raises(ValueError, match="found 0"):
        execute_indexed(parsed, (3, 5), name="missing")


def test_structured_functions_agree_after_lowering():
    from tests.ir_evolution import _capture, _round_trip

    builder = Builder()
    x = builder.argument("i16")
    scaled = builder.binary("mul", builder.binary("sub", x, builder.literal("i16", 9)), x)
    function = builder.finish(builder.binary("add", scaled, x))
    with _capture(False):
        text = str(lower_cpu(function, "arm64-apple-darwin"))
    with _capture(True):
        direct = lower_cpu(function, "arm64-apple-darwin").direct_indexed_module()
    decoded = _round_trip(direct)
    for value in (0, 3, 255, 65535, -32768):
        expected = (value * value - 8 * value) % 65536
        assert execute(function, (value,)) == execute_ir(text, (value,)) == expected
        for graph in (direct, decoded):
            assert execute_indexed(graph, (value,)) == expected
    with pytest.raises(ValueError, match="argument"):
        execute_indexed(decoded, (65536,))


_DIAMOND = "a:\n  br label %b\nb:\n  ret i8 %x"
_REGRESSIONS = {
    # The switch had no successors, so its targets were deleted.
    "switch-targets": ("simplifycfg", _function(
        "  switch i8 %y, label %m [ i8 2, label %s ]\ns:\n  br label %m\n"
        "m:\n  %p = phi i8 [ %x, %entry ], [ 7, %s ]\n  ret i8 %p")),
    "multiline-switch": ("simplifycfg", _function(
        "  switch i8 %y, label %m [\n    i8 2, label %s\n  ]\ns:\n  br label %m\n"
        "m:\n  %p = phi i8 [ %x, %entry ], [ 7, %s ]\n  ret i8 %p")),
    # Renaming label t also renamed the prefix of label t.7.
    "label-prefix": ("simplifycfg", _function(
        "  br label %t\nt:\n  %c = icmp ult i8 %x, 9\n  br label %h\n"
        "h:\n  %i = phi i8 [ %y, %t ], [ %n, %h ]\n  %n = or i8 %i, 1\n"
        "  %d = icmp eq i8 %i, %n\n  br i1 %d, label %t.7, label %h\n"
        "t.7:\n  %r = select i1 %c, i8 %i, i8 %x\n  ret i8 %r")),
    # Lines before the first label were dropped.
    "unlabelled-entry": ("simplifycfg", """define i8 @f(i8 %x, i8 %y) {
  %1 = add i8 %x, 6
  br label %a
a:
  br label %b
b:
  ret i8 %1
}
"""),
    "quoted-label": ("simplifycfg", _function(
        '  %k = icmp ult i8 %x, 9\n  br i1 %k, label %"a b", label %c\n'
        '"a b":\n  ret i8 1\nc:\n  ret i8 %x')),
    # A branch accepts true, not -1.
    "true-spelling": ("instcombine", _function(
        "  %c = icmp ult i8 %x, 9\n  %t = or i1 %c, true\n"
        "  br i1 %t, label %a, label %b\n" + _DIAMOND)),
    # x + x became x << 1, which is poison for i1.
    "one-bit-double": ("instcombine", _function(
        "  %c = icmp ult i8 %x, 9\n  %t = add i1 %c, %c\n  %r = zext i1 %t to i8\n  ret i8 %r")),
    # 255 - (x - 1) became 256 - x.
    "constant-range": ("instcombine", _function(
        "  %a = add i8 -1, %x\n  %r = sub i8 255, %a\n  ret i8 %r")),
}


@pytest.mark.parametrize("name", _REGRESSIONS)
def test_passes_keep_the_result_of_reduced_programs(name):
    pass_name, text = _REGRESSIONS[name]
    output = run_owned_passes(text, [pass_name])
    verify_ir_text(output)
    for arguments in ((0, 0), (5, 2), (12, 2), (255, 3)):
        assert execute_ir(output, arguments) == execute_ir(text, arguments), output


_SCALAR_PASSES = (
    "instsimplify", "simplifycfg", "fold-two-entry-phi", "instcombine", "dce", "jump-thread",
)
_RUNTIME_PASSES = (
    "mem2reg", "sroa", "instsimplify", "inline-defined-wide", "instsimplify",
    "jump-thread", "instsimplify", "instcombine", "dce",
)


def _call(width):
    arguments = f"i{width} %x, i{width} %y, i1 %n"
    return (f"define i{width} @caller({arguments}) {{\nentry:\n"
            f"  %r = call i{width} @f({arguments})\n  ret i{width} %r\n}}\n")


@pytest.mark.parametrize("seed", range(4))
def test_passes_keep_the_results_of_generated_programs(seed):
    """Run each pass on generated programs and compare every defined result."""
    rng, checked, promoted, changed = random.Random(seed), 0, 0, set()
    for _ in range(100):
        width, text = program(rng)
        expected = []
        for arguments in inputs(rng, width, 8):
            try:
                expected.append((arguments, execute_ir(text, arguments)))
            except ValueError:
                pass  # The source has no defined result here, so any output is correct.
        slots = through_slots(rng, text)
        promoted += "alloca" in slots
        runs = [(text, (name,), "f") for name in _SCALAR_PASSES]
        runs += [(text, _SCALAR_PASSES, "f"), (slots, ("mem2reg", "sroa"), "f"),
                 (slots, _RUNTIME_PASSES, "f"),
                 (text + _call(width), ("inline-defined-wide",), "caller")]
        for source, names, function in runs:
            output = run_owned_passes(source, list(names))
            if output != source:
                changed.update(names if len(names) == 1 else ())
            for arguments, value in expected:
                result = execute_ir(output, arguments, budget=8192, name=function)
                assert result == value, (names, source, arguments)
                checked += 1
    assert checked > 5000 and promoted > 70, (checked, promoted)
    assert changed.issuperset(_SCALAR_PASSES), changed
