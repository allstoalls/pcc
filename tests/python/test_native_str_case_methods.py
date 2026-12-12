"""Native str.upper() and ASCII str.title()/swapcase()/casefold().

Python Library Reference, str.upper: Unicode default case conversion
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


def test_frozen_uppercase_ranges_match_cpython():
    # Independently expand the runtime table. The project's CPython 3.15
    # uses UCD 17. Check gaps as well as matches: compressing alternating
    # pairs must not map an unchanged character between two lowercase ones.
    port = Path(__file__).resolve().parents[2] / 'pcc/runtime/py/py_str_accessors.py'
    tree = ast.parse(port.read_text(encoding='utf-8'))
    count = next(node.value.value for node in tree.body if isinstance(node, ast.Assign)
                 and getattr(node.targets[0], 'id', '') == '_UPPER_RANGE_COUNT')
    table = next(node.value for node in tree.body if isinstance(node, ast.Expr)
                 and isinstance(node.value, ast.Call)
                 and getattr(node.value.func, 'id', '') == 'define_global_i64_array'
                 and node.value.args[0].value == 'pcc_str_upper_ranges')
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
    assert expanded == {cp: chr(cp).upper() for cp in range(128, 0x110000)
                        if chr(cp).upper() != chr(cp)}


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
