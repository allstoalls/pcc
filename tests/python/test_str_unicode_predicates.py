"""Unicode-aware str.isalpha and related predicates match CPython.

Covers ``isalpha``, ``isalnum``, ``isdecimal``, ``isdigit``, ``isnumeric``,
``isupper``, ``islower``, ``istitle`` and ``isprintable`` across every Unicode code point
(0..0x10FFFF, including surrogates) as well as multi-character strings,
empty strings, mixed cased/uncased edge cases, and ``bytes``/``bytearray``
ASCII preservation.
"""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys
import unicodedata

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import gen_unicode_ctype as generator  # noqa: E402

RUNTIME = ROOT / "pcc/runtime/py/py_capi_unicode_ctype_runtime.py"

FULL_RANGE_PROGRAM = r'''
import sys

out_path = sys.argv[1]
buf = bytearray(0x110000)
for cp in range(0x110000):
    ch = chr(cp)
    mask = 0
    if ch.isalpha():
        mask = mask | 1
    if ch.isalnum():
        mask = mask | 2
    if ch.isdecimal():
        mask = mask | 4
    if ch.isdigit():
        mask = mask | 8
    if ch.isnumeric():
        mask = mask | 16
    if ch.isupper():
        mask = mask | 32
    if ch.islower():
        mask = mask | 64
    if ch.istitle():
        mask = mask | 128
    buf[cp] = mask
with open(out_path, "wb") as f:
    f.write(buf)
'''

MULTICHAR_PROGRAM = r'''
cases = [
    "",
    "a",
    "A",
    "0",
    " ",
    "abc",
    "ABC",
    "Abc",
    "abc123",
    "ABC123",
    "123",
    "123A",
    "123a",
    "A123b",
    "a123B",
    "Hello World",
    "Hello, World!",
    "A-B-C",
    "a-b-c",
    "A-b-C",
    "---",
    "   A   ",
    "   a   ",
    # Non-ASCII Latin, Greek, Cyrillic
    "\u00e9",
    "\u00c9",
    "caf\u00e9",
    "CAF\u00c9",
    "Caf\u00e9",
    "\u00df",
    "\u00dcBER",
    "\u03b1\u03b2\u03b3",
    "\u0391\u0392\u0393",
    "\u0391\u03b2\u03b3",
    "\u03a3123",
    "\u03c3123",
    "\u043f\u0440\u0438\u0432\u0435\u0442",
    "\u041f\u0420\u0418\u0412\u0415\u0422",
    "\u041f\u0440\u0438\u0432\u0435\u0442 \u041c\u0438\u0440",
    # CJK & uncased letters mixed with cased letters
    "\u4e2d\u6587",
    "\u4e2d\u6587A",
    "\u4e2d\u6587a",
    "A\u4e2d\u6587B",
    "A\u4e2d\u6587b",
    "a\u4e2d\u6587b",
    "\u4e2d\u6587123",
    "\u4e00\u4e8c\u4e09",
    # Decimal / digit / numeric distinctions
    "\u0660\u0661\u0662\u0663",
    "\u00b2\u00b3",
    "\u00bd\u00be\u2153",
    "\u2163\u2167",
    "\u2460\u2461",
    "123\u00b2",
    "123\u00bd",
    "a\u00b2",
    "a\u00bd",
    "a\u0660",
    # Titlecase digraphs (Lt) and mixed cased/uncased transitions
    "\u01c5",
    "\u01c5a",
    "\u01c5A",
    "A\u01c5",
    "a\u01c5",
    "\u01c5\u01c5",
    "\u01c5 \u01c5",
    "\u01c5\u4e2d\u01c5",
    "\u01c5\u4e2da",
    "\u01c5123",
    "A\u01c5a",
    "\u01c4",
    "\u01c6",
    "\u1f88",
    "\u1f88\u03b1",
    "\u1f88\u0391",
    # Supplementary plane (4-byte UTF-8)
    "\U0001d400\U0001d401\U0001d402",
    "\U0001d41a\U0001d41b\U0001d41c",
    "\U0001d400\U0001d41b\U0001d41c",
    "\U0001d400123",
    "\U0001d41a123",
    "\U0001d7ce\U0001d7cf\U0001d7d0",
    "\U00010400\U00010428",
    "\U00010428\U00010400",
    "\U0001f600",
    "A\U0001f600B",
    "a\U0001f600b",
    "A\U0001f600b",
]

for idx in range(len(cases)):
    s = cases[idx]
    print(
        idx,
        s.isalpha(),
        s.isalnum(),
        s.isdecimal(),
        s.isdigit(),
        s.isnumeric(),
        s.isupper(),
        s.islower(),
        s.istitle(),
        s.isprintable(),
    )

for text in ("\x7f", "a\x7f", "\u00a0", "\u00ad", "\u0378", "\u200b", "\u2028", "\u3000", "\ue000", "\U0001f600", "\U000e0100", "\ud800", "a\n"):
    print(ascii(text), text.isprintable(), repr(text) == "'" + text + "'")
printable = [cp for cp in range(0x110000) if chr(cp).isprintable()]
print(len(printable), sum([cp * (i % 7 + 1) for i, cp in enumerate(printable)]))

# bytes and bytearray must remain ASCII-only.
byte_cases = [
    b"",
    b"abc",
    b"ABC",
    b"Abc",
    b"123",
    b"abc123",
    b"Hello World",
    b"\xc3\xa9",
    b"\xc3\x89",
    b"A\xc3\xa9",
    b"a\xc3\x89",
    b"\xc2\xb2",
]
for idx in range(len(byte_cases)):
    b = byte_cases[idx]
    ba = bytearray(b)
    print(
        "b",
        idx,
        b.isalpha(),
        b.isalnum(),
        b.isdigit(),
        b.isupper(),
        b.islower(),
        b.istitle(),
        ba.isalpha(),
        ba.isalnum(),
        ba.isdigit(),
        ba.isupper(),
        ba.islower(),
        ba.istitle(),
    )
'''


def _expected_from_cpython() -> bytes:
    expected = bytearray(0x110000)
    for cp in range(0x110000):
        ch = chr(cp)
        expected[cp] = (
            (1 if ch.isalpha() else 0)
            | (2 if ch.isalnum() else 0)
            | (4 if ch.isdecimal() else 0)
            | (8 if ch.isdigit() else 0)
            | (16 if ch.isnumeric() else 0)
            | (32 if ch.isupper() else 0)
            | (64 if ch.islower() else 0)
            | (128 if ch.istitle() else 0)
        )
    return bytes(expected)


def _expected_from_runtime_tables() -> bytes:
    """Reference bitmasks from the runtime's Unicode 17.0.0 range tables."""
    tables: dict[str, list[int]] = {}
    for node in ast.parse(RUNTIME.read_text(encoding="utf-8")).body:
        call = getattr(node, "value", None)
        if isinstance(call, ast.Call) and getattr(call.func, "id", "") == "define_global_i32_array":
            name = call.args[0].value
            if name.endswith("_ranges"):
                tables[name] = [ast.literal_eval(arg) for arg in call.args[1:]]

    def mark(name: str, bit: int, out: bytearray) -> None:
        vals = tables[f"pcc_unicode_{name}_ranges"]
        for i in range(0, len(vals), 2):
            lo, hi = vals[i], vals[i + 1]
            for cp in range(lo, hi):
                out[cp] |= bit

    out = bytearray(0x110000)
    mark("alpha", 1 | 2, out)
    mark("decimal", 4 | 2, out)
    mark("digit", 8 | 2, out)
    mark("numeric", 16 | 2, out)
    mark("uppercase", 32 | 128, out)
    mark("lowercase", 64, out)
    mark("titlecase", 128, out)
    return bytes(out)


@pytest.mark.integration
def test_str_unicode_predicates_full_range(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "full_range.py"
    binary = tmp_path / "full_range_bin"
    output = tmp_path / "masks.bin"
    source.write_text(FULL_RANGE_PROGRAM, encoding="utf-8")

    compile_python(
        str(source),
        str(binary),
        backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    run = subprocess.run(
        [str(binary), str(output)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert run.returncode == 0, run.stderr
    actual = output.read_bytes()
    assert len(actual) == 0x110000

    if unicodedata.unidata_version == generator.UNIDATA_VERSION:
        expected = _expected_from_cpython()
    else:
        expected = _expected_from_runtime_tables()

    diffs = [
        (hex(cp), actual[cp], expected[cp])
        for cp in range(0x110000)
        if actual[cp] != expected[cp]
    ]
    assert diffs == [], f"{len(diffs)} mismatches, first 10: {diffs[:10]}"


@pytest.mark.integration
def test_str_unicode_predicates_multichar_and_bytes(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "multichar.py"
    binary = tmp_path / "multichar_bin"
    source.write_text(MULTICHAR_PROGRAM, encoding="utf-8")

    expected = subprocess.run(
        [sys.executable, "-I", str(source)],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    compile_python(
        str(source),
        str(binary),
        backend="self",
        runtime_archive=str(pcc_runtime_archive),
    )
    native = subprocess.run(
        [str(binary)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout


IDENTIFIER_PROGRAM = r'''
import sys

buf = bytearray(0x110000)
for cp in range(0x110000):
    ch = chr(cp)
    if ch.isidentifier():
        buf[cp] = 1
    if ("a" + ch).isidentifier():
        buf[cp] = buf[cp] | 2
with open(sys.argv[1], "wb") as f:
    f.write(buf)
for text in ("", "_", "\u53d8\u91cf", "\u53d8 \u91cf", "e\u0301", "\u0301e", "x\u0661", "\ufb01", "a-b"):
    print(ascii(text), text.isidentifier())
'''


@pytest.mark.integration
def test_str_isidentifier_full_range(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    assert unicodedata.unidata_version == generator.UNIDATA_VERSION
    source = tmp_path / "identifiers.py"
    binary = tmp_path / "identifiers"
    source.write_text(IDENTIFIER_PROGRAM, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    results = []
    for index, command in enumerate(([sys.executable, str(source)], [str(binary)])):
        output = tmp_path / f"identifiers{index}.bin"
        run = subprocess.run([*command, str(output)], capture_output=True, text=True, timeout=60)
        assert run.returncode == 0, run.stderr
        results.append((run.stdout, output.read_bytes()))
    assert results[0][0] == results[1][0]
    different = [hex(cp) for cp in range(0x110000) if results[0][1][cp] != results[1][1][cp]]
    assert different == []
