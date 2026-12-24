"""A wide string literal is an array of the target's ``wchar_t``."""
import pytest

from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.c.parse.c_parser import CParser
from tests.owned_c_execution import compile_and_run_owned_c

SOURCE = """
typedef %s wchar_t;
wchar_t all[] = L"a\u4f60\U0001f40d";
const wchar_t *shared = L"\u4f60";
int local(int i) { wchar_t s[] = L"h\u4f60"; return s[i] + shared[0]; }
int direct(void) { return L"\uffe5"[0]; }
_Static_assert(sizeof(L"ab") == 3 * sizeof(wchar_t), "three elements");
"""


@pytest.mark.parametrize("target,spelling,element,units,extension", (
    ("x86_64-pc-windows-msvc", "unsigned short", "i16", (0x61, 0x4F60, 0xD83D, 0xDC0D, 0), "zext"),
    ("x86_64-unknown-linux-gnu", "int", "i32", (0x61, 0x4F60, 0x1F40D, 0), None),
    ("aarch64-unknown-linux-gnu", "unsigned int", "i32", (0x61, 0x4F60, 0x1F40D, 0), None),
))
def test_literals_use_the_target_element(target, spelling, element, units, extension):
    generator = CCodeGenerator()
    generator.module.triple = target
    generator.generate_code(CParser().parse(SOURCE % spelling))
    text = str(generator.module)
    values = ", ".join(f"{element} {unit}" for unit in units)
    assert f"@all = global [{len(units)} x {element}] [{values}]" in text
    assert f"[2 x {element}] [{element} 20320, {element} 0]" in text
    assert f"[2 x {element}] [{element} 65509, {element} 0]" in text
    if extension:
        assert " sext i16 " not in text and text.count(f" {extension} i16 ") == 3


def test_wide_strings_execute():
    result = compile_and_run_owned_c("""
        #include <stddef.h>
        int printf(const char *, ...);
        int main(void) {
            wchar_t text[] = L"h\u4f60";
            const wchar_t *shared = L"\uffe5";
            printf("%d %04X %04X %d\\n", (int)(sizeof text / sizeof(wchar_t)), (unsigned)text[1],
                   (unsigned)shared[0], L"\uffe5"[0] > 0);
            return 0;
        }
    """)
    assert (result.returncode, result.stdout) == (0, "3 4F60 FFE5 1\n"), result.stderr
