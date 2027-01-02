"""Heads and chunk lines of HTTP/1.1, complete, cut at every byte, and wrong."""
import ctypes

import pytest

from tests.python.freestanding_library import NATIVE, library, word

pytestmark = NATIVE
REQUEST = b"\r\nGET /a?b HTTP/1.1\r\nHost: x\r\nA:\r\nB: \t c d \t\r\nC:\xe9\r\n\r\n"
RESPONSE = b"HTTP/1.0 404 Not Found\r\nA: b\r\n\r\n"


@pytest.fixture(scope="module")
def own(tmp_path_factory):
    return library("freestanding_http1", tmp_path_factory.mktemp("http1"))


def head(own, kind, data, room=20):
    """(size, first part, target or status, version, fields), or the number that says why there is none."""
    table = (ctypes.c_int32 * (7 + 4 * room))()
    size = word(own, "pcc_http1_" + kind)(data, len(data), table, room)

    def part(index):
        return data[table[index]:table[index] + table[index + 1]]
    if size <= 0:
        return size
    return (size, part(0), part(2) if kind == "request" else table[5], table[4],
            [(part(7 + 4 * index), part(9 + 4 * index)) for index in range(table[6])])


def test_heads_are_read_once_they_are_complete(own):
    assert head(own, "request", REQUEST + b"rest") == (
        len(REQUEST), b"GET", b"/a?b", 11, [(b"Host", b"x"), (b"A", b""), (b"B", b"c d"), (b"C", b"\xe9")])
    assert head(own, "response", RESPONSE) == (len(RESPONSE), b"Not Found", 404, 10, [(b"A", b"b")])
    assert head(own, "response", b"HTTP/1.1 200\r\n\r\n") == (16, b"", 200, 11, [])
    for kind, data in (("request", REQUEST), ("response", RESPONSE)):
        assert {head(own, kind, data[:size]) for size in range(len(data))} == {0}


@pytest.mark.parametrize("kind,data,error", [
    ("request", b"GET  / HTTP/1.1\r\n\r\n", -1), ("request", b"G\x01 / HTTP/1.1\r\n\r\n", -1),
    ("request", b"GET / HTTP/2.0\r\n\r\n", -2), ("request", b"GET / HTTP/1.1\r\nA b: c\r\n\r\n", -3),
    ("request", b"GET / HTTP/1.1\r\n a: c\r\n\r\n", -3), ("request", b"GET / HTTP/1.1\r\na : c\r\n\r\n", -3),
    ("request", b"GET / HTTP/1.1\r\na: c\n\r\n", -4), ("request", b"GET / HTTP/1.1\r\na: \x00\r\n\r\n", -4),
    ("response", b"HTTP/1.1 2x0 OK\r\n\r\n", -1), ("response", b"HTTX/1.1 200 OK\r\n\r\n", -2)])
def test_wrong_heads(own, kind, data, error):
    assert head(own, kind, data) == error


def test_a_head_with_too_many_fields(own):
    assert head(own, "request", REQUEST, 3) == -5


def test_lines_before_chunks(own):
    def chunk(data):
        out = (ctypes.c_int32 * 2)()
        size = word(own, "pcc_http1_chunk")(data, len(data), out)
        return (size, out[0] | out[1] << 32) if size > 0 else size
    assert chunk(b"1aF\r\nx") == (5, 0x1AF)
    assert chunk(b"0;a=b\r\n") == (7, 0)
    assert chunk(b"1 \r\n") == (4, 1)
    assert chunk(b"100000000\r\n") == (11, 1 << 32)
    assert [chunk(data) for data in (b"", b"10", b"10\r")] == [0, 0, 0]
    assert [chunk(data) for data in (b"\r\n", b"g\r\n", b"1\n", b"12345678901234\r\n")] == [-1] * 4
