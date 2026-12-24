"""Unicode normalization in pcc's owned unicodedata (Unicode Standard Annex #15).

The port is compared with CPython 3.15's unicodedata (Unicode 17.0.0), first
as Python on the host, then compiled by pcc into a native program.
"""
from __future__ import annotations

import os
import random
import subprocess
import sys
import unicodedata as host
from pathlib import Path

import pytest

import pcc.stdlib._unicodedata_properties as _properties

# The port imports it by the name that only programs compiled by pcc know.
sys.modules.setdefault("_unicodedata_properties", _properties)

from pcc.stdlib import unicodedata as port  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FORMS = ("NFC", "NFD", "NFKC", "NFKD")

# Starters that compose, non-starters of several classes, compatibility
# characters, Hangul jamo and syllables, characters that never recompose, and
# the Unicode 16 composites whose decomposition starts with a code point that
# itself combines with what precedes it.
_POOL = (
    "AaEeOoUuSsLlZz\u00c5\u00e9\u212b\u1e0a\u1e0c\u1e9b\u0130"
    "\u0300\u0301\u0302\u0307\u0308\u0323\u0327\u0328\u0331\u0345\u0344\u0340"
    "\u05b0\u05b4\u0591\u05c1\u0f71\u0f72\u0f73\u0f75\u0f81\u302a\u3099\u309a"
    "\u304b\u306f\u30cf\u0915\u093c\u0958\u09c7\u09be\u09d7\u0b47\u0b3e"
    "\ufb01\u00bd\u2460\uff21\u00a0\u2126\u1f71\u1fbe\u0385\u03d3"
    "\u1100\u1112\u1161\u1175\u11a7\u11a8\u11c2\u11c3\uac00\uac01\ud7a3"
    "\U000113c2\U0001138b\U000113c5\U000113c9\U000113b8\U0001611e\U00016121"
    "\U00016129\U0001611f\U00016d67\U00016d68\U000105d2\U000105c9\U0001d15e"
    "\U0001d165\U0001d16e\U0002f800"
)


def test_generated_normalization_tables_are_current():
    completed = subprocess.run(
        [sys.executable, "scripts/generate_unicode_normalization_data.py", "--check"],
        cwd=ROOT, text=True, capture_output=True, timeout=300,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_combining_and_decomposition_match_cpython_for_all_code_points():
    for codepoint in range(0x110000):
        character = chr(codepoint)
        assert port.combining(character) == host.combining(character), hex(codepoint)
        assert port.decomposition(character) == host.decomposition(character), hex(codepoint)


@pytest.mark.parametrize("form", FORMS)
def test_each_code_point_normalizes_as_cpython(form):
    for codepoint in range(0x110000):
        # A fresh object, so that returning the input is visible.
        character = "".join((chr(codepoint), ""))
        expected = host.normalize(form, character)
        actual = port.normalize(form, character)
        assert actual == expected, hex(codepoint)
        assert (actual is character) == (expected is character), hex(codepoint)
        assert port.is_normalized(form, character) == host.is_normalized(form, character)


@pytest.mark.parametrize("form", FORMS)
def test_sequences_normalize_as_cpython(form):
    generator = random.Random(15)
    for _ in range(20000):
        text = "".join(generator.choice(_POOL) for _ in range(generator.randint(1, 8)))
        assert port.normalize(form, text) == host.normalize(form, text), ascii(text)
        assert port.is_normalized(form, text) == host.is_normalized(form, text), ascii(text)


def _outcome(function, *args):
    try:
        result = function(*args)
    except (TypeError, ValueError) as error:
        return type(error).__name__, str(error)
    return type(result).__name__, result


@pytest.mark.parametrize(
    "name,args",
    [
        ("normalize", (1, "x")),
        ("normalize", ("NFC", b"x")),
        ("normalize", ("bogus", "x")),
        ("normalize", ("bogus", "")),
        ("is_normalized", (1, "x")),
        ("is_normalized", ("NFC", None)),
        ("is_normalized", ("bogus", "x")),
        ("is_normalized", ("bogus", "")),
        ("combining", ("ab",)),
        ("combining", ("",)),
        ("combining", (65,)),
        ("combining", (None,)),
        ("decomposition", ("ab",)),
        ("decomposition", (b"A",)),
        ("decomposition", ("\uac01",)),
        ("decomposition", ("\ufb01",)),
    ],
)
def test_arguments_are_checked_as_cpython(name, args):
    assert _outcome(getattr(port, name), *args) == _outcome(getattr(host, name), *args)


def test_keyword_arguments_are_rejected():
    for module in (host, port):
        with pytest.raises(TypeError):
            module.normalize(form="NFC", unistr="x")
        with pytest.raises(TypeError):
            module.combining(chr="x")


def test_unchanged_text_is_returned_and_a_subclass_becomes_str():
    class Text(str):
        def __len__(self):
            return 99

        def __eq__(self, other):
            return True

        __hash__ = str.__hash__

    exact = "plain caf\u00e9"
    for module in (host, port):
        assert module.normalize("NFC", exact) is exact
        assert module.normalize("NFD", exact) is not exact
        for value in (Text(""), Text("abc"), Text("e\u0301")):
            result = module.normalize("NFC", value)
            assert type(result) is str
            assert result is not value
        # The form is compared as the underlying string.
        with pytest.raises(ValueError, match="invalid normalization form"):
            module.normalize(Text("zz"), "x")
        assert module.combining(Text("\u0301")) == 230


_PROGRAM = r'''
import unicodedata

class Text(str):
    def __len__(self):
        return 99

samples = ["", "plain", "caf\u00e9", "cafe\u0301", "\u1e9b\u0323", "\ufb01\u00bd\u2460",
           "\u1100\u1161\u11a8", "\uac01", "a\u0328\u0301\u0302", "\u0f73\u0f75",
           "\U0001138b\U000113c2\U000113c2", "\U0001611e\U0001611e\U0001611f"]
for form in ("NFC", "NFD", "NFKC", "NFKD"):
    for text in samples:
        result = unicodedata.normalize(form, text)
        print(form, ascii(text), ascii(result), result is text,
              unicodedata.is_normalized(form, text))
value = Text("e\u0301")
print(type(unicodedata.normalize("NFC", value)).__name__,
      ascii(unicodedata.normalize("NFC", value)))
print([unicodedata.combining(c) for c in "a\u0301\u0323\u05b0\u3099"])
print([unicodedata.decomposition(c) for c in "a\u00c0\ufb01\uac01\u2460"])
for call in (lambda: unicodedata.normalize("bogus", "x"),
             lambda: unicodedata.normalize("NFC", b"x"),
             lambda: unicodedata.normalize(1, "x"),
             lambda: unicodedata.combining("ab"),
             lambda: unicodedata.decomposition(7)):
    try:
        call()
    except (TypeError, ValueError) as error:
        print(type(error).__name__, error)
print(unicodedata.normalize("bogus", ""), unicodedata.is_normalized("bogus", ""))
'''


@pytest.mark.integration
def test_native_normalization_matches_cpython(tmp_path):
    source = tmp_path / "normalization_probe.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    executable = tmp_path / "normalization_probe"
    env = os.environ.copy()
    env.pop("PCC_RUNTIME_CC", None)
    build = subprocess.run(
        ["uv", "run", "pcc", "--backend", "self", str(source), "-o", str(executable)],
        cwd=ROOT, text=True, capture_output=True, timeout=900, env=env,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    no_host_env = env.copy()
    no_host_env["PCC_HOST_PYTHON"] = "/usr/bin/false"
    no_host_env["PATH"] = str(tmp_path / "no-host-python")
    actual = subprocess.run(
        [str(executable)], text=True, capture_output=True, timeout=120, env=no_host_env,
    )
    expected = subprocess.run(
        [sys.executable, str(source)], text=True, capture_output=True, timeout=120, env=env,
    )
    assert expected.returncode == 0, expected.stderr
    assert actual.returncode == 0, actual.stdout + actual.stderr
    assert actual.stdout == expected.stdout
