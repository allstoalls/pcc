"""C programs whose meaning the value passes and the call types must not change."""
from pathlib import Path

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, _compile_preprocessed_translation_unit_artifact

TARGETS = ["arm64-apple-darwin", "aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu"]
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures/native/builtin_setjmp.c"


def _ir(source, target):
    return _compile_preprocessed_translation_unit_artifact("unit", source, target_triple=target)["ir_text"]


@pytest.mark.parametrize("body", [
    "int n = 4; int v[n]; v[2] = 3; return v[2];",
    "int n; n = k; int v[n]; v[2] = 3; return v[2];",
    "int n = 2, m = 3; int v[2][n * m]; v[1][5] = 3; return v[1][5];",
])
def test_a_variable_may_serve_only_as_an_array_length(body):
    assert CEvaluator().evaluate("int main(void) { int k = 4; " + body + " }") == 3


@pytest.mark.parametrize("target", TARGETS)
def test_a_definition_with_an_empty_list_takes_no_arguments(target):
    text = _ir("int g(); int f() { return 3; } int main() { return f() + f(1, 2.0) + g(4); }", target)
    assert "define i32 @f() " in text and "define i32 @main() " in text
    # Calls still pass what they name, and an undefined function stays open.
    assert "(i32 1, double " in text and "declare i32 @g(...)" in text


@pytest.mark.parametrize("target", TARGETS)
def test_a_bare_return_from_a_value_function(target):
    assert "ret i32 0" in _ir("int f(int a) { if (a) return; return 5; }", target)


@pytest.mark.parametrize("target", TARGETS)
def test_builtin_setjmp_writes_one_word_of_its_buffer(target):
    text = _ir("void *buffer[5]; int f(void) { return __builtin_setjmp(buffer); }"
               "void g(void) { __builtin_longjmp(buffer, 1); }", target)
    assert "alloca [40 x i64]" in text and "@_setjmp(ptr" in text and "@_longjmp(ptr" in text


@pytest.mark.parametrize("call", ["memset(p, 88, n)", "memset(p, 0, n)", "__builtin_memset(p, 88, n)", "__builtin_memset(p, 0, 7)"])
def test_every_spelling_of_a_renamed_library_function_uses_its_name(call):
    text = _ir('extern void *memset(void *, int, unsigned long) __asm("my_memset");'
               "void f(char *p, unsigned long n) { " + call + "; }", TARGETS[1])
    assert "$my_memset(ptr" in text and "@memset(" not in text and "@llvm.memset" not in text


def test_a_length_may_be_the_only_use_of_an_extern_object():
    text = _ir("extern long x; char y[sizeof(x)]; char *f(void) { return y; }", TARGETS[1])
    assert "[8 x i8]" in text


def test_variables_keep_their_values_across_builtin_jumps(capfd):
    assert CEvaluator().evaluate(FIXTURE.read_text()) == 0
    assert capfd.readouterr().out == "3 9 77 99 5\n"
