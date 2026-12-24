"""What changed from CPython 3.15.0 to 3.15.3 and shows in a program's output.

Each program prints its result; EXPECTED is CPython 3.15.3's output, which the
host test checks first, so a wrong expectation cannot pass. LIBRARY uses only
modules whose pcc source also runs on the host. RUNTIME needs a native binary:
the regex engine, percent formatting, the truth test, the decompressors and
the sockets are pcc runtime code.
"""
from __future__ import annotations

import os
import runpy
import subprocess
import sys

import pytest


SHOW = r'''
def show(label, call):
    try:
        print(label, repr(call()))
    except Exception as error:
        print(label, type(error).__name__ + ": " + str(error))
'''

LIBRARY = SHOW + r'''
import configparser
import hmac
import io
import json
import subprocess
import tarfile
import xml.etree.ElementTree as ET
import zipfile


def parser():
    result = configparser.ConfigParser()
    result.read_string("[DEFAULT]\nbase = 1\n[one]\na = 1\n[two]\nb = 2\n")
    return result


def pop_section():
    config = parser()
    name, section = config.popitem()
    return name, config.sections()


def clear_sections():
    config = parser()
    config.clear()
    return config.sections(), dict(config.defaults())


def clear_options():
    config = parser()
    config["one"].clear()
    return sorted(config.options("one"))


def zip_flags(name):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr(name, b"x")
    return zipfile.ZipFile(io.BytesIO(stream.getvalue())).infolist()[0].flag_bits & 0x800


def closed_mkdir():
    archive = zipfile.ZipFile(io.BytesIO(), "w")
    archive.close()
    archive.mkdir("d")


def root_link():
    member = tarfile.TarInfo(".")
    member.type = tarfile.SYMTYPE
    member.linkname = "elsewhere"
    try:
        tarfile.tar_filter(member, "out")
    except Exception as error:
        return isinstance(error, tarfile.TarError)
    return "accepted"


def indent():
    root = ET.fromstring("<a>\xa0<b/></a>")
    ET.indent(root)
    return root.text


show("section", pop_section)
show("sections", clear_sections)
show("options", clear_options)
show("hmac", lambda: hmac.new("key", b"m", "sha256"))
show("json", lambda: json.loads('"\\u12"'))
show("process", lambda: str(subprocess.CalledProcessError(3, ["a", "b c"])))
show("signal", lambda: str(subprocess.CalledProcessError(-15, "cmd")))
show("ascii", lambda: zip_flags("plain.txt"))
show("unicode", lambda: zip_flags("caf\xe9.txt"))
show("mkdir", closed_mkdir)
show("root", root_link)
show("space", indent)
'''

LIBRARY_EXPECTED = r"""
section ('one', ['two'])
sections ([], {'base': '1'})
options ['base']
hmac TypeError: key: expected bytes or bytearray, but got 'str'
json JSONDecodeError: Invalid \uXXXX escape: line 1 column 3 (char 2)
process "Command ['a', 'b c'] returned non-zero exit status 3."
signal "Command 'cmd' died with <Signals.SIGTERM: 15>."
ascii 0
unicode 2048
mkdir ValueError: Attempt to write to ZIP archive that was already closed
root True
space '\xa0'
"""[1:]

RUNTIME = SHOW + r'''
import asyncio
import bz2
import lzma
import re
import zlib


def failing(error):
    def get(self):
        raise error
    return property(get)


def truth(value):
    class Sized:
        __bool__ = failing(AttributeError("lookup"))

        def __len__(self):
            return value
    return bool(Sized())


class BytesLookup:
    __bytes__ = failing(AttributeError("lookup"))


class NoBool:
    __bool__ = failing(AttributeError("lookup"))


class BadBool:
    __bool__ = failing(KeyError("lookup"))


class CallBool:
    def __bool__(self):
        raise AttributeError("call")


def negated(pattern, text):
    return re.findall(pattern, text, re.IGNORECASE | re.LOCALE)


def flushed():
    data = zlib.compress(b"payload" * 100)
    decoder = zlib.decompressobj()
    first = decoder.decompress(data, 10)
    return first, len(decoder.flush()), decoder.eof


def cut_short():
    data = zlib.compress(b"payload" * 100)
    decoder = zlib.decompressobj()
    decoder.decompress(data[:-6])
    decoder.flush()
    return decoder.eof


def damaged(module, trailer):
    return module.decompress(module.compress(b"one") + trailer)


async def connect(host):
    await asyncio.open_connection(host, 9)


async def serve(host):
    await asyncio.start_server(print, host, 0)


async def failing_callback():
    seen = []
    done = asyncio.Event()

    def report(loop, context):
        seen.append(context["message"])
        seen.append(str(context["exception"]))
        done.set()

    def connected(reader, writer):
        raise ValueError("callback")

    asyncio.get_running_loop().set_exception_handler(report)
    server = await asyncio.start_server(connected, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    reader, writer = await asyncio.open_connection("127.0.0.1", port)
    await done.wait()
    rest = await reader.read()
    writer.close()
    server.close()
    return seen, rest


show("negated set", lambda: negated(b"[^bc]", b"abcABC"))
show("negated range", lambda: negated(b"[^b-y]", b"abzABZ"))
show("set", lambda: negated(b"[bc]", b"abcABC"))
show("category", lambda: negated(b"[^\\d]", b"1a"))
for name in ("match", "search", "fullmatch"):
    show(name, lambda: getattr(re.compile(""), name)("abc", 2, 1))
show("findall", lambda: re.compile("").findall("abc", 2, 1))
show("at end", lambda: re.compile("").match("abc", 5).span())
show("width", lambda: "%*d" % (-2 ** 63, 1))
show("bytes width", lambda: b"%*d" % (-2 ** 63, 1))
show("left", lambda: "%*d|" % (-4, 1))
show("bytes lookup", lambda: b"%b" % BytesLookup())
show("bytes absent", lambda: b"%b" % 3)
for value in (0, 3, True, -1, "x", 2 ** 70):
    show("length", lambda: truth(value))
show("no length", lambda: bool(NoBool()))
show("other error", lambda: bool(BadBool()))
show("call error", lambda: bool(CallBool()))
show("flush", flushed)
show("cut short", cut_short)
show("bz2 garbage", lambda: damaged(bz2, b"not a stream"))
show("bz2 damaged", lambda: damaged(bz2, b"BZh9damaged"))
show("lzma garbage", lambda: damaged(lzma, b"not a stream"))
show("connect", lambda: asyncio.run(connect("127.0.0.1\0.example.org")))
show("serve", lambda: asyncio.run(serve("127.0.0.1\0.example.org")))
show("callback", lambda: asyncio.run(failing_callback()))
'''

RUNTIME_EXPECTED = r"""
negated set [b'a', b'A']
negated range [b'a', b'z', b'A', b'Z']
set [b'b', b'c', b'B', b'C']
category [b'a']
match None
search None
fullmatch None
findall []
at end (3, 3)
width OverflowError: format argument 1: too big for width
bytes width OverflowError: format argument 1: too big for width
left '1   |'
bytes lookup AttributeError: lookup
bytes absent TypeError: format argument: %b requires a bytes-like object, or an object that implements __bytes__, not int
length False
length True
length True
length ValueError: __len__() should return >= 0
length TypeError: 'str' object cannot be interpreted as an integer
length OverflowError: cannot fit 'int' into an index-sized integer
no length True
other error KeyError: 'lookup'
call error AttributeError: call
flush (b'payloadpay', 690, True)
cut short False
bz2 garbage b'one'
bz2 damaged OSError: Invalid data stream
lzma garbage b'one'
connect ValueError: embedded null character
serve ValueError: embedded null character
callback (['Unhandled exception in client_connected_cb', 'callback'], b'')
"""[1:]

PROGRAMS = {"library": (LIBRARY, LIBRARY_EXPECTED), "runtime": (RUNTIME, RUNTIME_EXPECTED)}


@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_expected_output_is_cpythons(tmp_path, name):
    program, expected = PROGRAMS[name]
    source = tmp_path / (name + ".py")
    source.write_text(program, encoding="utf-8")
    result = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert (result.returncode, result.stderr) == (0, "")
    assert result.stdout == expected


def test_library_modules_match_cpython_on_the_host(tmp_path, monkeypatch, capsys):
    import importlib

    for name in ("configparser", "hmac", "json", "subprocess", "tarfile", "xml.etree.ElementTree", "zipfile"):
        monkeypatch.setitem(sys.modules, name, importlib.import_module("pcc.stdlib." + name))
    monkeypatch.setattr(sys.modules["xml.etree"], "ElementTree", sys.modules["xml.etree.ElementTree"], raising=False)
    source = tmp_path / "library.py"
    source.write_text(LIBRARY, encoding="utf-8")
    runpy.run_path(str(source), run_name="__main__")
    assert capsys.readouterr().out == LIBRARY_EXPECTED


@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_native_binary_matches_cpython(tmp_path, pcc_runtime_archive, name):
    from pcc.frontends.python.pipeline import compile_python

    program, expected = PROGRAMS[name]
    source = tmp_path / (name + ".py")
    output = tmp_path / name
    source.write_text(program, encoding="utf-8")
    compile_python(str(source), str(output), backend="self", ir_scaffold_mode="on",
                   recursive_stdlib=True, runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run(
        [str(output)], capture_output=True, text=True, timeout=60,
        env=dict(os.environ, PATH="", PCC_HOST_PYTHON="/nonexistent/host-python"),
    )
    assert (result.returncode, result.stderr) == (0, ""), result.stdout + result.stderr
    assert result.stdout == expected
