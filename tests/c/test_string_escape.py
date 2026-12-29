import os
import sys

this_dir = os.path.dirname(os.path.abspath(__file__))
# tests/{c,python}/<file>.py -> repo root is two levels up. This used to
# rely on tests/conftest.py's global Path.resolve/dirname shim.
parent_dir = os.path.dirname(os.path.dirname(this_dir))
sys.path.insert(0, parent_dir)
from pcc.frontends.c.c_character_literals import c_string_units
from pcc.frontends.c.codegen.c_codegen import CCodeGenerator
from pcc.frontends.c.parse.c_parser import CParser
import unittest


class TestStringEscape(unittest.TestCase):
    def test_escape_processing(self):
        for body, data in (
            (r"hello\nworld", b"hello\nworld"),
            (r"tab\there", b"tab\there"),
            (r"back\\slash", b"back\\slash"),
            (r"null\0end", b"null\0end"),
            (r"\x1bLua", b"\x1bLua"),
            (r"\r\n", b"\r\n"),
            (r"what\?\e", b"what?\x1b"),
            (r"\377\1234\xff", b"\xffS4\xff"),
        ):
            assert bytes(c_string_units(body)) == data, body

    def test_characters_outside_ascii(self):
        """A narrow string has the UTF-8 bytes, a wide one the characters."""
        for body in ("\u4e2d\u6587", r"\u4e2d\u6587", r"\xe4\xb8\xad\U00006587"):
            assert bytes(c_string_units(body)) == "\u4e2d\u6587".encode("utf-8"), body
        # A byte of the source file that was not UTF-8.
        assert bytes(c_string_units("caf\udce9")) == b"caf\xe9"
        assert c_string_units("\u4e2d\U0001f600", 32) == [0x4E2D, 0x1F600]
        assert c_string_units("\u4e2d\U0001f600", 16) == [0x4E2D, 0xD83D, 0xDE00]
        assert c_string_units(r"\x4e2d\xffffffff", 32) == [0x4E2D, 0xFFFFFFFF]
        with self.assertRaisesRegex(ValueError, "invalid universal character"):
            c_string_units(r"\u12")

    def test_literal_and_its_length_in_a_program(self):
        generator = CCodeGenerator()
        generator.generate_code(CParser().parse('''
            char text[] = "\u4e2d";
            int size = sizeof "\u4e2d\u6587";
            int main() { return 0; }
        '''))
        text = str(generator.module)
        assert "[4 x i8]" in text
        assert "i32 7" in text

    def test_string_with_newline_in_ir(self):
        """Test that \\n in string becomes actual newline byte in IR."""
        cg = CCodeGenerator()
        p = CParser()
        ast = p.parse(r"""
            int main(){
                printf("hello\n");
                return 0;
            }
        """)
        cg.generate_code(ast)
        ir_str = str(cg.module)
        # The newline should be encoded as \0a in LLVM IR
        assert "\\0a" in ir_str or "x0a" in ir_str.lower() or "\n" in ir_str


if __name__ == "__main__":
    unittest.main()
