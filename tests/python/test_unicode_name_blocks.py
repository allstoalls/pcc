"""Validate the runtime's packed-name search against Unicode 17 and the data format."""

from pathlib import Path
import unicodedata

import pytest

from tests.python.runtime_body_model import load_functions
from tests.python.test_native_unicode_lookup import port


@pytest.fixture(scope="module")
def search():
    def add(p, offset):
        assert 0 <= offset <= len(p)
        return p, offset

    def find(p, char, length):
        data, start = p
        assert 0 <= length <= len(data) - start
        index = data.find(bytes((char,)), start, start + length)
        return None if index < 0 else (data, index)

    def compare(p, key, length):
        data, start = p
        assert 0 <= length <= min(len(data) - start, len(key))
        left, right = data[start:start + length], key[:length]
        return (left > right) - (left < right)

    def byte(data, i):
        assert 0 <= i < len(data)
        return data[i]

    env = dict(_memchr=find, _memcmp=compare, load_i8=byte, ptr_add=add,
               ptr_to_int=lambda p: p[1] if isinstance(p, tuple) else 0,
               ptr_is_null=lambda p: p is None, _type_of=type, PY_TYPE_BYTES=bytes,
               _stringlike_data=lambda data: data, _stringlike_len=len)
    path = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_str_accessors.py"
    load_functions(path, {"_name_block_start", "_name_code", "_name_block_search",
                          "pcc_unicode_name_code"}, env, local_helpers=False)
    return env["pcc_unicode_name_code"]


def test_every_compressed_name_and_sequence(search):
    # A prefix byte can itself be ';'. Only split after reading the prefix.
    data = port._NAME_DATA
    pos = 0
    previous = b""
    records = sequences = 0
    while pos < len(data):
        length = data[pos] - 32
        colon = data.index(b":", pos + 1)
        key = previous[:length] + data[pos + 1:colon]
        expected = unicodedata.lookup(key)
        code = search(key, port._NAME_OFFSETS, data)
        if len(expected) == 1:
            assert code == ord(expected), key
        else:
            assert code == -2 and port.lookup(key) == expected
            sequences += 1
        previous = key
        pos = data.index(b";", colon) + 1
        records += 1
        if records % port._NAME_BLOCK == 0:
            assert search(key + b"\0", port._NAME_OFFSETS, data) == -1
    assert records > 30_000 and sequences > 100


def test_boundaries_prefixes_and_broken_records(search):
    data = b" A:0;!B:1;\"C:2;!D:3; B:4;!C:5;"
    offsets = bytes(3) + data.index(b" B:").to_bytes(3, "little")
    for index, key in enumerate((b"A", b"AB", b"ABC", b"AD", b"B", b"BC")):
        assert search(key, offsets, data) == index
    for key in (b"", b"AA", b"ABA", b"ABD", b"AC", b"ADA", b"BA", b"ZZ"):
        assert search(key, offsets, data) == -1
    for invalid in (None, 1, bytearray(data), b"", b" A", b" A:2", b" A:110000;", b" A:X;"):
        assert search(b"A", bytes(3), invalid) == -2
    assert search(b"A", b"\xff\xff\xff", data) == -2
    assert search(b"A", b"\0\0", data) == -2
