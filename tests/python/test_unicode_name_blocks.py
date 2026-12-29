"""Validate the runtime's packed-name search against Unicode 17 and the data format."""

from pathlib import Path
import unicodedata

import pytest

from tests.python.runtime_body_model import load_functions
from tests.python.test_native_unicode_lookup import port


@pytest.fixture(scope="module")
def range_code():
    def word(data, offset):
        assert 0 <= offset and offset + 4 <= len(data)
        return int.from_bytes(data[offset:offset + 4], "little")

    def byte(data, i):
        assert 0 <= i < len(data)
        return data[i]

    env = dict(PY_TYPE_TUPLE=tuple, PY_TYPE_STR=str, PY_TYPE_BYTES=bytes,
               PYTUPLEOBJECT_ITEMS_OFFSET=24, PYTUPLEOBJECT_LEN_OFFSET=16, C_POINTER_SIZE=8,
               ptr_is_null=lambda obj: obj is None, _type_of=type,
               _stringlike_data=lambda s: s.encode() if type(s) is str else s,
               _stringlike_len=lambda s: len(s.encode()) if type(s) is str else len(s),
               cstr=str.encode, stack_alloc=bytearray, load_i32=word,
               memset=lambda data, c, n: data.__setitem__(slice(0, n), bytes([c]) * n),
               store_i8=lambda data, pos, c: data.__setitem__(pos, c),
               load_i8=byte, load_i64=lambda obj, offset: len(obj),
               load_ptr=lambda obj, offset: obj[(offset - 24) // 8],
               is_tagged_int=lambda value: type(value) is int, untag_int=int)
    path = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_str_accessors.py"
    load_functions(path, {"pcc_unicode_range_code", "_hangul_syllable_code", "_jamo_index"},
                   env, local_helpers=False)
    return env["pcc_unicode_range_code"]


def test_hangul_syllable_names_and_near_misses(range_code):
    ranges = port._NAME_RANGES
    for point in range(0xAC00, 0xD7A4):
        name = unicodedata.name(chr(point))
        assert range_code(name, ranges) == point
        assert range_code(name.lower().encode(), ranges) == point
    for tail in ("", "G", "AAA", "GA ", "GA1", "GA\\0", "AAN", "GGAAGG", "KKA",
                 "AAAGG", "ANGX", "AGA", "AAAAAAA", "ㄱ", "ß", "@", "G-A"):
        name = "HANGUL SYLLABLE " + tail
        with pytest.raises(KeyError):
            unicodedata.lookup(name)
        assert range_code(name, ranges) == -1
    for key in (b"HANGUL SYLLABLE G\\xff", b"HANGUL SYLLABLE GA\\0", b"HANGUL_SYLLABLE GA"):
        assert range_code(key, ranges) == -1


def test_algorithmic_names_check_the_range_and_its_prefix(range_code):
    lookup = range_code
    ranges = port._NAME_RANGES
    previous = 0
    for prefix, first, last in ranges:
        assert previous < first <= last
        previous = last
        for point in (first, (first + last) // 2, last):
            name = unicodedata.name(chr(point))
            assert lookup(name, ranges) == lookup(name.lower().encode(), ranges) == point
            assert lookup("X" + name[1:], ranges) == -1
        for point in (first - 1, last + 1):
            key = prefix + "%04X" % point
            if unicodedata.name(chr(point), None) != key:
                assert lookup(key, ranges) == -1
    for key in (None, 7, b"", b"A-4000", b"CJK UNIFIED IDEOGRAPH-04E00",
                "CJK UNIFIED IDEOGRAPH-+4E00", "CJK UNIFIED IDEOGRAPH-4E_00",
                "CJK UNIFIED IDEOGRAPH-4E00\0", "CJK UNIFIED IDEOGRAPH-004E00"):
        assert lookup(key, ranges) == -1
    for table in (None, (), (None,), ((1,),), ((1, 1, 0x5000),)):
        assert lookup("CJK UNIFIED IDEOGRAPH-4E00", table) == -1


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
