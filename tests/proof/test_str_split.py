"""Bind rightmost selection to actual byte searches, including overlapping starts."""
from __future__ import annotations

from itertools import product
from pathlib import Path

import pytest

from pcc.proof import str_split
from pcc.proof.session import CheckError, Session
from tests.python.runtime_body_model import load_functions


def test_rightmost_is_a_matching_greatest_start_and_strictly_shortens_the_prefix():
    path = Path(str_split.__file__)
    assert Session().check_file(path) == "pcc.proof.str_split"
    source = path.read_text()
    for wrong in ("0", "count - 1"):
        mutant = source.replace("return count\n", f"return {wrong}\n")
        assert mutant != source
        with pytest.raises(CheckError):
            Session().check_source("wrong_split", mutant)


def _runtime():
    # All addresses are (buffer, byte offset). Only allocation and memory
    # primitives are modeled. Both searches and the split loop run as written.
    def span(addr, size):
        data, start = addr
        assert 0 <= start <= start + size <= len(data)
        return data[start:start + size]

    def add(addr, offset):
        if isinstance(addr, bytes):
            assert offset == env["PYSTROBJECT_DATA_OFFSET"]
            return addr, 0
        data, start = addr
        return data, start + offset

    def memchr(addr, value, size):
        pos = span(addr, size).find(bytes([value]))
        return None if pos < 0 else add(addr, pos)

    def word(addr, at):
        # A str's length, or eight bytes of its text.
        if isinstance(addr, bytes):
            return len(addr)
        return int.from_bytes(span(add(addr, at), 8), "little", signed=True)

    env = dict(
        i64=int, wrapping_mul_i64=lambda x, y: ((x * y + (1 << 63)) & ((1 << 64) - 1)) - (1 << 63),
        load_i64=word, load_i32=lambda s, at: 0, load_i8=lambda addr, at: span(add(addr, at), 1)[0],
        _memcmp=lambda a, b, size: int(span(a, size) != span(b, size)), _memchr=memchr,
        ptr_add=add, ptr_to_int=lambda addr: addr[1], ptr_is_null=lambda x: x is None,
        ptr_eq=lambda x, y: x is y, py_list_new=lambda n: [], py_list_append=list.append, pcc_list_append_new=list.append,
        py_list_reverse=list.reverse, _str_from_range=span, py_decref=lambda obj: None,
        py_incref=lambda obj: None,
    )
    path = Path(__file__).parents[2] / "pcc/runtime/py/py_str_accessors.py"
    env.update(pcc_memchr=memchr, pcc_memcmp=env["_memcmp"], ptr_diff=lambda a, b: a[1] - b[1])
    load_functions(path.with_name("freestanding_mem_str.py"), {"pcc_byte_find", "pcc_byte_rfind"}, env)
    load_functions(path, {"_str_split_literal"}, env)
    search = env["pcc_byte_rfind"]

    def checked(data, end, target, width):
        text = span(data, end)
        sep = span(target, width)
        chosen = str_split.rightmost(end - width + 1, lambda i: text.startswith(sep, i))
        result = search(data, end, target, width)
        assert result + 1 == chosen
        return result

    env["pcc_byte_rfind"] = checked
    return env


def _strings(max_length):
    for size in range(max_length + 1):
        for letters in product("ab", repeat=size):
            yield "".join(letters)


def test_production_cuts_match_proved_search_and_python():
    env = _runtime()
    split = env["_str_split_literal"]
    pairs = product(_strings(6), (s for s in _strings(3) if s))
    # Longer texts are searched a word at a time.
    extra = [("a\0a\0a", "a\0a"), ("猫猫猫", "猫猫"), ("🙂a🙂a🙂", "🙂a🙂"),
             ("ab" * 9, "a"), ("b" + "a" * 17, "b"), ("a" * 8 + "b" + "a" * 8, "ba"),
             ("\x7f\x80" * 9, "\x80"), ("a" * 25, "aaa"), ("a" * 23, "b")]
    for text, sep in (*pairs, *extra):
        value = text.encode()
        for limit in (-1, 0, 1, 2, 2**63 - 1):
            for reverse, method in enumerate((text.split, text.rsplit)):
                result = split(value, value, sep.encode(), limit, reverse)
                assert [part.decode() for part in result] == method(sep, limit)
    # The baseline selected the first occurrence of an overlapping match.
    env["pcc_byte_rfind"] = env["pcc_byte_find"]
    value = b"ababa"
    assert split(value, value, b"aba", -1, 1) != value.rsplit(b"aba")
