"""GNU asm statements are parsed and decided, never erased as text.

GCC manual, "Extended Asm" and "Asm Labels". The owned path used to erase
asm by macro and by a text pass, which also dropped real instruction
templates and the assignments an empty template's tied operands perform. An
empty template becomes the C it means (c_asm) before AST passes. Other AArch64
templates are assembled by pcc. Scalar FMIN/FMAX follow Arm ARM floating-point data processing (two source)
and GCC's AArch64 operand modifiers. An asm label on a
file-scope extern object declaration names the assembler symbol it refers to
exactly (no Mach-O '_'), so a label that spells a C object's symbol reaches
that object, as with clang. External function declarations use the same raw
symbol convention; definitions and block-scope labels are explicit gaps.
"""
import os
import platform
import re
import shutil
import subprocess

import pytest

from pcc.driver.project import TranslationUnit
from pcc.frontends.c.codegen.c_declaration_state import CodegenError
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

PROGRAMS = {
    "barriers": 'int main(void) { int x = 40; asm volatile ("" ::: "memory"); __asm__ __volatile__(""); return x + 2; }',
    "input-only": 'int main(void) { int c = 42; asm ("" :: "r"(c)); return c; }',
    "tied-output": 'int main(void) { int x = 0, y = 42; __asm__ ("" : "=r"(x) : "0"(y)); return x; }',
    "named-tie": 'int main(void) { long x = 0, y = 42; asm ("" : [out] "=r"(x) : "[out]"(y)); return (int)x; }',
    "read-write-keeps-value": 'int main(void) { int x = 42; asm ("" : "+r"(x)); return x; }',
    "operand-evaluated-once":
        'int main(void) { int a[3] = {0, 0, 0}; int *p = a; asm ("" : "+m"(*p++)); return (int)(p - a) * 42; }',
    "tie-converts-to-output-type":
        'int main(void) { char out = 0; int in = 298; asm ("" : "=r"(out) : "0"(in)); return out; }',
    "asm-label-names-a-defined-function": """
        #ifdef __APPLE__
        #define OTHER_SYMBOL "_other"
        #else
        #define OTHER_SYMBOL "other"
        #endif
        extern int alias(int) __asm(OTHER_SYMBOL);
        extern int alias(int);
        int other(int n) { return n + 1; }
        int main(void) { int (*fp)(int) = alias; return fp(alias(40)); }
    """,
    "asm-label-names-a-defined-object": """
        #ifdef __APPLE__
        #define OTHER_SYMBOL "_other"
        #else
        #define OTHER_SYMBOL "other"
        #endif
        extern int alias __asm(OTHER_SYMBOL);
        extern int alias;
        int other = 40;
        int main(void) { alias += 2; return other; }
    """,
}

GAPS = {
    "real-template": ('int main(void) { int x; asm ("mov $1, %0" : "=r"(x)); return x; }',
                      "inline assembly templates"),
    "asm-goto": ('int main(void) { asm goto ("" :::: out); return 0; out: return 1; }', "asm goto"),
    "file-scope": ('asm(".globl foo"); int main(void) { return 0; }', "file-scope asm"),
    "asm-label-on-local-function": ('int main(void) { extern int foo(void) __asm__("bar"); return foo(); }', "asm labels"),
    "asm-label-on-static-function": ('static int foo(void) __asm__("bar"); int main(void) { return 0; }', "asm labels"),
    "asm-label-function-then-definition": ('extern int foo(void) __asm__("bar"); int foo(void) { return 42; }', "has an asm label"),
    "asm-label-function-after-plain": ('extern int foo(void); extern int foo(void) __asm__("bar");', "after a declaration without it"),
    "asm-label-conflicting-functions": ('extern int foo(void) __asm__("bar"); extern int foo(void) __asm__("baz");', "conflicting asm labels"),
    "asm-label-conflicting-symbol-types": (
        'extern int foo(int) __asm__("bar"); extern double baz(double) __asm__("bar"); int main(void) { return foo(1) + (int)baz(2); }',
        "conflicting function types for asm label"),
    "asm-label-on-object-definition": ('int x __asm__("y") = 1; int main(void) { return x; }', "asm labels"),
    "asm-label-on-local-extern": ('int main(void) { extern int x __asm__("y"); return x; }', "asm labels"),
    "asm-label-then-definition": ('extern int x __asm__("y"); int x = 1; int main(void) { return x; }',
                                  "has an asm label"),
    "asm-label-after-plain-declaration": ('extern int x; extern int x __asm__("y"); int main(void) { return x; }',
                                          "after a declaration without it"),
    "conflicting-asm-labels": ('extern int x __asm__("y"); extern int x __asm__("z"); int main(void) { return x; }',
                               "conflicting asm labels"),
    "asm-label-not-a-symbol": ('extern int x __asm__("a b"); int main(void) { return x; }',
                               "not a simple assembler symbol"),
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_empty_template_asm_keeps_its_operand_semantics(name):
    assert CEvaluator().evaluate(PROGRAMS[name]) == 42


@pytest.mark.parametrize("target", [
    "arm64-apple-darwin", "aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc",
])
def test_asm_label_names_the_same_symbol_in_every_reference(target):
    source = 'extern int alias __asm("other"); int main(void) { alias += 2; return alias; }'
    evaluator = CEvaluator(target_triple=target)
    units = evaluator.compile_translation_units(
        [TranslationUnit("label.c", "label.c", source)], base_dir=".", jobs=1)
    text = evaluator._self_backend_asm_text(units)
    assert re.search(r"\bother\b", text) and "raw_symbol" not in text


@pytest.mark.parametrize("target", [
    "arm64-apple-darwin", "aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc",
])
def test_function_asm_label_is_used_for_direct_and_indirect_calls(target):
    source = """
        #define ASMNAME(cname) ASMNAME2(__USER_LABEL_PREFIX__, cname)
        #define ASMNAME2(prefix,cname) STRING(prefix) cname
        #define STRING(x) #x
        extern int alias(int) __asm(ASMNAME("renamed"));
        extern int alias(int);
        int (*chosen)(int) = alias;
        int call_alias(int x) { return alias(x); }
        int call_pointer(int x) { return chosen(x); }
    """
    evaluator = CEvaluator(target_triple=target)
    units = evaluator.compile_translation_units(
        [TranslationUnit("label.c", "label.c", source)], base_dir=".", jobs=1)
    text = evaluator._self_backend_asm_text(units)
    actual = "_renamed" if target == "arm64-apple-darwin" else "renamed"
    assert len(re.findall(r"\b" + actual + r"\b", text)) >= 2
    assert not re.search(r"\b_alias\b|\balias\b|raw_symbol|__USER_LABEL_PREFIX__", text)


def test_empty_file_scope_asm_has_no_effect():
    assert CEvaluator().evaluate('asm(""); int main(void) { return 42; }') == 42


@pytest.mark.parametrize("name", GAPS)
def test_unmodeled_asm_is_an_explicit_gap(name):
    source, message = GAPS[name]
    with pytest.raises(CodegenError, match=message):
        CEvaluator().evaluate(source)


def test_asm_is_parsed_with_operands_not_erased():
    from pcc.frontends.c.ast import c_ast
    from pcc.frontends.c.parse import make_c_parser
    function = make_c_parser().parse('void f(int y) { int x; asm volatile ("" : "=r"(x) : "0"(y) : "memory"); }').ext[0]
    statement = function.body.block_items[1]
    assert isinstance(statement, c_ast.AsmStatement) and statement.qualifiers == ["volatile"]
    assert len(statement.outputs) == 1 and len(statement.inputs) == 1 and len(statement.clobbers) == 1


def reference_compiler():
    return shutil.which(os.environ.get("PCC_C_REFERENCE", "cc"))


MINMAX = """
float lo(float a, float b) {
    float out = b;
    __asm("fmin %s[result], %s[a], %s[b]" : [result] "=w"(out) : [a] "w"(a), [b] "w"(b));
    return out;
}
float hi(float a, float b) {
    float out = 0;
    asm("fmax %s0,%s1,%s2" : "=w"(out) : "w"(a), "w"(b));
    return out;
}
double lower(double a, double b) {
    double out;
    asm("fmin %d0, %d2, %d1" : "=w"(out) : "w"(a), "w"(b));
    return out;
}
double higher(double a, double b) {
    double out = 0;
    __asm__("fmax %d[dst], %d[x], %d[y]" : [dst] "=w"(out) : [x] "w"(a), [y] "w"(b));
    return out;
}
int main(void) {
    union { unsigned bits; float f; } a, b;
    union { unsigned long long bits; double d; } x, y;
    a.bits = 0x80000000U;
    b.f = hi(0.0f, a.f);
    if (b.bits != 0 || lo(-4.0f, 2.0f) != -4.0f) return 1;
    b.f = lo(a.f, 0.0f);
    if (b.bits != a.bits) return 2;
    x.bits = 0x8000000000000000ULL;
    y.d = lower(x.d, 0.0);
    if (y.bits != x.bits || higher(3.0, -2.0) != 3.0) return 3;
    y.d = higher(0.0, x.d);
    if (y.bits != 0) return 4;
    a.bits = 0x7fc00021U;
    b.f = hi(a.f, 1.0f);
    if (b.bits != a.bits) return 5;
    b.f = lo(1.0f, a.f);
    if (b.bits != a.bits) return 6;
    x.bits = 0x7ff8000000000021ULL;
    y.bits = 0x7ff8000000000022ULL;
    y.d = lower(x.d, y.d);
    if (y.bits != 0x7ff8000000000022ULL) return 7;
    y.d = higher(1.0, x.d);
    if (y.bits != x.bits) return 8;
    float inputs[2] = {5.0f, 7.0f}, outputs[2] = {0.0f, 0.0f};
    float *p = inputs, *q = outputs;
    asm("fmax %s0, %s1, %s2" : "=w"(*q++) : "w"(*p++), "w"(4.0f));
    if (p != inputs + 1 || q != outputs + 1 || outputs[0] != 5.0f) return 9;
    return 42;
}
"""


def _compile_asm(source, target):
    evaluator = CEvaluator(target_triple=target, backend="self")
    units = evaluator.compile_translation_units(
        [TranslationUnit("asm.c", "asm.c", source)], use_system_cpp=False, use_compile_cache=False,
    )
    return units[0][1]


# GCC Extended Asm, AArch64 Q constraint, and Arm ARM PRFM (immediate).
# Each hint must evaluate its address expression once without loading data.
PREFETCH = """
int main(void) {
    int a[5] = {1, 2, 3, 4, 42};
    int *p = a;
    __asm__ __volatile__("prfm pldl1keep, %0" :: "Q"(*p++));
    asm("prfm pldl2keep, %[slot]" :: [slot] "Q"(*p++));
    __builtin_prefetch(p++, 1, 1);
    __builtin_prefetch(p++, 0, 0);
    return *p;
}
"""


@pytest.mark.parametrize("target", ["arm64-apple-darwin", "aarch64-unknown-linux-gnu"])
def test_aarch64_prefetch_hints_reach_owned_code(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    ir = _compile_asm(PREFETCH, target)
    assert sum("call void" in line and "@llvm.prefetch.p0" in line for line in ir.splitlines()) == 4
    image = emit_owned_object(ir, target)
    for word in (0xF9800120, 0xF9800122, 0xF9800134, 0xF9800121):
        assert word.to_bytes(4, "little") in image


@pytest.mark.pcc_gate(machines=("arm64", "aarch64"))
def test_aarch64_prefetch_evaluates_each_address_once():
    assert CEvaluator(backend="self").evaluate(PREFETCH, use_compile_cache=False) == 42


def test_builtin_prefetch_keeps_side_effects():
    source = "int main(void){ int a[2]={1,42}; int *p=a; __builtin_prefetch(p++); return *p; }"
    assert CEvaluator(backend="self").evaluate(source, use_compile_cache=False) == 42


@pytest.mark.parametrize("template", [
    'asm("prfm pldl1keep, %0" :: "r"(p))',
    'asm("prfm pldl1keep, %1" :: "Q"(*p))',
    'asm("prfm pldl1keep, %0; nop" :: "Q"(*p))',
    'asm("prfm pldl1keep, %0" :: "Q"(*p) : "memory")',
    'asm("prfm invalid, %0" :: "Q"(*p))',
])
def test_unknown_prefetch_templates_fail_closed(template):
    with pytest.raises(CodegenError, match="inline assembly templates"):
        _compile_asm("void f(int *p) { " + template + "; }", "arm64-apple-darwin")


def test_prefetch_asm_requires_aarch64():
    with pytest.raises(CodegenError, match="inline assembly templates"):
        _compile_asm(PREFETCH, "x86_64-unknown-linux-gnu")


@pytest.mark.integration
@pytest.mark.pcc_gate(machines=("arm64", "aarch64"), probe=lambda: reference_compiler() is not None)
def test_aarch64_prefetch_matches_reference(tmp_path):
    unit = tmp_path / "prefetch.c"
    binary = tmp_path / "reference"
    unit.write_text(PREFETCH)
    subprocess.run([reference_compiler(), "-std=gnu11", "-O0", str(unit), "-o", str(binary)],
                   check=True, timeout=20)
    expected = subprocess.run([str(binary)], timeout=10).returncode
    assert expected == CEvaluator(backend="self").evaluate(PREFETCH, use_compile_cache=False) == 42


@pytest.mark.parametrize("target", ["arm64-apple-darwin", "aarch64-unknown-linux-gnu"])
def test_scalar_minmax_propagates_nan_in_ir(target):
    ir = _compile_asm(MINMAX, target)
    for ty, suffix in (("float", "f32"), ("double", "f64")):
        for op in ("minimum", "maximum"):
            assert f"call {ty} ({ty}, {ty}) @llvm.{op}.{suffix}" in ir


# GCC manual, "Extended Asm": a template with register and memory operands is
# assembled by pcc (c_asm_blocks.py, arm64_asm_forms.py) into a function of the
# module. Matching and read-write operands, early clobbers, named operands,
# local labels, alignment, the modifiers of the AArch64 family and clobbered
# callee-saved registers keep their meaning.
BLOCKS = """
typedef unsigned long long u64;
static int digits(u64 v) { u64 n; __asm__("clz %[n], %[v]\\n" : [n] "=r"(n) : [v] "r"(v)); return 9 - (63 - (int)n) / 7; }
/* A computed jump into a row of pairs of instructions, as upb writes a varint. */
static char *encode(char *p, u64 v) {
    u64 skip = digits(v), at, mask;
    p += skip;
    __asm__ volatile("adr %[at], 0f\\n" "add %[at], %[at], %[skip], lsl #" "3\\n" "mov %w[mask], #0x80\\n" "br %[at]\\n"
        ".p2align " "3\\n" "0:\\n"
        "orr %[at], %[mask], %[v], lsr #56\\n strb %w[at], [%[p], #8]\\n orr %[at], %[mask], %[v], lsr #49\\n strb %w[at], [%[p], #7]\\n"
        "orr %[at], %[mask], %[v], lsr #42\\n strb %w[at], [%[p], #6]\\n orr %[at], %[mask], %[v], lsr #35\\n strb %w[at], [%[p], #5]\\n"
        "orr %[at], %[mask], %[v], lsr #28\\n strb %w[at], [%[p], #4]\\n orr %w[at], %w[mask], %w[v], lsr #21\\n strb %w[at], [%[p], #3]\\n"
        "orr %w[at], %w[mask], %w[v], lsr #14\\n strb %w[at], [%[p], #2]\\n orr %w[at], %w[mask], %w[v], lsr #7\\n strb %w[at], [%[p], #1]\\n"
        "orr %w[at], %w[v], #0x80\\n strb %w[at], [%[p]]\\n"
        : [at] "=&r"(at), [mask] "=&r"(mask) : [v] "r"(v), [p] "r"(p), [skip] "r"(skip) : "memory");
    p[9 - skip] = v >> 7 * (9 - skip);
    return p;
}
static u64 decode(const char *p, int *n) { u64 v = 0; for (*n = 0; ; ++*n) { v |= (u64)(p[*n] & 127) << 7 * *n; if (!(p[*n] & 128)) return v; } }
static int gcd(int a, int b) {
    int t;
    __asm__("1: cbz %w1, 2f\\n\\tsdiv %w2, %w0, %w1\\n\\tmsub %w2, %w2, %w1, %w0\\n\\tmov %w0, %w1\\n\\tmov %w1, %w2\\n\\tb 1b\\n2:"
        : "+r"(a), "+r"(b), "=&r"(t) : : "cc");
    return a;
}
static double mix(double a, float b) {
    double r; float s;
    __asm__("fmul %d0, %d2, %d2 // a square\\n fadd %s1, %s3, %s3" : "=&w"(r), "=&w"(s) : "w"(a), "w"(b));
    return r + s;
}
static int memory(int *p, short *q) {
    int old;
    __asm__ volatile("ldr %w0, %1\\n add %w0, %w0, #1\\n str %w0, %1\\n ldrh w9, %2\\n add %w0, %w0, w9"
        : "=&r"(old), "+m"(*p) : "Q"(*q) : "w9", "memory");
    return old;
}
static long saved(long a) {
    long r;
    __asm__("mov x19, %1\\n mov x28, #5\\n add %0, x19, x28\\n mov x30, #0\\n fmov d8, x30"
        : "=r"(r) : "r"(a) : "x19", "x28", "lr", "d8", "cc");
    return r;
}
static int tied(int x, const char *s) {
    unsigned char c = 250; char *e;
    __asm__("add %w0, %w0, %w2" : "=r"(x) : "0"(x), "r"(-3));
    __asm__("add %w[c], %w[c], #10" : [c] "+r"(c));
    __asm__("sub %0, %1, #-2" : "=r"(e) : "r"(s));
    return x * 1000 + c * 10 + *e - 'a';
}
int main(void) {
    u64 v[] = {128, 300, 1ull << 21, 0xdeadbeefull, 0x123456789abcdefull, ~0ull, 1ull << 63}, back;
    double keep = 2.25; int m = 41, n; short q = 1000;
    for (int i = 0; i < 7; i++) { char text[12]; char *at = encode(text, v[i]); back = decode(at, &n); if (back != v[i] || at + n + 1 != text + 10) return i + 1; }
    if (gcd(1071, 462) != 21) return 11;
    if (mix(1.5, 2.25f) * keep != 15.1875) return 12;
    if (memory(&m, &q) != 1042 || m != 42) return 13;
    if (saved(37) != 42) return 14;
    if (tied(10, "abc") != 7042) return 15;
    return 42;
}
"""


@pytest.mark.pcc_gate(machines=("arm64", "aarch64"))
def test_aarch64_templates_with_operands_native():
    assert CEvaluator(backend="self").evaluate(BLOCKS, use_compile_cache=False) == 42


@pytest.mark.parametrize("target", ["arm64-apple-darwin", "aarch64-unknown-linux-gnu"])
def test_aarch64_templates_are_code_of_the_object(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    ir = _compile_asm(BLOCKS, target)
    image = emit_owned_object(ir, target)
    # clz x1, x2; br x1; msub w3, w3, w2, w1 with the registers of these operands.
    for word in (0xDAC01041, 0xD61F0020, 0x1B028463):
        assert word.to_bytes(4, "little") in image
    assert _compile_asm(BLOCKS, target).count("@__pcc_asm_") == ir.count("@__pcc_asm_")


@pytest.mark.parametrize("statement,word", [
    ('double d = a, e = b; asm("fmin %d0, %d1, %d2" : "+w"(d) : "w"(d), "w"(e)); r = d', 0x1E625820),
    ('double d = a, e = b; asm("fmax %d0, %d1, %d2" : "=w"(d) : "w"(d), "w"(e) : "memory"); r = d', 0x1E624820),
    ('double d = a, e = b; asm volatile("fmax %d0, %d1, %d2" : "=w"(d) : "w"(d), "w"(e)); r = d', 0x1E624820),
    ('double d = a, e = b; asm("fmin %d0, %d1, %d2\\n nop" : "=w"(d) : "w"(d), "w"(e)); r = d', 0x1E625820),
    ('asm("mrs %0, cntpct_el0" : "=r"(r))', 0xD53BE021),
    ('asm("isb\\n mrs %0, cntvct_el0" : "=r"(r))', 0xD53BE041),
])
def test_forms_outside_the_intrinsics_are_assembled(statement, word):
    from pcc.backend.owned_object_emit import emit_owned_object
    ir = _compile_asm("long f(long a, long b) { long r = 0; " + statement + "; return r; }", "arm64-apple-darwin")
    assert word.to_bytes(4, "little") in emit_owned_object(ir, "arm64-apple-darwin")


@pytest.mark.integration
@pytest.mark.pcc_gate(machines=("arm64", "aarch64"), probe=lambda: reference_compiler() is not None)
def test_aarch64_templates_match_reference(tmp_path):
    from pcc.backend.owned_object_emit import emit_owned_object
    target = "arm64-apple-darwin" if platform.system() == "Darwin" else "aarch64-unknown-linux-gnu"
    unit, image = tmp_path / "blocks.c", tmp_path / "blocks.o"
    unit.write_text(BLOCKS)
    image.write_bytes(emit_owned_object(_compile_asm(BLOCKS, target), target))
    for name, inputs in (("reference", [str(unit), "-std=gnu11", "-O2", "-w"]), ("owned", [str(image)])):
        subprocess.run([reference_compiler(), *inputs, "-o", str(tmp_path / name)], check=True, timeout=60)
        assert subprocess.run([str(tmp_path / name)], timeout=30).returncode == 42


@pytest.mark.parametrize("statement", [
    'asm("add %0, %1, %2" : "=r"(r) : "r"(a), "i"(4))',
    'asm("add %0, %1, %w2, uxtw" : "=r"(r) : "r"(a), "r"(b))',
    'asm("cmp %0, %1, lsl #3" : "+r"(r) : "r"(a) : "cc")',
    'asm("add %w0, %1, %2" : "=r"(r) : "r"(a), "r"(b))',
    'asm("ret %0" : "=r"(r))',
    'asm("bl helper" : "=r"(r))',
    'asm("adrp %0, symbol" : "=r"(r))',
    'asm("mov %0, %1" : "=r"(r) : "w"(a))',
    'asm("mov %0, %7" : "=r"(r) : "r"(a))',
    'asm("mov %q0, %1" : "=r"(r) : "r"(a))',
    'asm("mov %0, #1; mov %0, #2" : "=r"(r) : : "x99")',
    'asm(".quad 0" : "=r"(r))',
])
def test_unmodeled_aarch64_templates_are_rejected(statement):
    with pytest.raises(CodegenError, match="inline assembly templates are not implemented for this form"):
        _compile_asm("long f(long a, long b) { long r = 0; " + statement + "; return r; }", "aarch64-unknown-linux-gnu")


@pytest.mark.parametrize("template", [
    'asm("fmin %d0, %s1, %d2" : "=w"(r) : "w"(a), "w"(b))',
    'asm("fmin %d0, %d1, %d[bad]" : "=w"(r) : "w"(a), "w"(b))',
    'asm("fmin %s0, %s1, %s2" : "=w"(r) : "w"(a), "w"(b))',
])
def test_unmodeled_scalar_asm_is_rejected(template):
    with pytest.raises(CodegenError, match="inline assembly templates|requires matching float"):
        _compile_asm("double f(double a, double b) { double r; " + template + "; return r; }",
                     "arm64-apple-darwin")


def test_scalar_minmax_requires_aarch64_target():
    with pytest.raises(CodegenError, match="inline assembly templates"):
        _compile_asm(MINMAX, "x86_64-unknown-linux-gnu")


@pytest.mark.pcc_gate(machines=("arm64", "aarch64"))
def test_scalar_minmax_native():
    assert CEvaluator(backend="self").evaluate(MINMAX, use_compile_cache=False) == 42


@pytest.mark.integration
@pytest.mark.pcc_gate(machines=("arm64", "aarch64"), probe=lambda: reference_compiler() is not None)
def test_scalar_minmax_matches_reference(tmp_path):
    unit = tmp_path / "minmax.c"
    unit.write_text(MINMAX)
    binary = tmp_path / "reference"
    subprocess.run([reference_compiler(), "-std=gnu11", "-O0", str(unit), "-o", str(binary)],
                   check=True, timeout=60)
    expected = subprocess.run([str(binary)], timeout=30).returncode
    assert CEvaluator(backend="self").evaluate(MINMAX, use_compile_cache=False) == expected == 42


@pytest.mark.integration
# no reference C compiler
@pytest.mark.pcc_gate(probe=lambda: reference_compiler() is not None)
@pytest.mark.parametrize("name", PROGRAMS)
def test_empty_template_asm_matches_the_reference_compiler(name, tmp_path):
    unit = tmp_path / "original.c"
    unit.write_text(PROGRAMS[name])
    binary = tmp_path / "reference"
    built = subprocess.run([reference_compiler(), "-std=gnu11", "-O0", "-w", str(unit), "-o", str(binary)],
                           capture_output=True, timeout=60)
    assert built.returncode == 0, built.stderr
    assert subprocess.run([str(binary)], capture_output=True, timeout=30).returncode == 42


# CPUID (Intel SDM volume 2A) reads EAX and ECX and writes EAX, EBX, ECX and
# EDX. Leaf 1 EDX bits 24 and 26 are FXSR and SSE2, which x86-64 requires.
CPUID = """
int main(void) {
    unsigned n, signature, f1c, f1d;
    unsigned long long words[4];
    int i = 0;
    __asm__("cpuid" : "=a"(n) : "a"(0) : "ebx", "ecx", "edx");
    __asm__("cpuid" : "=a"(signature), "=c"(f1c), "=d"(f1d) : "a"(1) : "ebx");
    if (n < 1 || ((f1d >> 24) & 5) != 5) return 1;
    __asm__ volatile("cpuid"
        : "=a"(words[i++]), "=b"(words[i++]), "=c"(words[i++]), "=d"(words[i++]) : "0"(1), "2"(0));
    if (i != 4 || words[0] != signature || words[3] != f1d) return 2;
    return 42;
}
"""


@pytest.mark.parametrize("target", ["x86_64-unknown-linux-gnu", "x86_64-pc-windows-msvc"])
def test_x86_64_cpuid_reaches_owned_code(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    assert emit_owned_object(_compile_asm(CPUID, target), target).count(b"\x0f\xa2") == 3


@pytest.mark.pcc_gate(machines=("x86_64", "amd64"))
def test_x86_64_cpuid_reports_this_processor():
    assert CEvaluator(backend="self").evaluate(CPUID, use_compile_cache=False) == 42


@pytest.mark.parametrize("template", [
    'asm("cpuid" : "=a"(r) : "a"(0))',
    'asm("cpuid" : "=a"(r) : "a"(0) : "ecx", "edx")',
    'asm("cpuid" : "=r"(r) : "a"(0) : "ebx", "ecx", "edx")',
    'asm("cpuid" : "=a"(r) : "b"(0) : "ebx", "ecx", "edx")',
    'asm("cpuid; nop" : "=a"(r) : "a"(0) : "ebx", "ecx", "edx")',
])
def test_cpuid_without_its_registers_is_an_explicit_gap(template):
    with pytest.raises(CodegenError, match="inline assembly templates"):
        _compile_asm("unsigned f(void) { unsigned r; " + template + "; return r; }", "x86_64-unknown-linux-gnu")


def test_cpuid_requires_x86_64():
    with pytest.raises(CodegenError, match="inline assembly templates"):
        _compile_asm(CPUID, "aarch64-unknown-linux-gnu")


# Arm ARM, CNTVCT_EL0: the virtual counter never goes back, and each volatile
# read is an instruction of its own. An output expression is evaluated once.
COUNTER = """
typedef unsigned long long u64;
static u64 now(void) { u64 v; __asm__ __volatile__("mrs %0, cntvct_el0" : "=r"(v)); return v; }
int main(void) {
    u64 t[2], last = now(), first = last;
    int k = 0, moved = 0;
    for (int i = 0; i < 100000; i++) {
        u64 next = now();
        if (next < last) return 1;
        moved += next != last;
        last = next;
    }
    asm volatile("mrs %x[out], CNTVCT_EL0;" : [out] "=&r"(t[k++]) : : "memory");
    asm("mrs %0, cntvct_el0" : "=r"(t[k++]));
    return k == 2 && moved > 2 && first < last && last <= t[0] && t[0] <= t[1] ? 42 : 2;
}
"""


@pytest.mark.parametrize("target", ["arm64-apple-darwin", "aarch64-unknown-linux-gnu"])
def test_aarch64_counter_reads_reach_owned_code(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    image = emit_owned_object(_compile_asm(COUNTER, target), target)
    assert image.count((0xD53BE049).to_bytes(4, "little")) >= 3


@pytest.mark.pcc_gate(machines=("arm64", "aarch64"))
def test_aarch64_counter_moves_forward():
    assert CEvaluator(backend="self").evaluate(COUNTER, use_compile_cache=False) == 42


@pytest.mark.parametrize("template,message", [
    ('asm("mrs %1, cntvct_el0" : "=r"(v))', "inline assembly templates"),
    ('asm("mrs %0, cntvct_el0" : "=m"(v))', "inline assembly templates"),
    ('asm("mrs %0, cntvct_el0" : "=r"(n))', "64-bit integer"),
])
def test_other_system_register_reads_are_explicit_gaps(template, message):
    with pytest.raises(CodegenError, match=message):
        _compile_asm("void f(void) { long v; int n; " + template + "; }", "arm64-apple-darwin")


@pytest.mark.parametrize("target", ["arm64-apple-darwin", "arm64-apple-ios17.0", "arm64-apple-ios17.0-simulator"])
def test_apple_targets_reserve_x18_and_separate_statements_alike(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    ir = _compile_asm('long f(long a) { asm("add %0, %0, #1 %% add %0, %0, #2" : "+r"(a)); return a; }', target)
    linux = _compile_asm('long f(long a) { asm("add %0, %0, #1; add %0, %0, #2" : "+r"(a)); return a; }',
                         "aarch64-unknown-linux-gnu")
    symbol = "__pcc_asm_"
    assert ir.split(symbol)[1][:24] == linux.split(symbol)[1][:24] and emit_owned_object(ir, target)
    with pytest.raises(CodegenError, match="x18"):
        _compile_asm('void f(void) { asm("nop" : : : "x18"); }', target)


def test_counter_read_requires_aarch64():
    with pytest.raises(CodegenError, match="inline assembly templates"):
        _compile_asm(COUNTER, "x86_64-unknown-linux-gnu")
