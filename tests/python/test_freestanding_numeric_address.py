"""Numeric addresses and the errors of a listening socket against CPython's socket module."""
import ctypes
import errno
import random
import socket

import pytest

from tests.python.freestanding_library import NATIVE, library, word

pytestmark = NATIVE


@pytest.fixture(scope="module")
def loaded(tmp_path_factory):
    return library("freestanding_platform_socket", tmp_path_factory.mktemp("socket"))


def expected(text):
    for family, number in ((socket.AF_INET, 4), (socket.AF_INET6, 6)):
        try:
            return number, socket.inet_pton(family, text)
        except OSError:
            pass
    return 0, b""


def texts():
    yield from ("", ":", "::", ":::", "::1", "1::", "1:2:3:4:5:6:7:8", "1:2:3:4:5:6:7:8:", ":1:2:3:4:5:6:7:8", "1:2:3:4:5:6:7::",
                "::2:3:4:5:6:7:8", "1::3:4:5:6:7:8", "1:2:3:4::5:6:7:8", "::ffff:1.2.3.4", "1:2:3:4:5:6:1.2.3.4", "1:2:3:4:5:6:7:1.2.3.4",
                "1.2.3.4::", "::1.2.3", "::1.2.3.256", "::1.2.3.4:5", "1::2::3", "12345::", "g::", "1.2.3.4", "1.2.3", "1.2.3.4.5", "256.1.1.1", "1..2.3")
    source = random.Random(1)
    for _ in range(30000):
        groups = [f"{source.randrange(65536):x}" for _ in range(source.choice((6, 7, 8, 8, 9)))]
        if source.random() < 0.3:
            groups[-1] = ".".join(str(source.randrange(1, 260)) for _ in range(source.choice((4, 4, 4, 3))))
        if source.random() < 0.7:
            start = source.randrange(len(groups) + 1)
            groups[start:source.randint(start, len(groups))] = [""] * source.choice((1, 1, 2, 3))
        yield ":".join(groups)


def test_numeric_addresses_are_those_of_inet_pton(loaded):
    parse, out = word(loaded, "pcc_platform_socket_parse_numeric_span"), ctypes.create_string_buffer(16)
    kinds = set()
    for text in texts():
        kind = parse(text.encode(), 0, len(text), out)
        assert (kind, out.raw[:{0: 0, 4: 4, 6: 16}[kind]]) == expected(text), text
        kinds.add(kind)
    assert kinds == {0, 4, 6}


def test_a_listening_socket_reports_the_error_of_the_system(loaded):
    listen = word(loaded, "pcc_platform_tcp_listen_with_backlog")
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = str(server.getsockname()[1]).encode()
        assert listen(b"127.0.0.1", port, 0, 5) == -errno.EADDRINUSE
    assert listen(b"192.0.2.1", b"0", 0, 5) == -errno.EADDRNOTAVAIL
    descriptor = listen(b"::", b"0", 0, 5)
    with socket.socket(fileno=descriptor) as server:
        assert server.getsockname()[0] == "::"
