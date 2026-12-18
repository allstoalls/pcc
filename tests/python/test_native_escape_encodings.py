"""str.encode writes the unicode_escape and raw_unicode_escape codecs.

NumPy's generate_umath_doc.py writes its C strings with
``docstring.encode('unicode-escape')``. The bytes match CPython's for every
kind of code point, under any spelling of the codec name.
"""
from __future__ import annotations

import os
import subprocess
import sys

_ESCAPES = r'''
import codecs
s = 'a\\\'"\t\n\r\x07\x08\x0b\x0c\x00\x7f\x80\xff\u0100\uffff\U00010000\U0010ffff\ud800 \xe9'
print(s.encode('unicode_escape')); print(s.encode('raw_unicode_escape', 'strict'))
print(s.encode('unicode-escape', 'bogus'), s.encode('Unicode_Escape'))
print("".encode("unicode_escape"), "plain".encode("raw-unicode-escape"))
enc = "unicode_escape"
print(s.encode(enc) == codecs.encode(s, 'unicode_escape'), codecs.encode(s, 'raw_unicode_escape') == s.encode('raw_unicode_escape'))
doc = "Return x² ≤ y.\n\n    Parameters\n    ----------\n"
print(doc.encode('unicode-escape').decode('ascii'))
print(codecs.decode(b"a\\n\\x41", "unicode_escape"))
'''


def _outputs(tmp_path, name, program):
    """CPython's and the self-backend program's standard output."""
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(source)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


def test_escape_encodings_match_cpython(tmp_path):
    expected, native = _outputs(tmp_path, "escapes", _ESCAPES)
    assert native == expected
