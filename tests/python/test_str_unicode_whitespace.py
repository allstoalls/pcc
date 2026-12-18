"""str whitespace is Unicode whitespace, bytes whitespace is ASCII.

``str.strip()``, ``lstrip()``, ``rstrip()``, ``split()``, ``rsplit()`` and
``isspace()`` treat every code point whose bidirectional type is WS, B or S
or whose category is Zs as whitespace: 0x1C-0x1F, U+0085, U+00A0, U+1680,
U+2000-U+200A, U+2028, U+2029, U+202F, U+205F and U+3000 as well as the ASCII
six. pcc's runtime stripped and split on the ASCII six alone, so the import
scanner's ``raw_line.strip()`` kept a U+2028 line ending and missed an
``except AttributeError:`` handler. bytes keep the ASCII six.
"""

from __future__ import annotations

import subprocess
import sys

import pytest

PROGRAM = r'''spaces = [chr(c) for c in range(0x3001) if chr(c).isspace()]
print(len(spaces), [hex(ord(c)) for c in spaces])
others = ["\u200b", "\u180e", "\ufeff", "\xa1", "\u2030", "\u205e", "\u3001", "\x1b", "\x7f", "a", "\u00e9", "\U0001f600"]
print([c.isspace() for c in others])
for c in spaces:
    text = c + "a" + c + "\u00e9" + c + c + "\U0001f600" + c
    row = (text.strip(), text.lstrip(), text.rstrip(), text.split(), text.split(None, 1),
           text.rsplit(None, 1), text.rsplit(), c.isspace(), (c * 3).isspace(), (c + "x").isspace())
    print(hex(ord(c)), row)
for c in others:
    text = c + " x " + c
    print(hex(ord(c)), (text.strip(), text.split(), text.rsplit(None, 1)))
print(b"\x1c a \x1c".strip(), b"\x1c a \x1c".split(), b"\x1c".isspace(), b" \t\n\r\x0b\x0c".isspace())
print(bytearray(b" \x1c ").isspace(), "".isspace(), b"".isspace())
print("  ".join(["a", "b"]).split(" "), "a\u3000b".split("\u3000"))
'''


@pytest.mark.integration
def test_str_whitespace_matches_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "unicode_whitespace.py"
    binary = tmp_path / "unicode_whitespace.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60, check=True,
    )
    assert expected.stdout.startswith("29 ")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout
