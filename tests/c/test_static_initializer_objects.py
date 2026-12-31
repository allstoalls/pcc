"""A const object as an operand of a constant initializer.

C17 6.6p10 lets an implementation accept more forms of constant expressions in
an initializer than 6.6 names. GCC and Clang take the value of an initialized
const arithmetic object, and libuv is written for them. An integer constant
expression (6.6p6) has a fixed list of operands, so that an enumerator, a
bit-field width or a case label still refuses the object.
"""
import pytest

from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from tests.owned_c_execution import compile_and_run_owned_c

TARGETS = ("arm64-apple-darwin", "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "x86_64-pc-windows-msvc")

PROGRAM = r"""
#include <stdio.h>
static const int read_events = 1;
static const unsigned char narrow = 300;
static const double half = 0.5;
const long shared = -7;
static const int all_events = read_events | 4;
static const int chained = all_events * 10 + narrow;
static const float scaled = half * 3;
static const int cut = half * 5 + scaled;
static const long table[] = {shared, read_events, [4] = all_events << 2};
struct pair { short low; double high; };
static struct pair pairs[2] = {{all_events, half}, {.high = half + 1, .low = shared}};
static const char *names[] = {"a", "b", "c", "d", "e", "f"};
static const char *const picked = "abcdef" + all_events - 1;
static const _Bool set = half;
int main(void) {
    const int read_events = 100;
    static const int inner = 20;
    static int counter = inner + 2;
    {
        static const int inner = 3;
        static int nested = inner * 2;
        counter += nested;
    }
    printf("%d %d %.2f %d %ld %ld %zu\n", all_events, chained, scaled, cut, table[0], table[4], sizeof table / sizeof *table);
    printf("%d %.1f %d %.1f %s %s %d %d\n", pairs[0].low, pairs[0].high, pairs[1].low, pairs[1].high, names[all_events],
           picked, set, counter + read_events);
    return 0;
}
"""
OUTPUT = """5 94 1.50 4 -7 20 5
5 0.5 -7 1.5 f ef 1 128
"""
REFUSED = {
    "enumerator": "static const int a = 1; enum { E = a };",
    "bit-field": "static const int a = 1; struct s { int b : a; };",
    "case": "static const int a = 1; int f(int x) { switch (x) { case a: return 1; } return 0; }",
    "assertion": "static const int a = 1; _Static_assert(a, \"no\");",
    "not-const": "static int a = 1; static int b = a;",
    "volatile": "static const volatile int a = 1; static int b = a;",
    "no-value": "extern const int a; static int b = a;",
    "later-value": "extern const int a; static int b = a; const int a = 1;",
    "thread": "static const _Thread_local int a = 1; static int b = a;",
}


def _compile(source, target):
    return CEvaluator(backend="self", target_triple=target).compile_translation_units(
        [TranslationUnit("unit.c", None, source)], use_compile_cache=False, use_system_cpp=False)


@pytest.mark.parametrize("target", TARGETS)
def test_accepted_on_every_target(target):
    _compile(PROGRAM, target)


def test_values():
    run = compile_and_run_owned_c(PROGRAM)
    assert (run.returncode, run.stdout, run.stderr) == (0, OUTPUT, "")


@pytest.mark.parametrize("source", REFUSED.values(), ids=REFUSED)
def test_refused(source):
    with pytest.raises(Exception) as caught:
        _compile(source + "\nint main(void) { return 0; }\n", TARGETS[0])
    assert "onstant" in str(caught.value) or "initializer" in str(caught.value), caught.value
