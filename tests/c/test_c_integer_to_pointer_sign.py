"""C17 6.3.2.3p5: a narrower signed integer keeps its value in the conversion to a pointer.

The result is implementation-defined. Every reference compiler for the
supported targets sign-extends a signed operand and zero-extends an unsigned
one, and programs compare pointers with `(void *)-1`.
"""
import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

PROGRAMS = {
    "constant": "char *p = (char *)-1; return (long)p == -1 ? 42 : 0;",
    "int-variable": "int v = -1; char *p = (char *)v; return (long)p == -1 ? 42 : 0;",
    "short-variable": "short v = -2; char *p = (char *)v; return (long)p == -2 ? 42 : 0;",
    "unsigned-variable": "unsigned v = 0xffffffffu; char *p = (char *)v; return (long)p == 0xffffffffL ? 42 : 0;",
    "unsigned-constant": "char *p = (char *)0xffffffffu; return (long)p == 0xffffffffL ? 42 : 0;",
    "long-variable": "long v = -3; char *p = (char *)v; return (long)p == -3 ? 42 : 0;",
}


@pytest.mark.parametrize("name", PROGRAMS)
def test_integer_operands_keep_their_value(name):
    assert CEvaluator().evaluate("int main(void) { " + PROGRAMS[name] + " }") == 42


def test_file_scope_initializer_keeps_its_value():
    source = "char *p = (char *)-1; int main(void) { return (long)p == -1 ? 42 : 0; }"
    assert CEvaluator().evaluate(source) == 42
