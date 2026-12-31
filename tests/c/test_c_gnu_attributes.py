"""GNU __attribute__ is parsed and decided, never silently erased.

GCC manual, "Attribute Syntax", "Common Type Attributes", "Common Variable
Attributes" and "Common Function Attributes". The owned path used to define
__attribute__ away, so packed, aligned and mode were dropped without notice.
The parser now keeps every attribute; c_gnu_attributes honors aligned, packed
(records, members, bit-fields) and integer mode, ignores attributes without semantic effect here, and reports
every other attribute as an explicit CodegenError gap. section places an
object with static storage duration; the AArch64 Darwin backend emits it in a
plain __DATA,<name> section, as as(1) does, and every other target and
section kind is an explicit gap.
"""
import os
import re
import shutil
import subprocess
import sys

import pytest

from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

PROGRAMS = {
    "packed-record-layout": (r'''
        #include <stddef.h>
        struct P { char c; int i; short s; } __attribute__((packed));
        int main(void) { return (int)sizeof(struct P) * 4 + (int)offsetof(struct P, i) * 2
                                + (int)offsetof(struct P, s) - 1 + (int)_Alignof(struct P) * 6; }
    ''', 7 * 4 + 1 * 2 + 5 - 1 + 6),
    "packed-member-access": (r'''
        struct P { char c; int i; short s; } __attribute__((packed));
        struct P g;
        int main(void) { struct P *p = &g; p->c = 1; p->i = 30; p->s = 11; return p->c + p->i + p->s; }
    ''', 42),
    "packed-tag-position": (r'''
        struct __attribute__((packed)) Q { char c; long long l; };
        int main(void) { return (int)sizeof(struct Q) + 33; }
    ''', 42),
    "packed-member": (r'''
        #include <stddef.h>
        struct M { char c; int i __attribute__((packed)); };
        int main(void) { return (int)sizeof(struct M) + (int)offsetof(struct M, i) + 36; }
    ''', 42),
    "packed-union": (r'''
        union __attribute__((packed)) U { short s; char b[3]; };
        int main(void) { return (int)sizeof(union U) * 10 + (int)_Alignof(union U) * 11 + 1; }
    ''', 42),
    "aligned-record": (r'''
        struct A { char c; } __attribute__((aligned(16)));
        struct A arr[2];
        int main(void) { return (int)sizeof(struct A) + (int)_Alignof(struct A)
                                + (int)((char *)&arr[1] - (char *)&arr[0]) - 6; }
    ''', 42),
    "aligned-member": (r'''
        #include <stddef.h>
        struct B { char c; int x __attribute__((aligned(8))); };
        int main(void) { return (int)offsetof(struct B, x) + (int)sizeof(struct B) + 18; }
    ''', 42),
    "aligned-object": (r'''
        #include <stdint.h>
        char pad; int v __attribute__((aligned(64))) = 42;
        int main(void) { return v + (int)((uintptr_t)&v % 64); }
    ''', 42),
    "integer-modes": (r'''
        typedef int qi __attribute__((mode(QI)));
        typedef unsigned int uhi __attribute__((mode(HI)));
        typedef int di __attribute__((__mode__(__DI__)));
        int main(void) { qi a = 127; a = a + 1; uhi b = 65535; b = b + 1; di c = 1; c <<= 40;
                         return (a == -128) + (b == 0) + (sizeof(c) == 8) + (int)(c >> 40) + 38; }
    ''', 42),
    "packed-static-initializers": (r'''
        struct P { char c; int i; short s; } __attribute__((packed));
        struct P g = {1, 0x01020304, 0x0506};
        struct P arr[2] = {{1, 2, 3}, {4, 5, 6}};
        int main(void) {
            unsigned char *b = (unsigned char *)&g;
            int ok = b[0] == 1 && b[1] == 4 && b[2] == 3 && b[4] == 1 && b[5] == 6 && b[6] == 5;
            ok += arr[1].c == 4 && arr[1].i == 5 && arr[1].s == 6 && sizeof arr == 14;
            return ok * 20 + 2;
        }
    ''', 42),
    "packed-bit-field-layout": (r'''
        struct __attribute__((packed)) S70 { int s : 1; int t : 20; };
        struct __attribute__((packed)) S4 { long long a : 59; long long b : 54; char c; long long : 0; };
        struct __attribute__((packed)) Z { char a; int : 0; char b; };
        struct __attribute__((packed)) Q { char a; int b : 3; char x; short y : 15; };
        struct M { char a; int b : 4 __attribute__((packed)); int c : 30 __attribute__((packed)); };
        /* AAPCS64 aligns a record to its zero-width bit-fields, even a packed one. */
        #if defined(__aarch64__) && !defined(__APPLE__)
        enum { Z_SIZE = 8, Z_ALIGN = 4 };
        #else
        enum { Z_SIZE = 5, Z_ALIGN = 1 };
        #endif
        int main(void) {
            return (sizeof(struct S70) == 3) + (sizeof(struct S4) == 16)
                 + (sizeof(struct Z) == Z_SIZE && _Alignof(struct Z) == Z_ALIGN)
                 + (sizeof(struct Q) == 5) + (sizeof(struct M) == 6) + (_Alignof(struct M) == 1) + 36;
        }
    ''', 42),
    "packed-bit-field-odd-window": (r'''
        struct __attribute__((packed)) S { int s : 1; int t : 20; } v[2];
        int main(void) {
            v[0].s = -1; v[0].t = -12345; v[1].t = 0x7ffff;
            unsigned char *b = (unsigned char *)v;
            unsigned x0 = b[0] | b[1] << 8 | (unsigned)b[2] << 16;
            unsigned x1 = b[3] | b[4] << 8 | (unsigned)b[5] << 16;
            int ok = x0 == (1u | ((unsigned)(-12345 & 0xfffff) << 1)) && x1 == (0x7ffffu << 1);
            v[0].t += 5; v[1].t--;
            ok += v[0].t == -12340 && v[0].s == -1 && v[1].t == 0x7fffe && v[1].s == 0;
            return ok * 20 + 2;
        }
    ''', 42),
    "packed-bit-field-wide-window": (r'''
        struct __attribute__((packed)) S { long long a : 59; long long b : 54; char c; long long : 0; } s[2];
        int main(void) {
            s[0].a = 0x123456789abcdefLL; s[0].b = -2; s[0].c = 7;
            int ok = s[0].a == 0x123456789abcdefLL && s[0].b == -2 && s[0].c == 7;
            ok += s[1].a == 0 && s[1].b == 0 && s[1].c == 0 && sizeof s == 32;
            return ok * 20 + 2;
        }
    ''', 42),
    "packed-bit-field-initializers": (r'''
        struct __attribute__((packed)) S { int g : 31; int h : 6; };
        struct S a = { 1 };
        static struct S b = { 1, -3 };
        struct N { char c; int n : 30 __attribute__((packed)); } n = { 1, 123456 };
        int main(void) {
            struct S l = { -2, 9 };
            n.n += 1;
            return (a.g == 1) + (a.h == 0) + (b.h == -3) + (l.g == -2) + (l.h == 9)
                 + (n.n == 123457) + (sizeof(struct S) == 5) + (sizeof n == 5) + 34;
        }
    ''', 42),
    "mode-on-typedef-and-enum-types": (r'''
        typedef enum { C = 1, D = 2 } B;
        typedef enum { N = -1, P = 1 } SB;
        enum E { E0, E1 = 0x80 };
        typedef int I;
        typedef unsigned short U;
        struct S { B __attribute__ ((mode (byte))) a; B __attribute__ ((__mode__ (__byte__))) b;
                   SB __attribute__((mode(QI))) c; enum E __attribute__((mode(QI))) e; };
        I __attribute__((mode(HI))) h = 32767;
        U __attribute__((mode(QI))) u = 255;
        int main(void) {
            struct S s = { C, D, N, E1 };
            h = h + 1; u = u + 1;
            return (sizeof(struct S) == 4) + (s.a == C) + (s.b == D) + (s.c == -1) + (s.e == 0x80)
                 + (h == -32768) + (u == 0) + (sizeof h == 2) + 34;
        }
    ''', 42),
    "aligned-typedef-objects-and-members": (r'''
        #include <stddef.h>
        #include <stdint.h>
        typedef int aint __attribute__((aligned(16)));
        typedef aint again;
        struct S { char c; aint x; };
        struct T { char c; again y; };
        char pad; aint g = 40;
        int main(void) {
            char lpad; aint l = 2; (void)lpad;
            return g + l + (int)((uintptr_t)&g % 16) + (int)((uintptr_t)&l % 16)
                 + (offsetof(struct S, x) == 16) + (sizeof(struct S) == 32) + (offsetof(struct T, y) == 16) - 3;
        }
    ''', 42),
    "transparent-union-arguments": (r'''
        struct A { int a; }; struct B { long skip; int b; };
        typedef union { struct A *a; struct B *b; const char *text; long long number; } any
            __attribute__((__transparent_union__));
        union __attribute__((transparent_union)) either { struct A *a; void *raw; };
        static int kind(int which, any value) {
            return which == 0 ? value.a->a : which == 1 ? value.b->b : which == 2 ? value.text[1] : (int)value.number;
        }
        static int empty(union either value) { return value.a == 0; }
        int main(void) {
            struct A a = {3}; struct B b = {9, 5}; any whole; int (*fp)(int, any) = kind;
            whole.a = &a;
            /* The number member is long long, not long, even at equal width. */
            return kind(0, &a) + kind(1, &b) + kind(2, "A!") + kind(3, 7LL) + fp(0, whole) + fp(1, &b)
                 + empty(0) + empty((void *)0) - empty(&a) - 16;
        }
    ''', 42),
    "inert-attributes-in-every-position": (r'''
        static int __attribute__((noinline, noclone)) helper(int x __attribute__((unused))) { return 40; }
        extern int proto(void) __attribute__((pure));
        int proto(void) { return 1; }
        static void *__attribute__((noinline)) self(void *p) { return p; }
        __attribute__((cold)) static int pick(int k) {
            switch (k) { case 0: k = 1; __attribute__((fallthrough)); default: break; }
            return k;
        }
        int main(void) {
            int (*fp)(void) = (int (__attribute__((noinline)) *)(void))proto;
            return helper(0) + fp() + pick(0) + (self(&fp) == &fp) - 1;
        }
    ''', 42),
}

GAPS = {
    "cleanup": "void f(int *p) {} int main(void) { int x __attribute__((cleanup(f))) = 1; return x; }",
    "weak": "extern int w __attribute__((weak)); int main(void) { return w; }",
    "aligned-typedef-in-sizeof": "typedef int aint __attribute__((aligned(16))); int main(void) { return sizeof(aint); }",
    "aligned-typedef-in-cast": "typedef int aint __attribute__((aligned(16))); int main(void) { return (aint)1; }",
    "aligned-typedef-pointer": "typedef int aint __attribute__((aligned(16))); aint *p; int main(void) { return 0; }",
    "aligned-typedef-parameter": "typedef int aint __attribute__((aligned(16))); int f(aint a) { return a; } int main(void) { return 0; }",
    "transparent-union-of-a-float": "typedef union { double d; long l; } u __attribute__((transparent_union)); int main(void) { return 0; }",
    "transparent-union-of-narrow-members": "typedef union { int i; void *p; } u __attribute__((transparent_union)); int main(void) { return 0; }",
    "transparent-struct": "struct s { void *p; } __attribute__((transparent_union)); int main(void) { return 0; }",
    "packed-enum": "enum __attribute__((packed)) E { A, B }; int main(void) { return 0; }",
    "unknown": "int x __attribute__((not_a_gcc_attribute)); int main(void) { return 0; }",
    "mode-on-pointer": "int *p __attribute__((mode(SI))); int main(void) { return 0; }",
    "mode-on-enum-definition": "enum __attribute__((unused)) { A, B } __attribute__((mode(QI))) e; int main(void) { return e; }",
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_gnu_attribute_programs_execute(name):
    source, expected = PROGRAMS[name]
    assert CEvaluator().evaluate(source) == expected


# sizeof and _Alignof of each record, as Clang lays it out. Only AAPCS64 counts
# the type of an unnamed bit-field in its record's alignment.
UNNAMED_BIT_FIELD_RECORDS = (
    ("struct {0} {{ char a; int : 0; char b; }}", (5, 1), (8, 4)),
    ("struct {0} {{ char a; int : 5; char b; }}", (3, 1), (4, 4)),
    ("struct {0} {{ char a; long long : 0; }}", (8, 1), (8, 8)),
    ("struct {0} {{ char a; int b : 3; short : 0; char c; }}", (4, 4), (4, 4)),
    ("struct __attribute__((packed)) {0} {{ char a; int : 0; char b; }}", (5, 1), (8, 4)),
    ("struct __attribute__((packed)) {0} {{ char a; int : 9; char b; }}", (4, 1), (4, 1)),
    ("union {0} {{ int : 20; char a; }}", (3, 1), (4, 4)),
    ("union {0} {{ int : 0; char a; }}", (1, 1), (4, 4)),
)


@pytest.mark.parametrize("target,column", (
    ("arm64-apple-darwin", 1), ("x86_64-unknown-linux-gnu", 1), ("aarch64-unknown-linux-gnu", 2)))
def test_unnamed_bit_fields_align_their_record_only_in_aapcs64(target, column):
    records = [row[0].format(f"R{index}") for index, row in enumerate(UNNAMED_BIT_FIELD_RECORDS)]
    tags = [record.split()[0] + f" R{index}" for index, record in enumerate(records)]
    source = ";\n".join(records) + ";\nint table[] = {" + ", ".join(
        f"sizeof({tag}), _Alignof({tag})" for tag in tags) + "};\n"
    compiled = CEvaluator(backend="self", target_triple=target).compile_translation_units(
        [TranslationUnit("records.c", None, source)], use_compile_cache=False, use_system_cpp=False)
    table = next(line for line in compiled[0][1].splitlines() if line.startswith("@table = "))
    values = [int(value) for value in re.findall(r"i32 (\d+)", table.split("] [", 1)[1])]
    assert values == [number for row in UNNAMED_BIT_FIELD_RECORDS for number in row[column]]


@pytest.mark.parametrize("name", GAPS)
def test_unmodeled_gnu_attributes_are_explicit_gaps(name):
    from pcc.frontends.c.codegen.c_declaration_state import CodegenError
    with pytest.raises(CodegenError, match="GNU attribute"):
        CEvaluator().evaluate(GAPS[name])


def test_windows_import_and_export_attributes_leave_the_program_unchanged():
    # Library headers put one of them on every public declaration of a Windows build.
    source = """
        #define API(kind) __attribute__((kind))
        API(dllimport) int twice(int value);
        API(dllexport) int shared = 40;
        API(dllexport) int twice(int value) { return value * 2; }
        int main(void) { return twice(1) + shared; }
    """
    assert CEvaluator().evaluate(source) == 42


def test_aligned_typedef_that_lowers_alignment_is_an_explicit_gap():
    from pcc.frontends.c.codegen.c_declaration_state import CodegenError
    with pytest.raises(CodegenError, match="lowers its type's alignment"):
        CEvaluator().evaluate("typedef int u32 __attribute__((aligned(1))); struct S { char c; u32 v; } s;"
                              "int main(void) { return s.v; }")


def test_unused_aligned_typedef_has_no_effect():
    assert CEvaluator().evaluate("typedef int aint __attribute__((aligned(16))); struct S { int x; };"
                                 "int main(void) { return sizeof(struct S) == sizeof(int) ? 42 : 1; }") == 42


def test_packed_bit_field_wider_than_eight_bytes_is_an_explicit_gap():
    from pcc.frontends.c.codegen.c_declaration_state import CodegenError
    with pytest.raises(CodegenError, match="spanning 9 bytes is not implemented"):
        CEvaluator().evaluate("struct __attribute__((packed)) W { char a : 3; long long b : 64; } w;"
                              "int main(void) { return (int)w.b; }")


def test_attributes_are_kept_on_the_ast_not_erased():
    from pcc.frontends.c.parse import make_c_parser
    from pcc.frontends.c.ast import c_ast
    ast = make_c_parser().parse("struct P { char c; int i; } __attribute__((packed, aligned(4))) p;"
                                "void *__attribute__((noinline)) f(void);")
    decl, function = ast.ext
    assert [a.name for a in decl.type.type.attributes] == ["packed", "aligned"]
    pointer = function.type.type
    assert isinstance(pointer, c_ast.PtrDecl) and [a.name for a in pointer.attributes] == ["noinline"]


SECTION_GAPS = {
    "member": ("struct S { int a __attribute__((section(\"__DATA,__x\"))); } s; int main(void) { return s.a; }",
               "GNU attribute 'section'"),
    "function": ("int f(void) __attribute__((section(\"__TEXT,__f\"))); int f(void) { return 0; }"
                 "int main(void) { return f(); }", "GNU attribute 'section'"),
    "extern-declaration": ("extern int x __attribute__((section(\"__DATA,__x\"))); int main(void) { return x; }",
                           "requires an object with static storage duration"),
    "automatic-object": ("int main(void) { int x __attribute__((section(\"__DATA,__x\"))) = 1; return x; }",
                         "GNU attribute 'section'"),
    "two-sections": ("int x __attribute__((section(\"__DATA,__x\"), section(\"__DATA,__y\"))); "
                     "int main(void) { return x; }", "conflicting GNU sections"),
    "not-a-string": ("int x __attribute__((section(1))); int main(void) { return x; }",
                     "GNU section takes one string literal"),
}


@pytest.mark.parametrize("name", SECTION_GAPS)
def test_section_outside_a_defined_static_object_is_an_explicit_gap(name):
    from pcc.frontends.c.codegen.c_declaration_state import CodegenError
    source, message = SECTION_GAPS[name]
    with pytest.raises(CodegenError, match=message):
        CEvaluator().evaluate(source)


# GCC "Common Variable Attributes" (section). Clang prints "16 13 4" and puts
# all three objects in __DATA,__pcc_place.
SECTION_PLACEMENT = r'''
    #include <stdio.h>
    __attribute__((section("__DATA,__pcc_place"))) int placed[3] = {7, 8, 9};
    __attribute__((section("__DATA,__pcc_place"))) static long tentative;
    int main(void) {
        static __attribute__((section("__DATA,__pcc_place"))) int local = 5;
        tentative += placed[1] + local;
        printf("%d %ld %d\n", placed[0] + placed[2], tentative, (int)((char *)&placed[1] - (char *)placed));
        return 42;
    }
'''


def test_section_reaches_the_ir_global():
    from pcc.driver.project import TranslationUnit
    units = CEvaluator().compile_translation_units(
        [TranslationUnit("place.c", "place.c", SECTION_PLACEMENT)], use_system_cpp=False)
    placed = [line for line in units[0][1].splitlines()
              if line.startswith("@") and 'section "__DATA,__pcc_place"' in line]
    assert len(placed) == 3, units[0][1]


# Mach-O sections are placed by the AArch64 Darwin backend.
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_section_places_objects_in_a_mach_o_data_section(tmp_path):
    source = tmp_path / "place.c"
    source.write_text(SECTION_PLACEMENT)
    binary = tmp_path / "place"
    built = subprocess.run([sys.executable, "-m", "pcc", "--backend=self", str(source), "-o", str(binary)],
                           capture_output=True, text=True, timeout=600)
    assert built.returncode == 0, built.stderr
    run = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout) == (42, "16 13 4\n")
    symbols = subprocess.run(["nm", "-m", str(binary)], capture_output=True, text=True, timeout=30).stdout
    placed = [line for line in symbols.splitlines() if "(__DATA,__pcc_place)" in line]
    assert len(placed) == 3, symbols


# Checks the AArch64 Darwin backend.
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
def test_non_mach_o_section_on_darwin_is_an_explicit_backend_gap():
    from pcc.backend import BackendUnavailable
    with pytest.raises(BackendUnavailable, match="plain __DATA,<name> section, got '.data.x'"):
        CEvaluator().evaluate('int x __attribute__((section(".data.x"))) = 1; int main(void) { return x; }')


# upb's linker array (upb/port/def.inc, Mach-O branch): ld64 defines
# section$start$/section$end$ symbols for __DATA,__la_items.
LINKER_ARRAY = r'''
    typedef struct { int number; int tag; } item;
    #define LA_APPEND(name) __attribute__((retain, used, section("__DATA,__la_" #name)))
    #define LA_DECLARE(name, type) \
      extern type const __start_la_##name __asm("section$start$__DATA$__la_" #name); \
      extern type const __stop_la_##name __asm("section$end$__DATA$" "__la_" #name); \
      LA_APPEND(name) type la_internal_empty_##name[1]
    LA_DECLARE(items, item);
    LA_APPEND(items) static item first[2] = {{3, 30}, {4, 40}};
    LA_APPEND(items) item second = {5, 50};
    int sum_items(void) {
      int s = 0;
      for (const item *p = &__start_la_items; p < &__stop_la_items; p++) s += p->number * 100 + p->tag;
      return s;
    }
'''
LINKER_ARRAY_MAIN = '#include <stdio.h>\nint sum_items(void);\nint main(void) { printf("%d\\n", sum_items()); return 0; }\n'


def reference_compiler():
    return shutil.which(os.environ.get("PCC_C_REFERENCE", "cc"))


@pytest.mark.integration
# section$start$ symbols are ld64's.
@pytest.mark.pcc_gate(platforms=("darwin",), machines=("arm64",))
# no reference C compiler
@pytest.mark.pcc_gate(probe=lambda: reference_compiler() is not None)
def test_linker_array_object_links_with_ld64_like_the_reference(tmp_path):
    source = tmp_path / "la.c"
    source.write_text(LINKER_ARRAY)
    main = tmp_path / "main.c"
    main.write_text(LINKER_ARRAY_MAIN)
    outputs = {}
    for name, compile_command in (
        ("pcc", [sys.executable, "-m", "pcc", "--backend=self", "--emit-obj", str(tmp_path / "pcc.o"), str(source)]),
        ("reference", [reference_compiler(), "-std=gnu11", "-O0", "-w", "-c", str(source),
                       "-o", str(tmp_path / "reference.o")]),
    ):
        built = subprocess.run(compile_command, capture_output=True, text=True, timeout=600)
        assert built.returncode == 0, built.stderr
        symbols = subprocess.run(["nm", "-m", str(tmp_path / f"{name}.o")],
                                 capture_output=True, text=True, timeout=30).stdout
        assert "(undefined) external section$start$__DATA$__la_items" in symbols, symbols
        assert "(undefined) external section$end$__DATA$__la_items" in symbols, symbols
        # clang adds a local ltmp label; pcc qualifies the static's name with
        # its translation unit.
        placed = sorted(line.split()[-1] for line in symbols.splitlines()
                        if "(__DATA,__la_items)" in line and not line.split()[-1].startswith("ltmp"))
        assert len(placed) == 3 and placed[0].endswith("first"), symbols
        assert placed[1:] == ["_la_internal_empty_items", "_second"], symbols
        binary = tmp_path / name
        linked = subprocess.run([reference_compiler(), str(tmp_path / f"{name}.o"), str(main), "-o", str(binary)],
                                capture_output=True, text=True, timeout=60)
        assert linked.returncode == 0, linked.stderr
        outputs[name] = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30).stdout
    assert outputs["pcc"] == outputs["reference"] == "1320\n"


# GCC for MinGW lays out bit-fields as Microsoft's compiler does.
BIT_FIELD_LAYOUTS = ("packed-bit-field-layout", "packed-bit-field-odd-window",
                     "packed-bit-field-wide-window", "packed-bit-field-initializers")


@pytest.mark.integration
# no reference C compiler
@pytest.mark.pcc_gate(probe=lambda: reference_compiler() is not None)
@pytest.mark.parametrize("name", [
    pytest.param(name, marks=pytest.mark.pcc_gate(platforms=("linux", "darwin")))
    if name in BIT_FIELD_LAYOUTS else name
    for name in PROGRAMS
])
def test_gnu_attribute_programs_match_the_reference_compiler(name, tmp_path):
    source, expected = PROGRAMS[name]
    unit = tmp_path / "original.c"
    unit.write_text(source)
    binary = tmp_path / "reference"
    built = subprocess.run([reference_compiler(), "-std=gnu11", "-O0", "-w", str(unit), "-o", str(binary)],
                           capture_output=True, timeout=60)
    assert built.returncode == 0, built.stderr
    assert subprocess.run([str(binary)], capture_output=True, timeout=30).returncode == expected


def test_transparent_union_argument_must_match_a_member():
    from pcc.frontends.c.codegen.c_declaration_state import CodegenError
    unit = "typedef union { void *p; char *q; } u __attribute__((transparent_union)); int f(u v) { return v.p == 0; } "
    for argument in ("1", "2.0"):
        with pytest.raises(CodegenError, match="matches no member"):
            CEvaluator().evaluate(unit + "int main(void) { return f(" + argument + "); }")


def test_external_preprocessor_keeps_only_type_attributes():
    from pcc.frontends.c.preprocessor_compat import _ATTRIBUTE_MARK as mark, keep_type_attributes
    text = (f'int f(int) {mark} ((nonnull(1), section(")\\"("))) {mark} ((cold));\n'
            f"typedef union {{ int *p; }} u {mark} ((__transparent_union__));\nint x;\n")
    assert keep_type_attributes(text) == (
        "int f(int)  ;\ntypedef union { int *p; } u __attribute__((__transparent_union__));\nint x;\n")
    assert keep_type_attributes("int x;\n") == "int x;\n"
