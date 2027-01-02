"""A name that one function defines again keeps its meaning everywhere else.

The SSA builder has one table of typedefs, tags and enumerators for a whole
unit. A function's own enumerator replaced the one of the file in it, and the
next function that read the name returned the wrong constant.
"""
from pcc.frontends.c.evaluator.c_evaluator import _compile_preprocessed_translation_unit_artifact
from tests.owned_c_execution import compile_and_run_owned_c

PROGRAM = r"""
int printf(const char *, ...);
typedef int T;
struct S { int a, b; };
enum { Z = 7, NEG = -7 / 2, REM = -7 % 3, WIDE = sizeof(int), NEXT };
int object = 5;
int own_typedef(int x) { typedef char T; T y = x; return y; }
int file_typedef(int x) { T y = x; return y; }
int own_tag(void) { struct S { char a; long long b; } s; s.a = 1; s.b = 2; return s.a + s.b + sizeof(struct S); }
int file_tag(struct S *p) { p->b = 9; return p->a + p->b + (int)sizeof(struct S); }
int own_enumerator(void) { enum E { Z = 9 } v = Z; return v; }
int file_enumerator(void) { return Z; }
int hidden_object(void) { enum { object = 1 } v = object; return v; }
int file_object(void) { return object; }
int first(int x) { enum { P = 1 } v = P; switch (x) { case P: return 10 + v; default: return 0; } }
int second(int x) { enum { P = 2 } v = P; switch (x) { case P: return 20 + v; default: return 0; } }
int values(void) { return NEG * 100 + REM; }
int unknown(void) { return WIDE * 10 + NEXT; }
int main(void)
{
    struct S s = {1, 2};
    printf("%d %d %d %d\n", own_typedef(300), file_typedef(300), own_tag(), file_tag(&s));
    printf("%d %d %d %d\n", own_enumerator(), file_enumerator(), hidden_object(), file_object());
    printf("%d %d %d %d\n", first(1), first(2), second(1), second(2));
    printf("%d %d\n", values(), unknown());
    return 0;
}
"""
OUTPUT = "44 300 19 18\n9 7 1 5\n11 0 0 22\n-301 45\n"


def test_a_local_definition_stays_in_its_function():
    result = compile_and_run_owned_c(PROGRAM)
    assert (result.returncode, result.stdout) == (0, OUTPUT), result.stderr


def test_an_enumerator_that_the_builder_cannot_compute_costs_only_its_readers():
    # It used to end the SSA passes for the whole file, without a word.
    artifact = _compile_preprocessed_translation_unit_artifact(
        "probe.c", "enum { A = sizeof(int), B, C = 3 }; int b(void) { return B; } int c(void) { return C; }",
        frontend_opt_level=2)
    assert artifact["pass_report"]["stats"]["ssa.bootstrap.success"]
    assert "ret i32 5" in artifact["ir_text"] and "ret i32 3" in artifact["ir_text"]
