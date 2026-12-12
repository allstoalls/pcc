"""A user method named like a str or bytes method must not be hijacked.

The native str/bytes routes for a receiver of unknown (dyn) type are chosen
by the method *name*: ``u.encode("x")``, ``u.join(xs)``, ``u.upper()``.
The name is no evidence of the receiver's type -- user classes define
``encode``, ``decode``, ``join`` and ``replace`` -- so each route now tests
the receiver's exact run-time type and sends every other receiver through
attribute lookup, as CPython does (Python Language Reference 6.3.1,
attribute references; 6.3.4, calls).

Before the guard, ``u.encode("x")`` reached ``str.encode`` with the user
object (``LookupError: unknown encoding: x``), ``u.upper()`` read it as a
str (a segmentation fault), predicates such as ``u.isdigit()`` answered
``False`` without calling the method, and ``u.decode(a, b, c)`` was
rejected at compile time.

A one-module ``--python-library`` compile has the related by-name defect
for a receiver whose static type names a class the module does not lower
(an imported class): the only class declaring the method name was taken as
the receiver's class. ``tokenizer.decode(prev, token)`` bound to the
module's own ``Engine.decode``.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.codegen.string_method_lowering import (
    _BYTES_METHOD_NATIVE,
    _STR_METHOD_NATIVE,
)


REPO_ROOT = Path(__file__).resolve().parents[2]

NAMES = tuple(sorted(_STR_METHOD_NATIVE | _BYTES_METHOD_NATIVE))

# Every call shape the native routes distinguish: arity, constant and
# evaluated operands, and the keywords encode/decode/splitlines bind.
SHAPES = (
    "()",
    "('a')",
    "(make('a'))",
    "('a', 1)",
    "('a', make(2))",
    "('a', 'b', 1)",
    "(encoding='x')",
    "('x', errors='y')",
    "(keepends=True)",
    "([1, 2])",
)

_USER_HELPERS = '''\
order = []


def make(value):
    order.append(value)
    return value


class Holder:
    def __init__(self, u):
        self.u = u


def factory():
    """No return annotation: the result is statically dyn."""
    return U()
'''


def _user_class():
    lines = ["class U:"]
    for name in NAMES:
        lines.append(f"    def {name}(self, *args, **kwargs):")
        lines.append(f"        return ('U.{name}', args, sorted(kwargs.items()))")
    return "\n".join(lines) + "\n"


def _user_program():
    lines = [_USER_HELPERS, _user_class(), "", "def by_param(u):"]
    for name in NAMES:
        for shape in SHAPES:
            lines.append(f"    print(u.{name}{shape})")
    lines += ["", "", "def by_receiver_kind(h, xs):"]
    for name in NAMES:
        lines.append(f"    print(h.u.{name}('a'))")
        lines.append(f"    print(xs[0].{name}('a', 1))")
        lines.append(f"    print(factory().{name}())")
        lines.append(f"    print(helper.make_user(U).{name}(make('k')))")
    lines += [
        "",
        "",
        "def main():",
        "    by_param(U())",
        "    by_receiver_kind(Holder(U()), [U()])",
        "    print('order', order)",
        "",
        "",
        "main()",
        "",
    ]
    return "import helper\n\n" + "\n".join(lines)


_HELPER_MODULE = '''\
def make_user(cls):
    """Called as ``helper.make_user(U)``: the result type is not known."""
    return cls()
'''


# Real str, bytes and bytearray values through dyn receivers keep the native
# routes, or reach the methods their type objects hold (py_str_accessors,
# py_bytes_members): ``s.index()``, which the list guard sends to attribute
# lookup, and the bytes methods without a native route. The values and
# exceptions must match CPython. test_text_type_members covers every name
# through each access kind.
_NATIVE_PROGRAM = '''\
order = []


def make(label, value):
    order.append(label)
    return value


def text_calls(s):
    print(repr(s.upper()), repr(s.lower()), repr(s.title()), repr(s.casefold()))
    print(repr(s.strip()), repr(s.strip("Ad")), repr(s.rstrip("d")), repr(s.lstrip("A")))
    print(s.split(), s.split(","), s.split(",", 1), s.rsplit(",", 1))
    print(s.partition(","), s.rpartition(","))
    print(repr(s.replace("b", "z")), repr(s.replace("b", "z", 1)))
    print(repr(s.removeprefix("A")), repr(s.removesuffix("d")))
    print(repr(s.zfill(12)), repr(s.center(13, "-")), repr(s.expandtabs(4)))
    print(repr(s.join(["p", "q"])), repr(s.translate({98: "X"})))
    print(s.count("b"), s.find("b"), s.rfind("b"), s.rindex("b"))
    print(s.index("b"), s.index("b", 2), s.index("b", make("start", 1)))
    print(s.startswith("A"), s.startswith("b", 1), s.endswith("d"), s.endswith("c", 0, 4))
    print(s.isdigit(), s.isalpha(), s.isspace(), s.isalnum(), s.isupper(), s.islower())
    print(s.isascii(), s.isidentifier(), s.isprintable(), s.isnumeric(), s.isdecimal(), s.istitle())
    print(s.splitlines(), s.splitlines(True), s.splitlines(keepends=make("keepends", True)))
    print(s.encode(), s.encode("utf-8", "strict"), s.encode(errors="strict"))
    print(s.encode(encoding=make("encoding", "ascii")))
    try:
        s.rindex("q")
    except ValueError:
        print("rindex ValueError")
    try:
        s.index("q")
    except ValueError:
        print("index ValueError")
    try:
        s.encode("utf-8", encoding="ascii")
    except TypeError:
        print("encode TypeError")
    try:
        s.encode(bogus=1)
    except TypeError:
        print("encode keyword TypeError")


def binary_calls(b, digits):
    print(b.decode(), b.decode("ascii"), b.decode("utf-8", "strict"), b.decode(errors="strict"))
    print(b.hex())
    print(repr(b.strip()), repr(b.strip(b"Ad")), repr(b.rjust(12, b"*")), repr(b.ljust(12)))
    # The ASCII predicates and one-argument startswith/endswith read the
    # bytes payload layout, not the str one.
    print(b.startswith(b"Ab"), b.startswith(b"b"), b.endswith(b"cb"), b.startswith((b"x", b"A")))
    print(b.isdigit(), b.isalpha(), b.isalnum(), b.isspace(), b.isascii(), b.islower(), b.isupper(), b.istitle())
    print(digits.isdigit(), digits.isalnum(), digits.isalpha(), digits.isascii(), digits.istitle())
    print(repr(b.upper()), repr(b.lower()), repr(b.capitalize()), repr(b.swapcase()), repr(b.title()))
    print(b.split(), b.split(b","), b.split(b",", 1), b.rsplit(b",", 1), b.split(sep=b"c", maxsplit=1))
    print(b.partition(b","), b.rpartition(b"b"), b.splitlines(), b.splitlines(True))
    print(repr(b.replace(b"b", b"z")), repr(b.replace(b"b", b"z", 1)), repr(b.replace(b"", b"-", 2)))
    print(repr(b.removeprefix(b"A")), repr(b.removesuffix(b"cb")), repr(b.removesuffix(b"x")))
    print(repr(b.zfill(8)), repr(b.center(9, b"-")), repr(b.expandtabs(4)), repr(b.join([b"p", b"q"])))
    print(repr(b.translate(None, b"b")), b.hex(":"), b.hex(b"-", 2), b.hex(":", -2))
    print(b.count(b"b"), b.count(98), b.rfind(b"b"), b.index(b"b"), b.rindex(b"b"), b.endswith(b"c", 0, 4))
    try:
        b.startswith("A")
    except TypeError:
        print("startswith TypeError")
    try:
        b.index(b"q")
    except ValueError:
        print("index ValueError")


def main():
    text_calls("Ab,c\\tb\\nd")
    print(make("receiver", "a-b").replace(make("old", "-"), make("new", "+")))
    binary_calls(b"Ab,cb", b"2024")
    binary_calls(bytearray(b"Ab,cb"), bytearray(b"Title"))
    print("order", order)


main()
'''


def _run_cpython(path):
    run = subprocess.run(
        [sys.executable, str(path)], capture_output=True, text=True,
        timeout=120, cwd=str(path.parent),
    )
    assert run.returncode == 0, run.stderr
    return run.stdout


def _run_pcc(source, tmp_path):
    binary = tmp_path / (source.stem + ".exe")
    build = subprocess.run(
        [
            sys.executable, "-m", "pcc",
            "--ir-scaffold=on", "--backend", "self",
            str(source), "-o", str(binary),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=1800,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        cwd=str(tmp_path),
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout


def _write_user_program(tmp_path):
    source = tmp_path / "user_named.py"
    source.write_text(_user_program(), encoding="utf-8")
    (tmp_path / "helper.py").write_text(_HELPER_MODULE, encoding="utf-8")
    return source


def test_user_program_covers_every_native_name(tmp_path):
    """New native names must join the corpus, not bypass it."""
    text = _user_program()
    for name in NAMES:
        assert f"    def {name}(self, *args, **kwargs):" in text
        assert f"u.{name}(" in text and f"factory().{name}(" in text


def test_user_named_methods_cpython_reference(tmp_path):
    """The contract comes from CPython: every call reaches the user method."""
    output = _run_cpython(_write_user_program(tmp_path))
    calls = [line for line in output.splitlines() if line.startswith("('U.")]
    assert len(calls) == len(NAMES) * (len(SHAPES) + 4)
    assert "('U.encode', ('x',), [('errors', 'y')])" in output
    assert "('U.join', ([1, 2],), [])" in output


@pytest.mark.pcc_gate(probe="self_backend")
def test_user_named_methods_are_not_hijacked(tmp_path):
    source = _write_user_program(tmp_path)
    expected = _run_cpython(source)
    assert _run_pcc(source, tmp_path) == expected


def test_native_receivers_cpython_reference(tmp_path):
    source = tmp_path / "native_named.py"
    source.write_text(_NATIVE_PROGRAM, encoding="utf-8")
    output = _run_cpython(source)
    assert "encode TypeError" in output and "rindex ValueError" in output
    assert "index ValueError" in output and "startswith TypeError" in output
    assert output.splitlines()[-1] == (
        "order ['start', 'keepends', 'encoding', 'receiver', 'old', 'new']"
    )


@pytest.mark.pcc_gate(probe="self_backend")
def test_native_receivers_keep_native_routes(tmp_path):
    source = tmp_path / "native_named.py"
    source.write_text(_NATIVE_PROGRAM, encoding="utf-8")
    assert _run_pcc(source, tmp_path) == _run_cpython(source)


_LIBRARY_TOKENIZER = '''\
class Tokenizer:
    def decode(self, prev, token):
        return b"piece"


def load() -> Tokenizer:
    return Tokenizer()
'''

_LIBRARY_ENGINE = '''\
from library_tokenizer import Tokenizer, load


class Engine:
    def decode(self, token):
        return token


class Holder:
    def __init__(self, tokenizer: Tokenizer):
        self.tokenizer = tokenizer

    def run(self):
        return self.tokenizer.decode(1, 2)


def detokenize(tokenizer: Tokenizer, prev, token):
    return tokenizer.decode(prev, token)


def through_attribute(holder: Holder):
    return holder.tokenizer.decode(3, 4)
'''


def test_library_receiver_of_imported_class_is_not_another_class(tmp_path):
    """One-module library compile: the imported class is not lowered here."""
    (tmp_path / "library_tokenizer.py").write_text(_LIBRARY_TOKENIZER, encoding="utf-8")
    source = tmp_path / "library_engine.py"
    source.write_text(_LIBRARY_ENGINE, encoding="utf-8")
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--python-library", "--emit-llvm", str(source)],
        cwd=str(REPO_ROOT), capture_output=True, text=True, timeout=600,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    text = (tmp_path / "library_engine.ll").read_text(encoding="utf-8")
    bodies = dict(
        (match.group(1), match.group(2))
        for match in re.finditer(r'^define[^\n]*@"?([\w.]+)"?\([^\n]*\{\n(.*?)^}', text, re.M | re.S)
    )
    for function in (
        "user_library_engine_detokenize",
        "user_library_engine_Holder_run",
        "user_library_engine_through_attribute",
    ):
        body = bodies[function]
        assert not re.search(r'call [^\n]*@"?user_library_engine_Engine_decode', body), function
        assert "@py_obj_load_method(" in body, function
