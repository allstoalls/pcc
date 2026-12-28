"""Seeded semantics-preserving IR mutations (pcc/diagnostics/ir_metamorph.py).

LLVM Language Reference: "Integer arithmetic" wraps modulo 2^n without poison
flags (binary operations chapter), block order other than the entry block and
the order of a block's leading phis carry no meaning (functions / phi chapters),
and local names are spelling only (identifiers chapter). The execution tests
compile unchanged C programs with the owned C frontend, mutate their IR per
seed, optimize it with the owned pass lists, emit it with the self backend,
link it with pcc's linker and compare the printed u64 with a Python model of
the same program.
"""

from __future__ import annotations

from pathlib import Path
import random
import subprocess

import pytest

from pcc.diagnostics.ir_metamorph import (
    MUTATIONS,
    mutate_ir,
    normalize_functions,
    recovery_gaps,
    second_run_changes,
)
from pcc.ir.structured.interpreter import execute_ir
from tests.ir_programs import inputs, matches, program, through_slots
from tests.owned_ir_validation import verify_ir_text
from tests.rust.str_execution import (
    DARWIN_U64_OBSERVER,
    HOST_TARGET,
    LINUX_U64_OBSERVER,
)


ROOT = Path(__file__).resolve().parents[2]
M32 = (1 << 32) - 1
M64 = (1 << 64) - 1

SAMPLE = """%pair = type { i32, i16 }

define i32 @sample(i32 %x, i32 %y) {
entry:
  %slot = alloca i32
  %rec = alloca %pair
  store i32 7, ptr %slot, align 4
  %field = getelementptr inbounds %pair, ptr %rec, i64 0, i32 0
  store i32 %x, ptr %field, align 4
  %sum = add i32 %x, %y
  %flagged = add nsw i32 %sum, 3
  %mixed = xor i32 %flagged, 2654435769
  %low = and i32 %mixed, 255
  %cond = icmp ugt i32 %low, 100
  br i1 %cond, label %big, label %small
big:
  %b1 = or i32 %low, 16
  br label %join
small:
  %s1 = sub i32 %low, 5
  br label %join
join:
  %merged = phi i32 [ %b1, %big ], [ %s1, %small ]
  %loaded = load i32, ptr %slot, align 4
  %result = add i32 %merged, %loaded
  ret i32 %result
}

define i32 @constant() {
entry:
  ret i32 42
}
"""


def _runtime_passes() -> list[str]:
    from pcc.frontends.python.owned_runtime_build import runtime_ir_passes

    return runtime_ir_passes(str(ROOT / "pcc" / "runtime")).split(",")


def _default_passes() -> list[str]:
    from pcc.frontends.python.pipeline_pass_config import PYTHON_IR_PASS_DEFAULT_TIER

    return list(PYTHON_IR_PASS_DEFAULT_TIER)


def _optimize(names):
    from pcc.frontends.python.compiled_owned_passes import run_owned_passes

    return lambda text: run_owned_passes(text, list(names))


def test_mutation_is_a_function_of_text_seed_and_selection():
    first = mutate_ir(SAMPLE, seed=11)
    assert mutate_ir(SAMPLE, seed=11).ir == first.ir
    assert any(mutate_ir(SAMPLE, seed=seed).ir != first.ir for seed in range(12, 16))
    assert mutate_ir(SAMPLE, seed=11, mutations=()).ir == mutate_ir(SAMPLE, seed=3, mutations=()).ir


def test_every_mutation_keeps_ir_valid_for_the_owned_verifier():
    applied = dict.fromkeys(MUTATIONS, 0)
    for seed in range(8):
        result = mutate_ir(SAMPLE, seed=seed, rate=1.0)
        verify_ir_text(result.ir)
        for name, count in result.applied.items():
            applied[name] += count
    assert all(applied.values()), applied


def test_unfolded_constant_keeps_its_bit_pattern():
    result = mutate_ir(SAMPLE, seed=5, mutations=("unfold-constants",), rate=1.0)
    body = result.ir.split("define i32 @constant()", 1)[1]
    xor_line = next(line for line in body.splitlines() if " = xor i32 " in line)
    left, right = xor_line.split(" = xor i32 ", 1)[1].split(", ")
    assert (int(left) ^ int(right)) & M32 == 42
    assert "ret i32 42" not in body
    # Structure indices must stay literal; only value operands are unfolded.
    assert "getelementptr inbounds %pair, ptr %rec, i64 0, i32 0" in result.ir


def test_substitution_rewrites_only_flagless_operators():
    result = mutate_ir(SAMPLE, seed=2, mutations=("substitute",), rate=1.0)
    assert "%flagged = add nsw i32 %sum, 3" in result.ir
    assert "%sum = add i32 %x, %y" not in result.ir
    assert "%sum = sub i32 %x, %pcc.meta." in result.ir
    assert result.applied["substitute"] >= 4


def test_rename_leaves_type_names_and_globals_alone():
    result = mutate_ir(SAMPLE, seed=4, mutations=("rename-locals",), rate=1.0)
    assert "%pair = type { i32, i16 }" in result.ir
    assert "alloca %pair" in result.ir and "getelementptr inbounds %pair," in result.ir
    assert "@sample(i32 %pcc.mr." in result.ir
    for name in ("%slot", "%rec", "%merged", "%big", "%join", "%x,"):
        assert name not in result.ir
    assert normalize_functions(result.ir) == normalize_functions(SAMPLE)


def test_normalization_ignores_phi_order_names_and_literal_spelling():
    left = """define i32 @f(i1 %c, i32 %x) {
entry:
  br i1 %c, label %a, label %b
a:
  br label %m
b:
  br label %m
m:
  %p = phi i16 [ -1, %a ], [ 4, %b ]
  %q = phi i32 [ 0, %a ], [ %x, %b ]
  %r = xor i32 %q, 2654435769
  ret i32 %r
}
"""
    right = """define i32 @f(i1 %cond, i32 %val) {
entry:
  br i1 %cond, label %one, label %two
one:
  br label %merge
two:
  br label %merge
merge:
  %z = phi i32 [ 0, %one ], [ %val, %two ]
  %w = phi i16 [ 65535, %one ], [ 4, %two ]
  %r2 = xor i32 %z, -1640531527
  ret i32 %r2
}
"""
    assert normalize_functions(left) == normalize_functions(right)
    changed = right.replace("[ 4, %two ]", "[ 5, %two ]")
    assert normalize_functions(left) != normalize_functions(changed)


def test_normalization_resolves_phis_whose_shapes_tie():
    # Two counters of one loop: equal types, literals and edge positions.
    template = """define i64 @f(i64 %n) {
entry:
  br label %loop
loop:
  %FIRST
  %SECOND
  %more = icmp slt i64 %i, %n
  br i1 %more, label %body, label %done
body:
  %i.next = add i64 %i, 1
  %acc.next = add i64 %acc, %i
  br label %loop
done:
  ret i64 %acc
}
"""
    counter = "i = phi i64 [ 0, %entry ], [ %i.next, %body ]"
    total = "acc = phi i64 [ 0, %entry ], [ %acc.next, %body ]"
    one = template.replace("%FIRST", "%" + counter).replace("%SECOND", "%" + total)
    two = template.replace("%FIRST", "%" + total).replace("%SECOND", "%" + counter)
    assert normalize_functions(one) == normalize_functions(two)
    swapped = one.replace("%acc.next = add i64 %acc, %i", "%acc.next = add i64 %acc, %acc")
    assert normalize_functions(one) != normalize_functions(swapped)


# --- unchanged C programs and their Python models ---------------------------

MIX_PROGRAM = r"""
struct pair { unsigned a; unsigned short b; signed char c; };
static unsigned mix(unsigned x, unsigned y) { return (x ^ (y << 3)) + (x >> 2) - (y & 0x55u); }
static long long fact(int n) { return n <= 1 ? 1 : n * fact(n - 1); }
static unsigned apply(unsigned (*f)(unsigned, unsigned), unsigned x) { return f(x, x | 1u); }
unsigned long long pcc_meta_entry(void) {
    unsigned table[8];
    struct pair p = {7u, 300, -5};
    unsigned long long acc = 1469598103934665603ULL;
    for (int i = 0; i < 8; i++) table[i] = (unsigned)(i * i) + 3u;
    for (int i = 0; i < 40; i++) {
        unsigned v = table[i & 7] * 31u + mix((unsigned)i, p.a);
        switch (i % 4) {
        case 0: v += 17u; break;
        case 1: v ^= 0x9e3779b9u; break;
        case 2: v = v / 3u + v % 5u; break;
        default: v = apply(mix, v); break;
        }
        if (v & 1u) p.a += v >> 7; else p.b = (unsigned short)(p.b + 13);
        p.c = (signed char)(p.c - 3);
        acc = (acc ^ v) * 1099511628211ULL;
        acc += (unsigned long long)(long long)p.c;
        table[(i + 3) & 7] = v;
    }
    acc ^= (unsigned long long)fact(10);
    acc += p.b;
    return acc;
}
"""


def _mix_model() -> int:
    def mix(x, y):
        return ((x ^ ((y << 3) & M32)) + (x >> 2) - (y & 0x55)) & M32

    def fact(n):
        return 1 if n <= 1 else n * fact(n - 1)

    table = [(i * i + 3) & M32 for i in range(8)]
    a, b, c = 7, 300, -5
    acc = 1469598103934665603
    for i in range(40):
        v = (table[i & 7] * 31 + mix(i, a)) & M32
        case = i % 4
        if case == 0:
            v = (v + 17) & M32
        elif case == 1:
            v ^= 0x9E3779B9
        elif case == 2:
            v = (v // 3 + v % 5) & M32
        else:
            v = mix(v, v | 1)
        if v & 1:
            a = (a + (v >> 7)) & M32
        else:
            b = (b + 13) & 0xFFFF
        c = ((c - 3 + 128) % 256) - 128
        acc = ((acc ^ v) * 1099511628211) & M64
        acc = (acc + (c & M64)) & M64
        table[(i + 3) & 7] = v
    acc ^= fact(10)
    return (acc + b) & M64


LOOP_PROGRAM = r"""
static unsigned short crc16(const unsigned char *data, int n) {
    unsigned short crc = 0xFFFF;
    for (int i = 0; i < n; i++) {
        crc ^= (unsigned short)(data[i] << 8);
        for (int k = 0; k < 8; k++)
            crc = (crc & 0x8000) ? (unsigned short)((crc << 1) ^ 0x1021) : (unsigned short)(crc << 1);
    }
    return crc;
}
static int collatz(unsigned long long n) {
    int steps = 0;
    while (n != 1) {
        if (steps > 1000) break;
        n = (n & 1) ? 3 * n + 1 : n >> 1;
        steps++;
    }
    return steps;
}
static unsigned long long popmix(unsigned long long x) {
    int count = 0;
    while (x) { x &= x - 1; count++; if (count == 40) return 99; }
    return (unsigned long long)count;
}
unsigned long long pcc_meta_entry(void) {
    unsigned char buf[32];
    for (int i = 0; i < 32; i++) buf[i] = (unsigned char)(i * 37 + 11);
    unsigned long long acc = crc16(buf, 32);
    for (unsigned long long n = 1; n < 30; n++) {
        int s = collatz(n);
        if (s % 3 == 0) continue;
        acc = acc * 131 + (unsigned long long)s + popmix(n * 0x9E3779B97F4A7C15ULL);
    }
    return acc;
}
"""


def _loop_model() -> int:
    def crc16(data):
        crc = 0xFFFF
        for value in data:
            crc ^= (value << 8) & 0xFFFF
            for _ in range(8):
                crc = (((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)) & 0xFFFF
        return crc

    def collatz(n):
        steps = 0
        while n != 1:
            if steps > 1000:
                break
            n = ((3 * n + 1) & M64) if n & 1 else n >> 1
            steps += 1
        return steps

    def popmix(x):
        count = 0
        while x:
            x &= x - 1
            count += 1
            if count == 40:
                return 99
        return count

    acc = crc16([(i * 37 + 11) & 0xFF for i in range(32)])
    for n in range(1, 30):
        steps = collatz(n)
        if steps % 3 == 0:
            continue
        acc = (acc * 131 + steps + popmix((n * 0x9E3779B97F4A7C15) & M64)) & M64
    return acc


PROGRAMS = {"mix": (MIX_PROGRAM, _mix_model), "loops": (LOOP_PROGRAM, _loop_model)}
_FRONTEND_IR: dict[str, str] = {}


def _frontend_ir(program: str) -> str:
    if program not in _FRONTEND_IR:
        from pcc.driver.project import TranslationUnit
        from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

        evaluator = CEvaluator(target_triple=HOST_TARGET, backend="self")
        ((_name, ir, _returns, _external),) = evaluator.compile_translation_units(
            [TranslationUnit(program + ".c", None, PROGRAMS[program][0])],
            use_system_cpp=False,
            use_compile_cache=False,
            frontend_opt_level=0,
        )
        _FRONTEND_IR[program] = str(ir)
    return _FRONTEND_IR[program]


def _link_and_run(ir_text: str, tmp_path: Path, tag: str, monkeypatch, *more_ir: str) -> int:
    from pcc.backend.owned_object_emit import emit_owned_object

    with monkeypatch.context() as patch:
        patch.setattr(subprocess, "Popen",
                      lambda *a, **k: pytest.fail("owned emit/link invoked a tool"))
        objects = [emit_owned_object(text, HOST_TARGET) for text in (ir_text, *more_ir)]
        if "apple" in HOST_TARGET:
            from pcc.backend import macho_exec, macho_obj
            from pcc.backend.arm64_asm_driver import assemble_file

            sections, undefined = assemble_file(DARWIN_U64_OBSERVER.format(symbol="pcc_meta_entry"))
            image = macho_exec.link_executable([*objects, macho_obj.emit_object(sections, undefined=undefined)])
        else:
            from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
            from pcc.backend.x86_64_asm_driver import assemble_file

            image = link_static_executable([
                *(parse_relocatable(obj) for obj in objects),
                assemble_file(LINUX_U64_OBSERVER.format(symbol="pcc_meta_entry")),
            ])
    binary = tmp_path / ("metamorph-" + tag)
    binary.write_bytes(image)
    binary.chmod(0o700)
    run = subprocess.run([str(binary)], capture_output=True, timeout=10)
    assert (run.returncode, run.stderr, len(run.stdout)) == (0, b"", 8), (tag, run)
    return int.from_bytes(run.stdout, "little")


def _structured_producers():
    from tests.ir_evolution import CASES

    yield pytest.param("i32", None, id="builder-i32")
    yield pytest.param("i64", None, id="builder-i64")
    inputs = {
        "python-input": ("i64", "import pcc\ndef f(x: pcc.i64) -> pcc.i64:\n    return x + 7\n"),
        "c-input": ("i32", "unsigned f(unsigned x) { return (x + 1u) * x; }"),
    }
    for case in CASES:
        if case.name in inputs and case.adapter is not None:
            dtype, source = inputs[case.name]
            yield pytest.param(dtype, (case.adapter, source), id=case.name)


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
@pytest.mark.parametrize("dtype,frontend", _structured_producers())
def test_structured_ir_before_and_after_lowering(tmp_path, monkeypatch, dtype, frontend):
    from pcc.ir.structured.cpu import lower_cpu
    from pcc.ir.structured.interpreter import execute
    from pcc.ir.structured.model import Builder
    from pcc.ir.structured.passes import run

    if frontend is None:
        b = Builder()
        summed = b.binary("add", b.argument(dtype), b.literal(dtype, 0))
        source = b.finish(b.binary("mul", summed, b.literal(dtype, 6)))
        value = 7 if dtype == "i32" else 1 << 40
        expected = value * 6
    else:
        lower, program = frontend
        source = lower(program)
        if dtype == "i64":
            value, expected = 1 << 40, (1 << 40) + 7
        else:
            value = 65537
            expected = ((value + 1) * value) % (1 << 32)
    optimized, events = run(source, ("identities",))
    if frontend is None:
        assert events[0].changed
    result = "ret i64 %value"
    if dtype == "i32":
        result = "%bits = zext i32 %value to i64\n  ret i64 %bits"
    for label, fn in (("original", source), ("rewritten", optimized)):
        text = str(lower_cpu(fn, HOST_TARGET)) + f"""
define i64 @pcc_meta_entry() {{
entry:
  %value = call {dtype} @evaluate({dtype} {value})
  {result}
}}
"""
        verify_ir_text(text)
        assert _link_and_run(text, tmp_path, label, monkeypatch) == execute(fn, (value,)) == expected


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
def test_projected_control_flow_runs_natively(tmp_path, monkeypatch):
    """A Python loop, its branch and its early return keep their results in machine code."""
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.structured_projection import project_module_function
    from pcc.frontends.python.type_infer import infer_module
    from pcc.ir.structured.cpu import lower_cpu
    from pcc.ir.structured.interpreter import execute

    source = """import pcc
def f(x: pcc.i64, n: pcc.i64) -> pcc.i64:
    a = x
    b: pcc.i64 = 1
    while n > 0:
        t = a
        a = b
        b = t + b
        if b < 0:
            return n
        n -= 1
    return a * 1000 + b
"""
    module = infer_module(parse_and_lift(source, "loop.py", "loop"))
    function = project_module_function(module, "f")
    checks = [
        (f"call i64 @evaluate(i64 {x}, i64 {n})", execute(function, (x, n)))
        for x, n in ((0, 0), (0, 1), (0, 10), (5, 7), ((1 << 62), 4))
    ]
    assert checks[2][1] == 55 * 1000 + 89 and checks[4][1] == 2
    lines, seen = [], []
    for index, (call, expected) in enumerate(checks):
        signed = expected - (1 << 64) if expected >> 63 else expected
        lines += [
            f"  %r{index} = {call}",
            f"  %d{index} = xor i64 %r{index}, {signed}",
            f"  %e{index} = or i64 %d{index}, {seen[-1] if seen else '0'}",
        ]
        seen.append(f"%e{index}")
    text = str(lower_cpu(function, HOST_TARGET)) + (
        "\ndefine i64 @pcc_meta_entry() {\nentry:\n" + "\n".join(lines)
        + f"\n  %result = add i64 {seen[-1]}, 7\n  ret i64 %result\n}}\n"
    )
    verify_ir_text(text)
    # Seven plus every differing bit, so an unexecuted program cannot pass as zero.
    assert _link_and_run(text, tmp_path, "control-flow", monkeypatch) == 7


_C_PROJECTION_SOURCE = "unsigned f(unsigned x, unsigned y) { return (x + 1u) * x - y * 0x10; }\n"
_C_PROJECTION_INPUTS = ((0, 0), (6, 1), (65537, 3), (M32, M32), (1 << 31, 12345))


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
@pytest.mark.parametrize("opt_level", (0, None), ids=("O0", "default"))
def test_c_projection_matches_the_existing_c_route(tmp_path, monkeypatch, opt_level):
    """The structured projection and the ordinary C route compute the same f."""
    from pcc.driver.project import TranslationUnit
    from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
    from pcc.frontends.c.parse import make_c_parser
    from pcc.frontends.c.structured_projection import project_translation_unit_function
    from pcc.ir.structured.cpu import lower_cpu
    from pcc.ir.structured.interpreter import execute

    evaluator = CEvaluator(target_triple=HOST_TARGET, backend="self")
    ((_name, route, _returns, _external),) = evaluator.compile_translation_units(
        [TranslationUnit("c_projection.c", None, _C_PROJECTION_SOURCE)],
        use_system_cpp=False,
        use_compile_cache=False,
        frontend_opt_level=opt_level,
    )
    projected = project_translation_unit_function(
        make_c_parser().parse(_C_PROJECTION_SOURCE, "c_projection.c"), "f", HOST_TARGET,
    )
    # Fold every route result and every route/projection difference into one
    # observed u64: the low half checks the values, the high half equality.
    lines = []
    folded = differs = None
    expected = 0
    for index, (x, y) in enumerate(_C_PROJECTION_INPUTS):
        value = ((x + 1) * x - y * 0x10) & M32
        assert execute(projected, (x, y)) == value
        expected = value if index == 0 else (expected * 31 + value) & M32
        lines += [
            f"  %route{index} = call i32 @f(i32 {x}, i32 {y})",
            f"  %structured{index} = call i32 @evaluate(i32 {x}, i32 {y})",
            f"  %diff{index} = xor i32 %route{index}, %structured{index}",
        ]
        if index == 0:
            folded, differs = "%route0", "%diff0"
        else:
            lines += [
                f"  %scaled{index} = mul i32 {folded}, 31",
                f"  %fold{index} = add i32 %scaled{index}, %route{index}",
                f"  %any{index} = or i32 {differs}, %diff{index}",
            ]
            folded, differs = f"%fold{index}", f"%any{index}"
    text = str(lower_cpu(projected, HOST_TARGET)) + "\ndeclare i32 @f(i32, i32)\n" + f"""
define i64 @pcc_meta_entry() {{
entry:
{chr(10).join(lines)}
  %low = zext i32 {folded} to i64
  %wide = zext i32 {differs} to i64
  %high = shl i64 %wide, 32
  %result = or i64 %high, %low
  ret i64 %result
}}
"""
    verify_ir_text(text)
    assert _link_and_run(text, tmp_path, "c-projection", monkeypatch, str(route)) == expected


def _native_matches(text, checks, target=None):
    target = target or HOST_TARGET
    return f'target triple = "{target}"\n{text}' + matches(checks, "pcc_meta_entry")


_ONE_BIT_CONSUMERS = {
    "branch": "  br i1 %t, label %a, label %b\na:\n  ret i8 1\nb:\n  ret i8 0",
    "phi": "  br label %m\nm:\n  %p = phi i1 [ %t, %entry ]\n  br i1 %p, label %a, label %b\n"
           "a:\n  ret i8 1\nb:\n  ret i8 0",
    "select": "  %r = select i1 %t, i8 1, i8 0\n  ret i8 %r",
    "sext": "  %r = sext i1 %t to i8\n  ret i8 %r",
    "equal": "  %c = icmp eq i1 %t, true\n  %r = zext i1 %c to i8\n  ret i8 %r",
    "signed": "  %c = icmp slt i1 %t, false\n  %r = zext i1 %c to i8\n  ret i8 %r",
    "unsigned": "  %c = icmp ult i1 false, %t\n  %r = zext i1 %c to i8\n  ret i8 %r",
}


def _one_bit_programs(consumer):
    """Return the text and checks for every i1 producer read by ``consumer``."""
    operations = ("add", "sub", "mul", "and", "or", "xor", "udiv", "sdiv", "urem", "srem",
                  "shl", "lshr", "ashr")
    producers = [f"  %m = icmp ugt i8 %x, 5\n  %t = {op} i1 {left}, {right}\n"
                 for op in operations for other in ("%n", "%m", "true", "-1")
                 for left, right in (("%n", other), (other, "%n"))]
    producers.append("  %t = select i1 %n, i1 -1, i1 false\n")
    producers += [f"  %w = zext i8 %x to i{width}\n  %s = add i{width} %w, 2\n"
                  f"  %t = trunc i{width} %s to i1\n" for width in (16, 32, 64)]
    producers += ["  %t = trunc i8 %x to i1\n", "  %t = trunc i64 6 to i1\n"]
    text, checks = "", []
    for index, producer in enumerate(producers):
        name = f"q{index}"
        source = (f"define i8 @{name}(i8 %x, i8 %y, i1 %n) {{\nentry:\n"
                  f"{producer}{_ONE_BIT_CONSUMERS[consumer]}\n}}\n")
        text += source
        for arguments in ((x, 0, n) for x in (1, 2, 16) for n in (0, 1)):
            try:
                checks.append((name, 8, arguments, execute_ir(source, arguments)))
            except ValueError:
                pass  # Division by zero, overflow or a shift by the width.
    assert len(checks) > 400
    return text, checks


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
@pytest.mark.parametrize("consumer", _ONE_BIT_CONSUMERS)
def test_one_bit_results_are_zero_or_one_for_every_consumer(consumer, tmp_path, monkeypatch):
    text, checks = _one_bit_programs(consumer)
    assert _link_and_run(_native_matches(text, checks), tmp_path, consumer, monkeypatch) == len(checks)


def _narrow_programs():
    text, checks = "", []
    for width in (8, 16):
        top = 1 << width
        for op in ("mul", "udiv", "sdiv", "urem", "srem"):
            for form, right in (("register", "%y"), ("literal", "3")):
                name = f"{op}{width}_{form}"
                source = (f"define i{width} @{name}(i{width} %x, i{width} %y, i1 %n) {{\nentry:\n"
                          f"  %z = add i{width} %x, 0\n  %r = {op} i{width} %z, {right}\n"
                          f"  ret i{width} %r\n}}\n")
                text += source
                for x, y in ((100, 7), (top - 5, 3), (top - 5, top - 2), (top // 2, 5), (3, top - 1)):
                    checks.append((name, width, (x, y, 0), execute_ir(source, (x, y, 0))))
    return text, checks


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
def test_narrow_multiply_and_divide_use_the_declared_width(tmp_path, monkeypatch):
    text, checks = _narrow_programs()
    assert _link_and_run(_native_matches(text, checks), tmp_path, "narrow", monkeypatch) == len(checks)


@pytest.mark.parametrize("target", (
    "arm64-apple-darwin", "aarch64-unknown-linux-gnu",
    "x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc",
))
def test_every_backend_encodes_one_bit_and_narrow_operations(target):
    """The x86-64 assembler refused narrow divides and byte multiplies."""
    from pcc.backend.owned_object_emit import emit_owned_object

    for text, checks in (_narrow_programs(), *map(_one_bit_programs, _ONE_BIT_CONSUMERS)):
        assert emit_owned_object(_native_matches(text, checks[:8], target), target)


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
def test_high_bit_multiply_immediates_preserve_declared_width(tmp_path, monkeypatch):
    text, checks = "", []
    for width in (16, 32, 64):
        mask = (1 << width) - 1
        for index, k in enumerate((32768, 65535) if width == 16 else (
            2147483648, 2654435761, 4294967295, -2147483648, -1,
        )):
            name = f"mul{width}_{index}"
            text += (f"define i{width} @{name}(i{width} %x, i{width} %y, i1 %n) {{\nentry:\n"
                     f"  %r = mul i{width} %x, {k}\n  %s = add i{width} %r, %y\n"
                     f"  ret i{width} %s\n}}\n")
            for x, y in ((2, 0), (3, 7), (0, 1), (mask, 5), (mask // 2, mask)):
                checks.append((name, width, (x, y, 0), (x * k + y) & mask))
    for tag, passes in (("written", []), ("default", _default_passes()), ("runtime", _runtime_passes())):
        output = _optimize(passes)(text) if passes else text
        assert _link_and_run(_native_matches(output, checks), tmp_path, tag, monkeypatch) == len(checks)


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
@pytest.mark.parametrize("seed", range(3))
def test_generated_programs_match_reference_execution(seed, tmp_path, monkeypatch):
    """Native code, before and after the default passes, against ``execute_ir``."""
    rng, sources, checks = random.Random(seed), [], []
    for index in range(150):
        name = f"f{index}"
        width, text = program(rng, name)
        for arguments in inputs(rng, width, 8):
            try:
                checks.append((name, width, arguments, execute_ir(text, arguments)))
            except ValueError:
                pass  # No defined result to compare.
        sources.append(through_slots(rng, text))
    assert len(checks) > 800
    text = "".join(sources)
    for tag, names in (("written", []), ("default", _default_passes()), ("runtime", _runtime_passes())):
        output = _optimize(names)(text) if names else text
        assert _link_and_run(_native_matches(output, checks), tmp_path, f"{tag}{seed}",
                             monkeypatch) == len(checks), tag


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
def test_dce_preserves_observed_result_after_removing_long_chain(tmp_path, monkeypatch):
    source = f'''target triple = "{HOST_TARGET}"
define i64 @observe(ptr %p) {{
entry:
  store i64 42, ptr %p
  ret i64 1
}}
define i64 @pcc_meta_entry() {{
entry:
  %p = alloca i64
  store i64 0, ptr %p
  %v0 = call i64 @observe(ptr %p)
'''
    source += "".join(f"  %v{i+1} = add i64 %v{i}, 1\n" for i in range(64))
    source += "  %result = load i64, ptr %p\n  ret i64 %result\n}\n"
    optimized = _optimize(["dce"])(source)
    assert " = add " not in optimized and "call i64 @observe" in optimized
    assert _link_and_run(source, tmp_path, "original", monkeypatch) == 42
    assert _link_and_run(optimized, tmp_path, "optimized", monkeypatch) == 42


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
@pytest.mark.parametrize("stage", ["before-passes", "after-passes"])
@pytest.mark.parametrize("pipeline", ["default", "runtime"])
@pytest.mark.parametrize("program", sorted(PROGRAMS))
def test_mutated_program_keeps_its_result(program, pipeline, stage, tmp_path, monkeypatch):
    """Every seed's variant prints the Python model's value.

    ``before-passes`` mutates the frontend IR, so the owned passes and the
    backend see the variant; ``after-passes`` mutates optimized IR with its
    phis, so block order, stack slots and names reach the backend directly.
    """
    expected = PROGRAMS[program][1]()
    optimize = _optimize(_runtime_passes() if pipeline == "runtime" else _default_passes())
    source = _frontend_ir(program)
    optimized = optimize(source)
    assert _link_and_run(optimized, tmp_path, "base", monkeypatch) == expected
    applied = dict.fromkeys(MUTATIONS, 0)
    for seed in range(8):
        if stage == "before-passes":
            variant = mutate_ir(source, seed=seed)
            emitted = optimize(variant.ir)
        else:
            variant = mutate_ir(optimized, seed=seed)
            emitted = variant.ir
        for name, count in variant.applied.items():
            applied[name] += count
        assert _link_and_run(emitted, tmp_path, f"seed{seed}", monkeypatch) == expected, (
            program, pipeline, stage, seed, variant.applied)
    if stage == "after-passes":
        # mem2reg/sroa leave at most one stack slot here, so nothing to reorder.
        applied.pop("reorder-allocas")
    assert all(applied.values()), applied


@pytest.mark.pcc_gate(probe=lambda: HOST_TARGET is not None)
@pytest.mark.parametrize("program", sorted(PROGRAMS))
def test_runtime_passes_fold_constant_unfolding_dead_code_and_renaming(program):
    gaps = recovery_gaps(
        _frontend_ir(program),
        _optimize(_runtime_passes()),
        seeds=range(3),
        mutations=("unfold-constants", "dead-code", "rename-locals"),
    )
    assert gaps == [], [(gap.mutation, gap.function, gap.seed) for gap in gaps]


def test_runtime_passes_fold_negated_operand_substitution():
    source = """define i32 @add(i32 %a, i32 %b) {
entry:
  %r = add i32 %a, %b
  ret i32 %r
}
"""
    assert recovery_gaps(source, _optimize(_runtime_passes()), seeds=range(4),
                         mutations=("substitute",)) == []


def test_second_run_report_names_only_changed_functions():
    source = """define i32 @stable(i32 %a) {
entry:
  %r = add i32 %a, 1
  ret i32 %r
}
"""
    assert second_run_changes(source, _optimize(_runtime_passes())) == {}

    def toggles(text):
        return text.replace("add i32 %a, 1", "add i32 %a, 2") if "add i32 %a, 1" in text \
            else text.replace("add i32 %a, 2", "add i32 %a, 1")

    assert sorted(second_run_changes(source, toggles)) == ["stable"]


def test_command_line_mutates_and_reports(tmp_path, capsys):
    from scripts.pcc_ir_metamorph import main

    source = tmp_path / "in.ll"
    source.write_text(SAMPLE, encoding="utf-8")
    output = tmp_path / "out.ll"
    assert main(["mutate", str(source), str(output), "--seed", "3", "--rate", "1"]) == 0
    assert output.read_text(encoding="utf-8") == mutate_ir(SAMPLE, seed=3, rate=1.0).ir
    assert "substitute: " in capsys.readouterr().out
    simple = tmp_path / "simple.ll"
    simple.write_text("define i32 @f(i32 %a, i32 %b) {\nentry:\n  %r = add i32 %a, %b\n"
                      "  %s = mul i32 %r, 3\n  ret i32 %s\n}\n", encoding="utf-8")
    assert main(["recover", str(simple), "--mutations", "unfold-constants,dead-code"]) == 0
    assert "recovery gaps: 0" in capsys.readouterr().out
    assert main(["idempotence", str(simple)]) == 0
    assert "functions changed by a second run: 0" in capsys.readouterr().out
