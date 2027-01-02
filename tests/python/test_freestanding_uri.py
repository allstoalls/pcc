"""URLs, percent encoding and paths of the common runtime.

The parts of each URL are what Node.js 22 answers for it.
"""
import ctypes
import posixpath
import random
import urllib.parse

import pytest

from tests.python.freestanding_library import NATIVE, library, word

pytestmark = NATIVE
# (text, base, (href, user, password, host, port, path, query, fragment) or None)
URLS = [
    ("http://h", None, ("http://h/", "", "", "h", "", "/", "", "")),
    ("HTTP://User:P%40ss@EX.com:80/a/./b/../c?q=1#f", None, ("http://User:P%40ss@ex.com/a/c?q=1#f", "User", "P%40ss", "ex.com", "", "/a/c", "?q=1", "#f")),
    ('https://h:444/x y?\'"#<`>', None, ('https://h:444/x%20y?%27%22#%3C%60%3E', '', '', 'h', '444', '/x%20y', '?%27%22', '#%3C%60%3E')),
    ("//o/p", "http://h/a", ("http://o/p", "", "", "o", "", "/p", "", "")),
    ("../x?y", "http://u:p@ex.com:81/a/b/c?d#e", ("http://u:p@ex.com:81/a/x?y", "u", "p", "ex.com", "81", "/a/x", "?y", "")),
    ("", "http://h/a?b#c", ("http://h/a?b", "", "", "h", "", "/a", "?b", "")),
    ("#n", "http://h/a?b#c", ("http://h/a?b#n", "", "", "h", "", "/a", "?b", "#n")),
    ("?n", "http://h/a?b#c", ("http://h/a?n", "", "", "h", "", "/a", "?n", "")),
    ("http:x", "http://h/a/b", ("http://h/a/x", "", "", "h", "", "/a/x", "", "")),
    ("https:x", "http://h/a/b", ("https://x/", "", "", "x", "", "/", "", "")),
    ('http:\\\\h\\a\\b', None, ('http://h/a/b', '', '', 'h', '', '/a/b', '', '')),
    ("file:///C|/a/../../b", None, ("file:///C:/b", "", "", "", "", "/C:/b", "", "")),
    ("/d:/x", "file:///C:/a/b", ("file:///d:/x", "", "", "", "", "/d:/x", "", "")),
    ("..", "file:///C:/a", ("file:///C:/", "", "", "", "", "/C:/", "", "")),
    ("file://localhost/a", None, ("file:///a", "", "", "", "", "/a", "", "")),
    ("file:a", "file://srv/x/y", ("file://srv/x/a", "", "", "srv", "", "/x/a", "", "")),
    ("foo:a b?c d#e f", None, ("foo:a b?c%20d#e%20f", "", "", "", "", "a b", "?c%20d", "#e%20f")),
    ("foo://H%41/p/../q", None, ("foo://H%41/q", "", "", "H%41", "", "/q", "", "")),
    ("foo:/a/..//b", None, ("foo:/.//b", "", "", "", "", "//b", "", "")),
    ("x", "foo:bar", None),
    ("http://127.1", None, ("http://127.0.0.1/", "", "", "127.0.0.1", "", "/", "", "")),
    ("http://0x7f.0.0.0377/", None, ("http://127.0.0.255/", "", "", "127.0.0.255", "", "/", "", "")),
    ("http://1.2.3.256", None, None),
    ("http://1.2.3.4.5", None, None),
    ("http://4294967295", None, ("http://255.255.255.255/", "", "", "255.255.255.255", "", "/", "", "")),
    ("http://[::1]:8080/", None, ("http://[::1]:8080/", "", "", "[::1]", "8080", "/", "", "")),
    ("http://[1:0:0:2:0:0:0:3]", None, ("http://[1:0:0:2::3]/", "", "", "[1:0:0:2::3]", "", "/", "", "")),
    ("http://[::ffff:1.2.3.4]", None, ("http://[::ffff:102:304]/", "", "", "[::ffff:102:304]", "", "/", "", "")),
    ("http://[1::2::3]", None, None),
    ("http://[1:2:3]", None, None),
    ("http://h:99999", None, None),
    ("http://h:/", None, ("http://h/", "", "", "h", "", "/", "", "")),
    ("http://a b", None, None),
    ("http://a%2eb/%2e%2E/%zz", None, ("http://a.b/%zz", "", "", "a.b", "", "/%zz", "", "")),
    ("http://", None, None),
    ("http:///h", None, ("http://h/", "", "", "h", "", "/", "", "")),
    ("http://@h", None, ("http://h/", "", "", "h", "", "/", "", "")),
    ("http://u@h", None, ("http://u@h/", "u", "", "h", "", "/", "", "")),
    ("http://u:@h", None, ("http://u@h/", "u", "", "h", "", "/", "", "")),
    ("http://a@b@c/", None, ("http://a%40b@c/", "a%40b", "", "c", "", "/", "", "")),
    ('  http://h/\ta\nb ', None, ('http://h/ab', '', '', 'h', '', '/ab', '', '')),
    ("http://h/é?é#é", None, ("http://h/%C3%A9?%C3%A9#%C3%A9", "", "", "h", "", "/%C3%A9", "?%C3%A9", "#%C3%A9")),
    ("ws://s:80/", None, ("ws://s/", "", "", "s", "", "/", "", "")),
    ("no base", None, None),
    ("/a", "data:text/plain,x", None),
    ("http://h/a^b|c{d}", None, ("http://h/a^b|c%7Bd%7D", "", "", "h", "", "/a^b|c%7Bd%7D", "", "")),
]


@pytest.fixture(scope="module")
def own(tmp_path_factory):
    return library("freestanding_uri", tmp_path_factory.mktemp("uri"))


def parse(own, text, base=(b"", (ctypes.c_int32 * 12)())):
    data, table = text.encode("utf-8", "surrogatepass"), (ctypes.c_int32 * 12)()
    out = ctypes.create_string_buffer(3 * len(data) + len(base[0]) + 64)
    size = word(own, "pcc_url_parse")(out, table, ctypes.create_string_buffer(data, len(data) + 1), len(data), *base)
    return (out.raw[:size], table) if size >= 0 else size


def parts(parsed):
    text, (scheme, user, host, host_end, port, path, query, fragment, _, has_host, _, size) = parsed[0].decode("ascii"), parsed[1]
    rest = fragment if fragment >= 0 else size
    credentials = host - 1 if has_host and text[host - 1] == "@" else host
    return (text, text[scheme + 2:user] if has_host else "", text[user + 1:credentials] if has_host else "", text[host:host_end],
            str(port) if port >= 0 else "", text[path:query if query >= 0 else rest],
            text[query:rest] if 0 <= query < rest - 1 else "", text[fragment:] if 0 <= fragment < size - 1 else "")


@pytest.mark.parametrize("text,base,expected", URLS)
def test_urls_have_the_parts_that_node_gives_them(own, text, base, expected):
    parsed = parse(own, text, *([parse(own, base)] if base is not None else []))
    assert parsed == -1 if expected is None else parts(parsed) == expected


def test_a_host_beyond_ascii_says_what_is_missing(own):
    assert parse(own, "http://\u00e9.example/") == parse(own, "http://xn--a/") == -2


def test_percent_encoding_and_paths(own):
    def call(name, size, *arguments):
        out = ctypes.create_string_buffer(size + 1)
        size = word(own, name)(out, *arguments)
        return out.raw[:size]
    draw = random.Random(3)
    for _ in range(3000):
        data = bytes(draw.choices(b"%%%+ azAZ09./\\~!*'()-_&=?#\xc3\xa9", k=draw.randint(0, 12)))
        plain, form = urllib.parse.quote_from_bytes(data, "!*'()~"), urllib.parse.quote_from_bytes(data, "*")
        assert call("pcc_percent_encode", 3 * len(data), data, len(data), 8) == plain.encode()
        assert call("pcc_percent_encode", 3 * len(data), data, len(data), 7) == form.replace("%20", "+").replace("~", "%7E").encode()
        assert call("pcc_percent_decode", len(data), data, len(data), 0) == urllib.parse.unquote_to_bytes(data)
        assert call("pcc_percent_decode", len(data), data, len(data), 1) == urllib.parse.unquote_to_bytes(data.replace(b"+", b" "))
        text = "".join(draw.choices(["/", "/", ".", "..", "a", "bc", "\u00e9"], k=draw.randint(0, 9)))
        normal = posixpath.normpath(text).lstrip("/") if text else ""
        for width, code in ((1, "utf-8"), (2, "utf-16-be")):
            data = text.encode(code)
            size = word(own, "pcc_path_normalize")(out := ctypes.create_string_buffer(len(data) + 8), data, len(data) // width, width,
                                                   int(not text.startswith("/")))
            assert out.raw[:size * width].decode(code) == ("" if normal == "." else normal)
