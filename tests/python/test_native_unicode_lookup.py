"""Name lookup for the Python parser and Cython's Unicode escapes.

https://docs.python.org/3.15/library/unicodedata.html#unicodedata.lookup
"""
import os
import subprocess
import sys
import unicodedata

import pytest

import pcc.stdlib._unicodedata_properties as _properties

# pcc's own library modules import one another by their plain names.
sys.modules.setdefault("_unicodedata_properties", _properties)
from pcc.stdlib import unicodedata as port


def test_character_names_and_case():
    assert unicodedata.unidata_version == port.unidata_version == "17.0.0"
    for point in range(0x110000):
        char = chr(point)
        name = unicodedata.name(char, "")
        if name:
            assert port.lookup(name) == char
            assert port.lookup(name.lower()) == char


def test_aliases_sequences_and_errors():
    for name in ("LINE FEED", "BOM", "KEYCAP DIGIT ONE", "LATIN CAPITAL LETTER A WITH MACRON AND GRAVE"):
        for key in (name, name.lower(), name.encode()):
            assert port.lookup(key) == unicodedata.lookup(key)
    for key in ("", b"\xff", "a\0b", "CJK UNIFIED IDEOGRAPH-04E00", "CJK UNIFIED IDEOGRAPH-2A6E0",
                "CJK UNIFIED IDEOGRAPH-4E0Z", "HANGUL SYLLABLE ", "KELVIN SIGN", "A" * 257,
                42, None, bytearray(b"BOM"), memoryview(b"BOM")):
        with pytest.raises((TypeError, KeyError)) as reference:
            unicodedata.lookup(key)
        with pytest.raises(type(reference.value)) as actual:
            port.lookup(key)
        assert actual.value.args == reference.value.args


def test_bounded_lookup_preserves_sequences_errors_and_database_filters():
    port._name_cache.clear()
    keys = ("EURO SIGN", "KEYCAP DIGIT ONE", "CJK UNIFIED IDEOGRAPH-33479", "HANGUL SYLLABLE GGA")
    for key in keys:
        a, b = port.lookup(key), port.lookup(key.lower().encode())
        assert a == b == unicodedata.lookup(key)
        assert a is not b
    assert set(port._name_cache) == {key.encode() for key in keys}
    assert port.lookup("BOM") == unicodedata.lookup("BOM")
    with pytest.raises(KeyError):
        port.ucd_3_2_0.lookup("BOM")
    for key in ("not a name", b"NOT A NAME", "Not a Name", "CJK UNIFIED IDEOGRAPH-0FFF",
                "CJK UNIFIED IDEOGRAPH-+4E00", "CJK UNIFIED IDEOGRAPH-4E_00"):
        with pytest.raises(KeyError) as ref:
            unicodedata.lookup(key)
        with pytest.raises(KeyError) as got:
            port.lookup(key)
        assert got.value.args == ref.value.args
    for code in range(0x4E00, 0x4E00 + 2 * port._NAME_CACHE_LIMIT + 1):
        key = unicodedata.name(chr(code))
        assert port.lookup(key) == chr(code)
        assert len(port._name_cache) <= port._NAME_CACHE_LIMIT
    assert port.lookup("EURO SIGN") == "€"


PROGRAM = r"""
from unicodedata import lookup as lookup_unicodechar
def repeated_lookup():
    for key in ("EURO SIGN", "KEYCAP DIGIT ONE", "CJK UNIFIED IDEOGRAPH-33479", "HANGUL SYLLABLE GGA"):
        first = lookup_unicodechar(key)
        second = lookup_unicodechar(key.lower().encode())
        print(first == second, first is second)
    for key in ("not a name", b"NOT A NAME"):
        try:
            lookup_unicodechar(key)
        except KeyError as error:
            print(error.args)
    print(sum(ord(lookup_unicodechar("CJK UNIFIED IDEOGRAPH-" + hex(i)[2:]))
              for i in range(0x4E00, 0x5001)))

repeated_lookup()
for key in ("LATIN SMALL LETTER A", "hangul syllable ga", "CJK UNIFIED IDEOGRAPH-4e00",
            "HANGUL SYLLABLE A", b"hangul syllable hih", "HaNgUl SyLlAbLe GGWAEBS",
            "HANGUL SYLLABLE G-A", "HANGUL SYLLABLE GA ", b"hangul syllable ga\x00",
            "CJK UNIFIED IDEOGRAPH-33479", b"EURO SIGN", "SHAKING FACE",
            b"cjk compatibility ideograph-fa70", "CJK COMPATIBILITY IDEOGRAPH-FA6E",
            "CJK UNIFIED IDEOGRAPH-04e00", "CJK UNIFIED IDEOGRAPH-4e_00",
            "tangut ideograph-17000", "KHITAN SMALL SCRIPT CHARACTER-18CFF",
            "EGYPTIAN HIEROGLYPH-143FA", "NUSHU CHARACTER-1B2FB",
            "LINE FEED", "KEYCAP DIGIT ONE", "LATIN CAPITAL LETTER A WITH MACRON AND GRAVE",
            "CJK UNIFIED IDEOGRAPH-2A6E0", "not a name", "a" * 257, 1):
    try:
        text = lookup_unicodechar(key)
        print([ord(char) for char in text])
    except (KeyError, TypeError) as error:
        print(type(error).__name__, str(error))
"""


def test_native_name_lookup(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "names.py"
    program = tmp_path / "names"
    source.write_text(PROGRAM)
    reference = subprocess.run([sys.executable, "-I", str(source)], cwd=tmp_path,
                               capture_output=True, check=True, timeout=10)
    python_program_compiler(str(source), str(program), backend="self",
                            runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(program)], cwd=tmp_path, capture_output=True, timeout=15,
                            env={**os.environ, "PATH": "/nonexistent"})
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, reference.stderr)
