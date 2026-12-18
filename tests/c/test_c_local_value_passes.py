"""The C AST passes must not reuse or drop a value that can change.

Each function runs three times with i = 0, 1, 2. The expected results are the
ones Clang and GCC produce; the passes run at every optimization level.
"""
import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator
from pcc.frontends.python.pipeline_targets import host_target_triple
from tests.owned_c_execution import compile_and_run_owned_c

# A static object is initialized once (C11 6.2.4p3), so its initializer is not
# an assignment the next `= 0` can reuse, and storing to it is never dead.
STATICS = {
    "static int a = 0; int b = 0; a += 5; return b + a;": (5, 10, 15),
    "static int calls = 0; int count = 0; calls++; count++; return calls * 100 + count;": (101, 201, 301),
    "static int p = 0; static int q = 0; p++; q += 2; return p * 10 + q;": (12, 24, 36),
    "static _Thread_local int p = 0; static _Thread_local int q = 0; p++; q += 2; return p * 10 + q;":
        (12, 24, 36),
    "static int a = 1 + 2; int b = 1 + 2; a++; b++; int c = 1 + 2; return a * 100 + b * 10 + c;":
        (443, 543, 643),
    "static int y; int x = y; y = y + 5; return x;": (0, 5, 10),
    "static int y; int x = y; y = 5; return x * 10 + y;": (5, 55, 55),
    "static int y; static int z = 1; int r = y * 10 + z; y = 4; z = 5; return r;": (1, 45, 45),
}
# `int x = i;` keeps the old value when i changes or another i is in scope.
COPIES = {
    "int x = i; i = 5; return x * 10 + i;": (5, 15, 25),
    "int x = i; i++; return x * 10 + i;": (1, 12, 23),
    "int x = i; if (i > 0) i = 7; return x * 10 + i;": (0, 17, 27),
    "int x = i; for (; i < 3; i++) shared++; return x * 10 + i;": (3, 13, 23),
    "int x = i; { int i = 9; return x * 10 + i; }": (9, 19, 29),
    "int x = i; int y = x; int z = y; i -= 1; return x + y * 10 + z * 100 + i * 1000;": (-1000, 111, 1222),
    "int x = shared; bump(); return shared - x;": (3, 3, 3),
    "int x = i; int y = x; return x * 10 + y;": (0, 11, 22),
}
# A label is reached without running the statements before it.
JUMPS = {
    "int b = 2, x = i + b, y, z, n = 0; L: n++; y = i + b; z = i + b; i++; if (n < 3) goto L;"
    " return x * 100 + z * 10 + y;": (244, 355, 466),
    "int b = 1, n = 0, a = i, x = a + b, y = 0; if (i == 100) { L: n++; } y = a + b; a++;"
    " if (n < 2) goto L; return x * 10 + y;": (13, 24, 35),
    "int a = i, b = 1, x = 0, y = 0, z = 0; switch (i) { case 0: do { x = a + b; case 1: y = a + b;"
    " z = a + b; a += 2; } while (++i < 3); } return x * 100 + y * 10 + z;": (555, 444, 0),
}
CASES = {**STATICS, **COPIES, **JUMPS}


def _program():
    functions = "".join(f"int f{n}(int i) {{ {body} }}\n" for n, body in enumerate(CASES))
    calls = "".join(f"    for (int i = 0; i < 3; i++) printf(\"%d \", f{n}(i)); printf(\"\\n\");\n"
                    for n in range(len(CASES)))
    return ("int printf(const char *, ...);\nstatic int shared;\nvoid bump(void) { shared += 3; }\n"
            + functions + "int main(void) {\n" + calls + "    return 0;\n}\n")


def test_local_values_survive_the_default_passes():
    result = compile_and_run_owned_c(_program())
    assert result.returncode == 0, result.stderr
    actual = [tuple(int(value) for value in line.split()) for line in result.stdout.splitlines()]
    assert dict(zip(CASES, actual, strict=True)) == CASES


@pytest.mark.parametrize("storage", ("static", "volatile", "extern"))
def test_a_store_to_a_lasting_object_is_kept(storage):
    from pcc.driver.project import TranslationUnit

    source = f"void f(void) {{ {storage} int kept; kept = 12345; }}"
    units = CEvaluator(target_triple=host_target_triple(), backend="self").compile_translation_units(
        [TranslationUnit("kept.c", None, source)], use_system_cpp=False, use_compile_cache=False)
    assert "12345" in units[0][1]
