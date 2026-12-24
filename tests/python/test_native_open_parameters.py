"""open() with all of its parameters, and the attributes of file objects.

open(file, mode, buffering, encoding, errors, newline, closefd, opener) by
position or keyword, through ``builtins.open`` or a name bound to it: line
buffering, unbuffered binary files, descriptors with and without closefd,
openers, which get the path and the os.open flags and return the descriptor,
CPython's errors for wrong arguments, ``name``, ``mode``, ``encoding`` and
``errors`` of files and of sys.stdin/stdout/stderr, and utf-8-sig files that
write and skip the signature. Each program prints the same in CPython and
compiled with pcc's self backend, in its own directory.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_PROGRAMS = {
    'line_buffering_and_descriptors': r'''
import os
# Line buffering, explicit sizes and descriptors.
def content(): return open("oq.txt").read()
f = open("oq.txt", "w", 1); f.write("ab"); print(repr(content())); f.write("c\nd"); print(repr(content())); f.close(); print(repr(content()))
f = open("oq.txt", "wb", 0); f.write(b"xy"); print(repr(content())); f.close()
f = open("oq.txt", "w", 4096); f.write("q\n"); print(repr(content())); f.close(); print(repr(content()))
d = os.open("oq.txt", os.O_RDONLY)
f = open(d, closefd=False); print(f.read(), f.name == d); f.close(); os.close(d)
d = os.open("oq.txt", os.O_RDONLY); f = open(d, "rb"); print(f.read()); f.close()
def t(*a, **k):
    try: open(*a, **k); return "opened"
    except Exception as e: return type(e).__name__, str(e)
print(t(), t("oq.txt", closefd=False), t("oq.txt", bogus=1), t("oq.txt", "r", mode="r"), t("oq.txt", None), t(*range(9)), t("/none", "r", 1), t("oq.txt", "r", 2 ** 40))
with open("oq.txt", "r", -1, None, None, None, True, None) as f: print(f.read())
import builtins
with builtins.open("oq.txt", buffering=-1) as f: print(f.read())
print(open, open is builtins.open, list(map(lambda p: p.closed, [open("oq.txt")])))
os.remove("oq.txt")
''',
    'buffering_arguments': r'''
import os
def t(*a, **k):
    try: 
        f = open(*a, **k)
        f.close(); return "ok"
    except Exception as e: return type(e).__name__, str(e)
g = open
with g("ob.txt", "w") as f: f.write("a\n")
print(t("ob.txt", "r", 0), t("ob.txt", "rb", 0), t("ob.txt", "r", 1), t("ob.txt", buffering=512), t("ob.txt", "r", "x"), t(file="ob.txt", mode="rb"), t("ob.txt", "rb", -1, "ascii"))
os.remove("ob.txt")
''',
    'builtins_module_calls': r'''
import builtins
with builtins.open("/dev/null", buffering=-1) as f: print(f.read())
print(builtins.sorted([2, 1], key=lambda v: v), builtins.pow(2, exp=3), builtins.len([1]), builtins.max(3, 4), builtins.eval("1+2", {}))
def f(o):
    with builtins.open("/dev/null") as f: print(f.read())
    g = builtins.open("/dev/null", "r", -1)
    g.close()
    builtins.print("x", 1, sep="-")
    return builtins.isinstance(o, int), builtins.getattr(o, "zz", 5), builtins.repr(o), builtins.sum([1, o])
print(f(3))
''',
    'builtins_open_positional': r'''
import builtins
f = builtins.open("/dev/null", "w", 1)
f.close()
''',
    'descriptor_without_closefd': r'''
import os
f = open(0, closefd=False); f.close()
with open("/dev/null", "r", -1) as f: print(f.read())
''',
    'open_imported_from_builtins': r'''
from builtins import open as _builtin_open
import builtins
_s = sorted
def open(x):
    return _builtin_open(x, "rb")
def sorted(x): return "mine"
f = open("/dev/null"); print(f.mode, f.name); f.close()
f = _builtin_open("/dev/null"); print(f.mode, f.name, getattr(f, "name"), f.read()); f.close()
print(_s([2, 1], key=lambda v: -v), sorted([2, 1]))
g = f.readline
print(g.__self__.name, g.__self__.mode, g.__self__.encoding)
''',
    'bound_file_methods': r'''
f = open("/dev/null", "rb")
r = f.readline
print(r.__self__ is f, r.__self__.name, r.__name__)
s = "abc".upper; print(s.__self__, s.__name__)
l = [1]; a = l.append; print(a.__self__ is l, a.__name__)
d = {1: 2}; g = d.get; print(g.__self__ is d, g.__name__)
import io
b = io.BytesIO(b"x"); r = b.readline; print(r.__self__ is b)
t = io.StringIO("x"); r = t.readline; print(r.__self__ is t)
try: print(r.__self__.name)
except AttributeError as e: print(type(e).__name__)
''',
    'file_attributes_and_signatures': r'''
import os, tempfile, codecs
print("é".encode("utf-8-sig"), "".encode("utf_8_sig"), "\ud800".encode("UTF-8-SIG", "surrogatepass"))
for b in (b"\xef\xbb\xbfab", b"ab", b"", b"\xef\xbb", b"\xef\xbb\xbf\xff", b"\xef\xbb\xbf\xef\xbb\xbf"):
    try: print(repr(b.decode("utf-8-sig")))
    except UnicodeDecodeError as e: print(e.encoding, e.start, e.end, e.object, e.reason)
print(codecs.lookup("utf-8-sig").name, codecs.lookup("UTF_8_SIG").decode(b"\xef\xbb\xbfx"))
d = tempfile.mkdtemp(); p = os.path.join(d, "a.txt")
def raw():
    with open(p, "rb") as f: return f.read()
with open(p, "w", encoding="utf-8-sig") as f:
    print(f.name == p, f.mode, f.encoding, f.errors, f.line_buffering, f.closed); f.write("aé\n"); f.write("b\n")
print(raw())
with open(p, encoding="utf-8-sig") as f:
    print(repr(f.readline()), repr(f.read()), f.seek(0), repr(f.read(2)), repr(f.read()), f.mode)
with open(p, "a", encoding="utf-8-sig") as f: f.write("c\n")
print(raw())
open(p, "wb").write(b"xy"); print([line for line in open(p, encoding="utf-8-sig")])
open(p, "wb").close()
with open(p, encoding="utf-8-sig") as f: print(repr(f.read()))
with open(p, "a", encoding="utf-8-sig", errors="replace") as f: f.write("c\n"); print(f.errors, f.encoding, f.mode)
print(raw())
open(p, "wb").write(b"\xef\xbb"); 
try: print(repr(open(p, encoding="utf-8-sig").read()))
except UnicodeDecodeError as e: print(e)
for m in ("rb", "wb", "r+b", "w+b", "ab", "a+b", "+rb", "br", "r", "rt", "w", "w+", "a", "r+", "tr"):
    with open(p, m) as f: print(m, f.mode, f.name == p, hasattr(f, "encoding"), getattr(f, "errors", None))
os.remove(p)
for m in ("xb",):
    with open(p, m) as f: print(m, f.mode)
with open(p.encode(), "rb") as f: print(f.name == p.encode(), type(f.name).__name__)
fd = os.open(p, os.O_RDONLY)
with open(fd) as f: print(f.name == fd, f.mode, f.encoding)
f = open(p); r = f.readline; f.close(); print(f.name == p, f.mode, f.closed, r.__self__.name == p)
import sys
print(sys.stdin.name, sys.stdout.name, sys.stderr.name, sys.stdin.mode, sys.stdout.mode, sys.stdout.encoding, sys.stderr.errors)
class P:
    def __fspath__(self): return p
with open(P()) as f: print(f.name == p, type(f.name).__name__)
for a in ("nope",):
    try: getattr(f, a); print("has", a)
    except AttributeError as e: print(a)
''',
    'openers': r'''
import os
seen = []
def opener(path, flags):
    seen.append((type(path).__name__, path, flags))
    return os.open(path, flags, 0o666)
with open("op.txt", "w", opener=opener) as f:
    f.write("abc\n"); print(f.name, f.mode, f.closed)
print(f.closed)
for m in ("r", "a", "r+", "w+", "a+", "rb", "ab", "r+b"):
    with open("op.txt", m, opener=opener) as f: print(m, f.name, f.mode)
    if m == "w+": open("op.txt", "w").write("abc\n")
with open("op.txt", opener=opener) as f: print(repr(f.read()))
with open("opx.txt", "x", opener=opener) as f: print(f.name, f.mode)
class P:
    def __fspath__(self): return "op.txt"
with open(P(), opener=opener) as f: print(f.name, f.read())
with open(b"op.txt", "rb", opener=opener) as f: print(f.name, f.read())
with open("op.txt", "rb", buffering=0, opener=opener) as f: print(f.name, f.mode, f.read())
print(seen)
for bad in (lambda p, f: -1, lambda p, f: -17, lambda p, f: "3", lambda p, f: 2 ** 40):
    try: open("op.txt", opener=bad); print("opened")
    except (ValueError, TypeError, OverflowError) as e: print(type(e).__name__, e)
calls = []
def recording(p, f):
    calls.append(p)
    return os.open(p, f)
for m in ("q", "rr", "rw", "rbt", "", "b", "+", "r++", "bb", "U", "wx", "b+"):
    try: open("op.txt", m, opener=recording)
    except ValueError as e: print(repr(m), e)
try: open("op.txt", "b", encoding="utf-8", opener=recording)
except ValueError as e: print(e)
try: open("op.txt", "rb", -1, "utf-8", opener=recording)
except ValueError as e: print(e)
try: open("op.txt", "r", 0, opener=recording)
except ValueError as e: print(e)
try: open("op.txt", closefd=False, opener=recording)
except ValueError as e: print(e)
print(calls)
fd = os.open("op.txt", os.O_RDONLY)
with open(fd, opener=lambda p, f: 1 / 0) as f: print(f.name == fd, f.read())
fd = os.open("op.txt", os.O_RDONLY)
with os.fdopen(fd, opener=lambda p, f: 1 / 0) as f: print(f.name == fd, f.read())
def failing(p, f): raise OSError(5, "no")
try: open("op.txt", opener=failing)
except OSError as e: print(e.errno, e.strerror)
os.remove("op.txt"); os.remove("opx.txt")
''',
}


def _outputs(tmp_path, name, program):
    """CPython's and the self-backend program's standard output."""
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program.replace('"/dev/null"', repr(os.devnull)), encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", "-W", "ignore", str(source)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    return expected.stdout.splitlines(), native.stdout.splitlines()


@pytest.mark.parametrize("name", sorted(_PROGRAMS))
def test_open_matches_cpython(tmp_path, name):
    expected, native = _outputs(tmp_path, name, _PROGRAMS[name])
    assert native == expected
