"""C programs whose meaning the value passes and the call types must not change."""
from pathlib import Path

import pytest

from pcc.frontends.c.c_builtin_compat import normalize_builtin_type_compat
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, _compile_preprocessed_translation_unit_artifact

TARGETS = ["arm64-apple-darwin", "aarch64-unknown-linux-gnu", "x86_64-unknown-linux-gnu"]
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/native"


def _ir(source, target):
    source = normalize_builtin_type_compat(source, target)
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


@pytest.mark.parametrize("name, expected", [
    ("builtin_setjmp", "3 9 77 99 5\n"), ("alloca_each_call", "12345685 1000 0\n"),
    ("variadic_alloca", "18587357997380.0 1000\n"),
    ("large_struct_values", "475193511 1860412069 1852692192 1330030441 "
                            "3502991369 3011567132 2617329812 1875339695\n"),
])
def test_programs_print_what_gcc_prints(capfd, name, expected):
    assert CEvaluator().evaluate((FIXTURES / (name + ".c")).read_text()) == 0
    assert capfd.readouterr().out == expected


@pytest.mark.parametrize("target", TARGETS)
@pytest.mark.parametrize("source", [
    "void use(char *); void f(int n) { for (int i = 0; i < n; i++) use(__builtin_alloca(16)); }",
    "void use(char *); void f(int n) { use(__builtin_alloca(n)); }",
    "void use(char *); void f(void) { use(__builtin_alloca(24)); }",
    "void use(int *); void f(void) { int n = 4; int v[n]; use(v); }",
    "void use(int *); void f(int n) { for (int i = 1; i < n; i++) { int v[i]; use(v); } }",
    "void use(void *); void f(int n, ...) { __builtin_va_list l; __builtin_va_start(l, n);"
    " use(__builtin_alloca(__builtin_va_arg(l, int))); __builtin_va_end(l); }",
])
def test_every_target_lowers_stack_storage_of_unknown_size(target, source):
    from pcc.backend.owned_object_emit import emit_owned_object
    assert emit_owned_object(_ir(source, target), target)


@pytest.mark.parametrize("target", [*TARGETS, "x86_64-w64-windows-gnu"])
def test_the_code_of_a_structure_copy_does_not_grow_with_the_structure(target):
    """GCC's pr23135.c passes 128 KiB by value and took 1.5 million instructions."""
    from pcc.backend.owned_object_emit import emit_owned_object
    sizes = []
    for length in (4096, 1 << 17):
        source = ("typedef struct { char c[%d]; } T; int use(T v); T *p, *q; T give(int k) { T v = {0}; "
                  "__builtin_memset(q, 7, sizeof v); use(*p); return k ? *q : v; }" % length)
        sizes.append(len(emit_owned_object(_ir(source, target), target)))
    assert abs(sizes[1] - sizes[0]) < 200 and sizes[1] < 8000


@pytest.mark.parametrize("target", TARGETS)
def test_a_library_function_without_a_header_takes_a_va_list(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    source = ("int f(char *p, const char *t, ...) { __builtin_va_list l; __builtin_va_start(l, t);"
              " int r = vsprintf(p, t, l); __builtin_va_end(l); return r; }")
    text = _ir(source, target)
    assert emit_owned_object(text, target)
    # The callee may change its copy only.
    assert ("va_list.copy" in text) == (target == "aarch64-unknown-linux-gnu")
