"""C names that start like the assembler's own labels stay ordinary symbols."""

import pytest

from pcc.driver.project import TranslationUnit
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator


@pytest.mark.parametrize("name", ("LZ_total", "L_total", "L", "L_main_bb0", "_L_total"))
def test_function_and_variable_cross_translation_units(name):
    provider = f"int {name}_value = 40;\nint {name}(int n) {{ return n > 1 ? n : 2; }}\n"
    user = (
        f"extern int {name}_value;\nint {name}(int n);\n"
        f"int main(void) {{ return {name}_value + {name}(0); }}\n"
    )
    units = [TranslationUnit(name="provider.c", path="", source=provider),
             TranslationUnit(name="user.c", path="", source=user)]
    assert CEvaluator().evaluate_translation_units(units, optimize=True) == 42


@pytest.mark.parametrize("name", ("LZ_total", "L_total", "L", "L_main_bb0"))
def test_unreferenced_definition_next_to_its_caller(name):
    source = (
        f"int {name}(int n) {{ if (n > 1) return n; return 2; }}\n"
        f"int other(int n) {{ return n ? {name}(n) : 40; }}\n"
        f"int main(void) {{ return other(0) + {name}(0); }}\n"
    )
    assert CEvaluator().evaluate(source, optimize=True) == 42
