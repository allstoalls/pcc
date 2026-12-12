"""pcc-owned encodings.unicode_escape and encodings.raw_unicode_escape.

protobuf's text_format imports both modules (so a frozen build keeps the
codecs).  CPython's versions subclass codecs.Codec and build a CodecInfo,
which pcc's registry-free codecs port does not have, so the import stopped
compilation ("native class base is unavailable: codecs.Codec").  pcc/stdlib
now provides the package and both codec modules, and codecs gained
raw_unicode_escape.  Compared with CPython.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


PROGRAM = r'''
import codecs
import encodings.raw_unicode_escape
import encodings.unicode_escape

print(encodings.unicode_escape.Codec.encode("aé\n"))
print(encodings.unicode_escape.Codec.decode(b"a\\n\\x41"))
print(encodings.raw_unicode_escape.Codec.encode("aéĀ\U0001f600\\"))
print(encodings.raw_unicode_escape.Codec.decode(b"a\\u0041\\\\u0041\\\\\\u0042\xe9\\U0001F600\\x41"))
print(codecs.decode(b"\\u00e9", "raw_unicode_escape"), codecs.encode("€", "raw_unicode_escape"))
try:
    codecs.decode(b"x\\u12", "raw_unicode_escape")
except ValueError:
    print("truncated")
'''


def test_escape_codec_modules_match_cpython(tmp_path: Path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "escape_codecs.py"
    binary = tmp_path / "escape_codecs"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert ran.stdout == expected.stdout
