"""#pragma pack in C: GCC manual, "Structure-Layout Pragmas", and Clang's names, values after `pop` and macros in the arguments."""
import re
import subprocess

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit
from pcc.frontends.c.preprocessor import preprocess
from tests.c.test_c_gnu_attributes import reference_compiler
from tests.owned_c_execution import compile_and_run_owned_c

PROGRAM = r"""
#include <stdio.h>
#pragma pack(push, 2)
struct InHeader { char c; long l; };
struct AfterHeader { char c; long l; };
#pragma pack(pop)
struct Plain { char c; long l; };
#define N 4
#define PACKED(n) _Pragma("pack(push, 1)") struct n { char c; int i; } _Pragma("pack(pop)")
#pragma pack(N)
struct Four { char c; long l; struct Plain p; };
#pragma pack()
PACKED(One); struct AfterOne { char c; int i; };
#pragma pack(push, outer, 1)
#pragma pack(push, 2)
#pragma pack(push, 8)
#pragma pack(pop, outer)
struct AfterNamed { char c; int i; };
#pragma pack(push, 1)
#pragma pack(pop, 2)
struct PopValue { char c; int i; };
#pragma pack(0)
struct Zero { char c; int i; };
#pragma pack(pop)
struct Unmatched { char c; int i; };
#pragma pack(show)
#pragma pack(1)
struct Forward;
struct Outer { char a; struct { char b; int i; } in; union { long l; char d[3]; } u; int arr[2]; } __attribute__((aligned(4)));
typedef struct { char c; double d; } Typed;
struct Plain copy;
enum E { A, B };
#pragma pack()
struct Forward { char c; int i; };
struct Holds { char c; Typed t; long l; };
#pragma pack(2)
struct Bits { unsigned a : 3; unsigned b : 31; unsigned long long c : 40; char d; int : 0; char e; };
#pragma pack()
#define S(t) (int)sizeof(t), (int)_Alignof(t)
static struct Four table[3] = {{1, 2, {3, 4}}, {5, 6, {7, 8}}};
long sum(const struct Four *p, int n) { long r = 0; for (int i = 0; i < n; i++) r += p[i].l + p[i].p.l + p[i].c; return r; }
struct Four pass(struct Four v) { v.l++; return v; }
int main(void) {
    printf("%d %d %d %d %d %d\n", S(struct InHeader), S(struct AfterHeader), S(struct Plain));
    printf("%d %d %d %d %d %d\n", S(struct Four), S(struct One), S(struct AfterOne));
    printf("%d %d %d %d %d %d %d %d\n", S(struct AfterNamed), S(struct PopValue), S(struct Zero), S(struct Unmatched));
    printf("%d %d %d %d %d %d %d %d\n", S(struct Outer), S(Typed), S(struct Forward), S(struct Holds));
    struct Bits b = {5, 0x7abcdef1, 0xabcdef1234ULL, 'x', 'y'};
    b.b ^= 0x3; b.c += 1;
    printf("%d %d %u %x %llx %c %c\n", S(struct Bits), b.a, b.b, (unsigned long long)b.c, b.d, b.e);
    struct Four r = pass(table[1]);
    struct Outer o = {1, {2, 3}, {4}, {5, 6}}, *p = &o;
    p->in.i += 10; p->arr[1] *= 7;
    printf("%ld %ld %d %d %ld %d\n", sum(table, 3), r.l, r.c, p->in.i, p->u.l, p->arr[1]);
    printf("%d\n", (int)((char *)&o.arr - (char *)&o));
    return 0;
}
"""
EXPECTED = """\
10 2 10 2 16 8
28 4 5 1 8 4
8 4 6 2 8 4 8 4
24 4 9 1 8 4 24 8
14 2 5 7abcdef2 abcdef1235 x y
26 7 5 13 4 42
14
"""
# The size and alignment of each record under the pragma: Clang and GCC agree.
RECORDS = (
    ("pack(1)", "struct S { char c; long long l; }", 9, 1),
    ("pack(4)", "struct S { char c; long long l; }", 12, 4),
    ("pack(8)", "struct S { char c; long long l; }", 16, 8),
    ("pack(2)", "struct S { char c; int i __attribute__((aligned(8))); }", 6, 2),
    ("pack(2)", "struct __attribute__((aligned(8))) S { char c; int i; }", 8, 8),
    ("pack(4)", "struct __attribute__((packed)) S { char c; long long l; }", 9, 1),
    ("pack(2)", "struct S { char c; int b : 30; }", 6, 2),
    ("pack(1)", "union S { long long l; char c[9]; }", 9, 1),
    ("pack(1)", "union S { long long a : 3; }", 1, 1),
    ("pack()", "union __attribute__((packed)) S { long long a : 3; }", 1, 1),
    ("pack(2)", "struct S { int a[3]; union { double d; char c; } u; }", 20, 2),
)


def test_program_prints_the_layouts(pcc_runtime_archive):
    result = compile_and_run_owned_c(PROGRAM)
    assert (result.returncode, result.stdout) == (0, EXPECTED), result.stderr


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: reference_compiler() is not None)
def test_reference_compiler_prints_the_same(tmp_path):
    unit, binary = tmp_path / "original.c", tmp_path / "reference"
    unit.write_text(PROGRAM)
    subprocess.run([reference_compiler(), "-w", str(unit), "-o", str(binary)], check=True, timeout=60)
    assert subprocess.run([str(binary)], capture_output=True, text=True, timeout=30).stdout == EXPECTED


def table(source, target=None):
    """The numbers in the C array `table`."""
    compiled = CEvaluator(backend="self", **({"target_triple": target} if target else {})).compile_translation_units(
        [TranslationUnit("unit.c", None, source)], use_compile_cache=False, use_system_cpp=False)
    line = next(line for line in compiled[0][1].splitlines() if line.startswith("@table = "))
    return [int(value) for value in re.findall(r"i32 (\d+)", line.split("] [", 1)[1])]


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin"))
def test_record_layouts(target):
    source, queries = "", []
    for index, (pragma, record, _size, _alignment) in enumerate(RECORDS):
        name = "S" + str(index)
        source += "#pragma " + pragma + "\n" + record.replace(" S {", " " + name + " {") + ";\n"
        queries.extend(query + "(" + record.split()[0] + " " + name + ")" for query in ("sizeof", "_Alignof"))
    values = table(source + "int table[] = {" + ", ".join(queries) + "};\n", target)
    assert values == [value for row in RECORDS for value in row[2:]]


@pytest.mark.parametrize("arguments", ("pack(3)", "pack(push, 1, 2)", "pack(pop, a, b)", "pack 1", "pack(-1)"))
def test_malformed_arguments_are_errors(arguments, tmp_path):
    with pytest.raises(RuntimeError, match="malformed #pragma pack"):
        preprocess("#pragma " + arguments + "\nint x;\n", base_dir=str(tmp_path))


def test_the_pragma_of_a_header_reaches_the_file_that_includes_it(tmp_path):
    (tmp_path / "pack.h").write_text("#pragma pack(push, 1)\n")
    text = preprocess('#include "pack.h"\nstruct S { char c; int i; };\n#pragma pack(pop)\n', base_dir=str(tmp_path))
    assert table(text + "\nint table[] = {sizeof(struct S), 7};\n") == [5, 7]
