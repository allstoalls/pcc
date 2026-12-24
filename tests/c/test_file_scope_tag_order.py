"""A tag defined together with an object is usable by every later type.

File scope is lowered in two passes, types first. ``struct S {...} object;``
belonged to the second pass, so a later ``struct U { struct S items[4]; };``
met an incomplete ``struct S``.
"""

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator, TranslationUnit

DECLARATIONS = {
    "object": "struct S { int a; } u; struct U { struct S s[4]; } ; struct U b;",
    "nested": "struct S { struct T { int a; } t; } u; struct U { struct S s[4]; }; struct U b;",
    "pointer": "struct S { int a; } *u; struct U { struct S s[4]; }; struct U b;",
    "union": "union S { int a; } u; struct U { union S s[4]; }; struct U b;",
    "function": "struct S { int a; } f(void) { struct S x = {1}; return x; }"
                " struct U { struct S s[4]; }; struct U b;",
    "enumerators": "enum { N = 4 } e; struct U { int s[N]; }; struct U b;",
    "earlier-object-size": "int q[2]; struct S { char a[sizeof q / 2]; } u; struct U { struct S s[4]; }; struct U b;",
}


@pytest.mark.parametrize("name", DECLARATIONS)
def test_later_types_see_the_tag(name):
    source = DECLARATIONS[name] + " _Static_assert(sizeof(b) == 16, \"size\"); int main(void) { return 0; }"
    CEvaluator().compile_translation_units(
        [TranslationUnit("tags.c", "tags.c", source)], use_system_cpp=False, frontend_opt_level=0)
