"""str.encode and bytes.decode under CPython's names of the codecs pcc has.

``UTF8``, ``utf_8``, ``U8``, ``iso-8859-1``, ``l1``, ``us-ascii`` and the
other aliases name the same codec as in CPython; ``utf-8-sig`` writes and
skips the signature; an unknown name raises LookupError. The program prints
the same in CPython and compiled with pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys

_CODECS = r'''
def t(f):
    try: print(repr(f()))
    except Exception as e: print(type(e).__name__, e)
for enc in ("utf-8", "UTF8", "utf_8", "latin-1", "iso-8859-1", "ascii", "us-ascii", "utf-8-sig", "utf-16-le", "nope", "U8", "l1", "latin1"):
    t(lambda: ("﻿aé" if enc.startswith("utf-8-") else "ae").encode(enc))
    t(lambda: b"\xef\xbb\xbfab".decode(enc))
t(lambda: b"a\xff".decode("utf-8", "replace")); t(lambda: b"a\xff".decode("ascii", "replace")); t(lambda: b"a\xff".decode("latin-1", "replace"))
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


def test_codec_names_match_cpython(tmp_path):
    expected, native = _outputs(tmp_path, "codecs", _CODECS)
    assert native == expected


_REGISTRY = r'''
import codecs

for name, alias in (
    ("UTF8", "utf-8"), ("UTF16", "utf-16"), ("UTF-16LE", "utf_16_le"),
    ("UTF-16BE", "utf_16_be"), ("Latin1", "iso-8859-1"), ("ASCII", "us-ascii"),
    ("unicode_escape", "unicode-escape"), ("raw_unicode_escape", "raw-unicode-escape"),
):
    enc = codecs.getencoder(name)
    dec = codecs.getdecoder(alias)
    info = codecs.lookup(alias)
    print(info.name, enc is info.encode, dec is codecs.lookup(name).decode)
    text = "A" if name == "ASCII" else "Aé"
    payload, consumed = enc(text)
    print(payload, consumed, dec(payload))

print(codecs.getencoder("ascii")("aé", "replace"))
print(codecs.getdecoder("UTF16")(b"\xfe\xff\x00A"))
print(codecs.getdecoder("UTF16")(b"A\x00"))
print(codecs.getencoder("utf_16")("\U0001f30d"))
print(codecs.getdecoder("UTF 16LE")(bytearray(b"A\x00")))
print(codecs.getencoder("utf----16") is codecs.getencoder("utf16"))
for dotted, standard in (("utf.16le", "utf-16-le"), ("iso.8859.1", "latin1"),
                         ("us.ascii", "ascii"), ("utf8.ucs2", "utf-8")):
    print(codecs.getencoder(dotted) is codecs.lookup(standard).encode)
    print("A".encode(dotted), "A".encode(dotted).decode(dotted))
for lookup in (codecs.getencoder, codecs.getdecoder):
    for name in ("missing-codec", "ut f8", "utf.16", "utf.8", "latin.1", "utf.16.le"):
        try:
            lookup(name)
        except LookupError:
            print("unknown", name)
    try:
        lookup(None)
    except TypeError:
        print("invalid encoding name")
for invalid in (42, "text", [65]):
    try:
        codecs.getdecoder("utf-8")(invalid)
    except TypeError:
        print("invalid buffer")
try:
    codecs.getencoder("utf-8")(b"text")
except TypeError:
    print("invalid text")
'''


def test_codec_functions_preserve_identity_and_consumed_counts(tmp_path):
    expected, native = _outputs(tmp_path, "codec_registry", _REGISTRY)
    assert native == expected
