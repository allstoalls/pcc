"""Classes deriving from bytes, as Cython's ``BytesLiteral(bytes)``.

pcc refused such a class with PCC-PY-BUILTIN-CONTAINER-BASE-UNIMPLEMENTED.
An instance now keeps the exact bytes ``bytes.__new__`` made in its
appended payload owner, as int, float, str and tuple subclasses keep their
values, and the bytes type object answers its special methods, ``find`` and
``__new__`` for it through the MRO. Methods compute on that payload, and
bytes-like consumers (concatenation, ``join``, ``bytearray()``, ``%b``,
``memoryview()``) read its buffer. The program prints the same in CPython and compiled with
pcc's self backend.
"""
from __future__ import annotations

import os
import subprocess
import sys
import textwrap

_PROGRAM = r'''
    import copy


    class BytesLiteral(bytes):
        encoding = None

        def __deepcopy__(self, memo):
            return self

        def byteencode(self):
            return bytes(self)

        def __str__(self):
            return self.decode('ISO-8859-1')

        is_unicode = False


    def bytes_literal(s, encoding):
        assert isinstance(s, bytes)
        s = BytesLiteral(s)
        s.encoding = encoding
        return s


    b = bytes_literal(b"ab\xffc", "utf8")
    print(type(b).__name__, isinstance(b, bytes), len(b), b == b"ab\xffc", b"ab\xffc" == b, b != b"x", b[1], b[1:3], list(b))
    print(b.byteencode(), type(b.byteencode()).__name__, str(b), b.encoding, b.is_unicode)
    print(repr(b), b + b"z", type(b + b"z").__name__, b"z" + b, bytearray(b"y") + b, hash(b) == hash(b"ab\xffc"), b in {b"ab\xffc"}, {b: 1}[b"ab\xffc"])
    print(b"\xff" in b, 99 in b, b.decode("latin-1"), b.upper(), b.startswith(b"ab"), b.replace(b"a", b"A"), b.split(b"\xff"))
    print(bytearray(b), b"%s|%b" % (b, b), "%s" % b, f"{b!r}", b.hex(), bytes(memoryview(b)), b"-".join([b, b"q"]))
    print(bytes(memoryview(b)[1:3]), len(memoryview(b)), memoryview(b)[0])
    print(BytesLiteral(), BytesLiteral(3), BytesLiteral([65, 66]), BytesLiteral("é", "utf-8"), type(BytesLiteral()).__name__)
    print(sorted([BytesLiteral(b"b"), b"a"]), max(b), b.find(b"c"), b * 2, 2 * b, b.count(b"a"), b < b"b", b"b" > b)
    print(copy.deepcopy(b) is b, copy.copy(b) == b, bytes.__len__(b), bytes.upper(b), b.__bytes__(), b.__getnewargs__())


    class B2(bytes):
        def __new__(cls, v):
            self = super().__new__(cls, v)
            self.extra = 1
            return self


    x = B2(b"q")
    print(x, x.extra, type(x).__name__, bytes(x), type(bytes(x)).__name__, str(x), repr(x))
    print(bytes.__new__(B2, b"w"), type(bytes.__new__(B2, b"w")).__name__)
    data = bytes([65, 66, 67, 68])
    first, second = B2(data), B2(data)
    first.extra = 9
    print(bytes.__new__(bytes, data) is data, first is not data, second is not first, second.extra)

    class Override(bytes):
        def __bytes__(self):
            return b"changed"

    print(B2(Override(data)), bytes.__new__(B2, "text", encoding="utf8"))
    for value in (b"", b"x", b"xy", data):
        item = B2(value)
        left = bytes.__bytes__(item)
        right = bytes.__bytes__(item)
        print("bytes identity", left, type(left) is bytes, left is value, left is right,
              bytes.__bytes__(value) is value, item.__getnewargs__()[0] is left)
    try:
        b + "s"
    except TypeError as e:
        print("TypeError", e)
    try:
        bytes.__len__(1)
    except TypeError as e:
        print("TypeError", e)
    try:
        bytes.__new__(int, b"")
    except TypeError as e:
        print("TypeError", e)
'''


def test_bytes_subclasses_match_cpython(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "main.py"
    main.write_text(textwrap.dedent(_PROGRAM).lstrip(), encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-E", "-s", str(main)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    binary = tmp_path / "main.out"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout


def test_re_matches_a_bytes_subclass_subject(tmp_path):
    # Cython's escape_byte_string runs a bytes pattern's sub() over a
    # BytesLiteral; pcc's _sre reads a non-exact subject through memoryview.
    from pcc.frontends.python.pipeline import compile_python

    source = textwrap.dedent(r'''
        import re


        class BytesLiteral(bytes):
            encoding = None


        replacements = {b"\\": b"\\\\", b'"': b'\\"', b"\n": b"\\n"}
        sub = re.compile(rb'([\\"\n])').sub


        def replace(m):
            return replacements[m.group(1)]


        value = BytesLiteral(b'a"b\\c\nd')
        print(sub(replace, value), re.search(rb"b.c", value).group(0), re.findall(rb"[a-d]", value))
    ''').lstrip()
    main = tmp_path / "main.py"
    main.write_text(source, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-E", "-s", str(main)],
        capture_output=True, text=True, timeout=120, cwd=tmp_path,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    binary = tmp_path / "main.out"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120, cwd=tmp_path,
        env={**os.environ, "PATH": "/nonexistent", "PCC_GC_REFCOUNT_PROVENANCE_PROBE": "2"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert "pcc runtime:" not in native.stderr, native.stderr[-2000:]
    assert native.stdout == expected.stdout
