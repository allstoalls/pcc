"""Native str.upper(), lower(), title(), capitalize(), swapcase() and casefold().

Python Library Reference, String Methods: Unicode default case conversion
(Unicode 17, section 3.13), not locale-dependent casing or uppercasing
individual bytes. Test the actual owned runtime without libpython.
"""
from __future__ import annotations

import ast
import os
import subprocess
import sys
from pathlib import Path

import pytest


def _run_pcc_program(tmp_path: Path, source: str) -> str:
    src = tmp_path / "prog.py"
    src.write_text(source, encoding="utf-8")
    exe = tmp_path / "prog_bin"
    build = subprocess.run(
        [
            "uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on", str(src), "-o", str(exe),
        ],
        text=True, capture_output=True, timeout=300,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=dict(os.environ, PATH="")
    )
    assert run.returncode == 0, run.stderr
    return run.stdout


def _expanded_table(name: str) -> dict[int, str]:
    port = Path(__file__).resolve().parents[2] / 'pcc/runtime/py/py_str_accessors.py'
    tree = ast.parse(port.read_text(encoding='utf-8'))
    count = next(node.value.value for node in tree.body if isinstance(node, ast.Assign)
                 and getattr(node.targets[0], 'id', '') == f'_{name.upper()}_RANGE_COUNT')
    table = next(node.value for node in tree.body if isinstance(node, ast.Expr)
                 and isinstance(node.value, ast.Call)
                 and getattr(node.value.func, 'id', '') == 'define_global_i64_array'
                 and node.value.args[0].value == f'pcc_str_{name}_ranges')
    words = [ast.literal_eval(word) for word in table.args[1:]]
    assert len(words) == 2 * count
    expanded = {}
    last = 127
    for key, output in zip(words[::2], words[1::2]):
        start = key >> 16
        assert start > last
        last = start + ((key >> 1) & 32767)
        for cp in range(start, last + 1, 1 + (key & 1)):
            packed = output + cp - start
            expanded[cp] = ''.join(chr((packed >> shift) & 0x1fffff)
                                   for shift in (0, 21, 42) if packed >> shift)
    return expanded


@pytest.mark.parametrize('name, convert, base', [
    ('upper', str.upper, str), ('title', str.title, str.upper), ('fold', str.casefold, str.lower)])
def test_frozen_case_ranges_match_cpython(name, convert, base):
    # Independently expand the runtime tables. The project's CPython 3.15
    # uses UCD 17. Check gaps as well as matches: compressing alternating
    # pairs must not map an unchanged character between two lowercase ones.
    assert _expanded_table(name) == {cp: convert(chr(cp)) for cp in range(128, 0x110000)
                                     if convert(chr(cp)) != base(chr(cp))}


@pytest.mark.integration
def test_unicode_upper_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    # Exercise every nonidentity mapping, gaps between ranges, changes of
    # UTF-8 width, expansions, embedded NULs and a lone surrogate.
    changed = ''.join(chr(cp) for cp in range(0x110000) if chr(cp).upper() != chr(cp))
    source = tmp_path / 'upper_probe.py'
    binary = source.with_suffix('')
    source.write_text('''def show(text):
    converted = text.upper()
    print(len(converted), len(converted.encode()), converted)

show('café Straße ı ﬃ ΐ ȿ 𐐨 中文 🐍')
show('a\\x00ſß\\x00z')
show(''.join(chr(i) for i in range(192, 400)))
print(ord(chr(0xd800).upper()))
''' + 'show(' + repr(changed) + ')\n', encoding='utf-8')
    expected = subprocess.run([sys.executable, source], capture_output=True, check=True, timeout=15)
    python_program_compiler(str(source), str(binary), backend='self', ir_scaffold_mode='on',
                            runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([binary], capture_output=True, env=dict(os.environ, PATH=''), timeout=15)
    assert (run.returncode, run.stderr) == (0, b''), run.stderr
    assert run.stdout == expected.stdout


CASE_PROGRAM = r'''
import sys

def show(text):
    print(ascii(text))
    for converted in (text.lower(), text.casefold(), text.title(), text.capitalize(), text.swapcase()):
        print("  ", len(converted), ascii(converted))

for text in (
    "", "ASCII only", "\u00c9COLE \u00e9cole", "stra\u00dfe \u1e9e", "\u0149x \ufb01n \ufb03", "\u0130I\u0131i",
    "\u01c4\u01c5\u01c6 \u01c6ungla", "\u1f80\u1f88 \u1ff3\u1ffc", "\u10d0\u10d1 \u1c90\u1c91",
    "\u13a0\uab70 \u13f8", "\U00010400\U00010428", "\u4e2d\u6587a\U0001f600b", "\u00e9a\x00\u00c9A",
    "\ud800\u00c9", "they\u2019re caf\u00e9s",
    # Capital sigma is final after a cased letter and before none. Marks and
    # apostrophes are looked past on both sides.
    "\u03a3", "\u039f\u0394\u039f\u03a3", "\u039f\u03a3 \u03a3\u039f \u03a3", "\u0391\u03a3\u0391",
    "\u0391\u0301\u03a3\u0301", "\u0391\u03a3\u0301\u0391", "\u0391'\u03a3'", "'\u03a3", "1\u03a3",
    "\u0391\u03a3\u03a3", "\u0391\u03a3.\u0391", "\u0391\u03a3-\u0391", "\U00010400\u03a3\U0001f3fb",
    "\u0345\u03a3", "a\u0345\u03a3\u0345", "\u03c2\u03c3\u03a3",
):
    show(text)
for text, size in (("\u00e9\tx", 4), ("\u4e2d\u6587\tx\U0001f600\ty", 4), ("\u00e9\n\u00e9\u00e9\tz\r\u00e9\t.", 8),
                   ("\u00e9\tx", 0), ("\u00e9\u00e9\u00e9\u00e9\tx", 4)):
    print(ascii(text.expandtabs(size)))

# Every code point alone, and beside a capital sigma that it may keep from being final.
sigma = bytearray(0x110000)
with open(sys.argv[1], "w", encoding="utf-8", errors="surrogatepass") as out:
    for cp in range(0x110000):
        ch = chr(cp)
        for index, converted in enumerate((ch.lower(), ch.casefold(), ch.title(), ch.capitalize(), ch.swapcase())):
            if converted != ch:
                out.write(str(cp) + " " + str(index) + " " + converted + "\n")
        final = 0
        if ("A" + ch + "\u03a3").lower().endswith("\u03c2"):
            final = 1
        if (ch + "\u03a3").lower().endswith("\u03c2"):
            final = final | 2
        if ("A\u03a3" + ch + "A").lower()[1] == "\u03c2":
            final = final | 4
        if ("a" + ch + "a").title().endswith("A"):
            final = final | 8
        sigma[cp] = final
with open(sys.argv[2], "wb") as out:
    out.write(sigma)
'''


@pytest.mark.integration
def test_unicode_case_methods_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / 'case_probe.py'
    binary = source.with_suffix('')
    source.write_text(CASE_PROGRAM, encoding='utf-8')
    python_program_compiler(str(source), str(binary), backend='self', ir_scaffold_mode='on',
                            runtime_archive=str(pcc_runtime_archive))
    results = []
    for name, command in (('cpython', [sys.executable, str(source)]), ('native', [str(binary)])):
        mappings, contexts = tmp_path / (name + '.txt'), tmp_path / (name + '.bin')
        run = subprocess.run([*command, str(mappings), str(contexts)], capture_output=True, text=True, timeout=60)
        assert run.returncode == 0, run.stderr
        results.append((run.stdout.splitlines(), mappings.read_bytes().split(b'\n'), contexts.read_bytes()))
    expected, actual = results
    assert actual[0] == expected[0]
    assert len(expected[1]) > 7000
    assert [row for row in zip(actual[1], expected[1]) if row[0] != row[1]][:10] == []
    assert len(actual[1]) == len(expected[1])
    assert [hex(cp) for cp in range(0x110000) if actual[2][cp] != expected[2][cp]][:10] == []


def test_str_case_methods_native_no_libpython(tmp_path):
    out = _run_pcc_program(
        tmp_path,
        "print('hello world'.title())\n"
        "print('a=b c'.title())\n"
        "print(\"they're here\".title())\n"
        "print('abc123def'.title())\n"
        "print('Hello World'.swapcase())\n"
        "print('MixedCase'.swapcase())\n"
        "print('HELLO'.casefold())\n"
        "print('hello'.casefold())\n",
    )
    assert out.split("\n")[:8] == [
        "Hello World",
        "A=B C",
        "They'Re Here",
        "Abc123Def",
        "hELLO wORLD",
        "mIXEDcASE",
        "hello",
        "hello",
    ], out
