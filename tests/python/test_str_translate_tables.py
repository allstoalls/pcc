"""str.translate looks every character up in any table; str.maketrans builds one.

Library Reference, "Text Sequence Type -- str": ``str.translate(table)``
looks each character up with ``table[ord(ch)]`` (``__getitem__``). A
LookupError leaves the character unchanged, None deletes it, and a str or an
int (a code point) replaces it; any other result is a TypeError and an int
outside range(0x110000) a ValueError. ``str.maketrans`` takes a dict, two
strings of equal length, or those two and a third string of characters to
delete.

The native translate read the table only as a dict, one UTF-8 byte at a
time, and raised NotImplementedError for any other table; maketrans had only
its two-argument form and compared byte lengths. The program below runs each
table kind on a statically typed and an untyped receiver and must print
what CPython prints.
"""
from __future__ import annotations

import pytest

from tests.python.test_text_type_members import _run_cpython, _run_pcc


PROGRAM = '''\
class T:
    def __getitem__(self, k):
        if k == ord('a'):
            return 'AA'
        if k == ord('b'):
            return None
        if k == ord('c'):
            raise IndexError(k)
        if k == ord('d'):
            return 0x263A
        if k == ord('e'):
            return 3.5
        if k == ord('f'):
            return 0x110000
        if k == ord('g'):
            raise ValueError('boom')
        if k == 0xE9:
            return 'é!'
        raise KeyError(k)


class Missing(dict):
    def __missing__(self, k):
        return 'M'


def run(label, fn):
    try:
        print(label, repr(fn()))
    except Exception as exc:
        print(label, type(exc).__name__, exc)


def cases(s, empty):
    run("int", lambda: s.translate(5))
    run("empty int", lambda: empty.translate(5))
    run("none", lambda: s.translate(None))
    run("list", lambda: s.translate(['x'] * 98 + [None, 'Y']))
    run("list short", lambda: (s + 'z').translate(['x'] * 98))
    run("str table", lambda: s.translate('xyz' * 40))
    run("T", lambda: 'abcd xé'.translate(T()))
    run("T dyn", lambda: (s + 'd xé').translate(T()))
    run("T float", lambda: 'e'.translate(T()))
    run("T range", lambda: 'f'.translate(T()))
    run("T raise", lambda: 'g'.translate(T()))
    run("maketrans", lambda: 'héllo'.translate(str.maketrans('hé', 'HE', 'l')))
    run("neg", lambda: s.translate({97: -1}))
    run("huge", lambda: s.translate({97: 10 ** 30}))
    run("bool", lambda: s.translate({97: True}))
    run("bytes val", lambda: s.translate({97: b'x'}))
    run("dict nonascii", lambda: 'aé€'.translate({0xE9: 0x20AC, 0x20AC: 'e'}))
    run("dict wide", lambda: s.translate({97: 0x1F600, 98: 'ü'}))
    run("dict missing", lambda: s.translate(Missing({97: 'z'})))
    run("grow", lambda: s.translate({97: 'x' * 50, 99: 'y' * 70}))
    run("mk2", lambda: str.maketrans('hé', 'HE'))
    run("mk3", lambda: str.maketrans('hé', 'HE', 'l'))
    run("mk1", lambda: str.maketrans({'a': 'b', 98: None, 'c': 5}))
    run("mk1 bad key", lambda: str.maketrans({'ab': 1}))
    run("mk1 bad key2", lambda: str.maketrans({1.5: 1}))
    run("mk1 nondict", lambda: str.maketrans(s))
    run("mk2 len", lambda: str.maketrans(s, 'c'))
    run("mk2 type", lambda: str.maketrans(s, 5))
    run("mk2 type1", lambda: str.maketrans(5, s))
    run("mk3 type", lambda: str.maketrans('a', 'b', 5))
    run("mk2 dict", lambda: str.maketrans({}, 'a'))
    run("mk use", lambda: s.translate(str.maketrans({'a': 'Z', 'c': None})))


def static(s: str, empty: str):
    cases(s, empty)


static('abc', '')
cases(['abc', 0][0], ['', 0][0])
'''


def _write(tmp_path):
    source = tmp_path / "str_translate_tables.py"
    source.write_text(PROGRAM, encoding="utf-8")
    return source


def test_translate_tables_cpython_reference(tmp_path):
    output = _run_cpython(_write(tmp_path))
    assert "int TypeError 'int' object is not subscriptable" in output
    assert "T 'AAc\u263a x\xe9!'" in output
    assert "mk3 {104: 72, 233: 69, 108: None}" in output


@pytest.mark.pcc_gate(probe="self_backend")
def test_translate_tables_match_cpython(tmp_path):
    source = _write(tmp_path)
    assert _run_pcc(source, tmp_path) == _run_cpython(source)
