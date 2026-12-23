"""An immediate call through a class loads its method without binding it.

``Response.text(body)`` on an imported class built a bound method, called it
and freed it on every call. The method load now gives a class receiver's
classmethod as its plain function with the class as the first argument, and
static methods and plain functions as they are; whatever the class does not
answer that simply still takes the ordinary attribute read. The program also
covers the two class lookups the same calls make: the attribute-name cache
compares names eight bytes at a time, and a class that defines ``__init__``
is known to take arguments from one method-table probe.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module
from tests.python.pcc1_gate import repo_root


SHAPES = '''import functools


class Resp:
    kind = "resp"

    def __init__(self, body, status=200, headers=None):
        self.body = body
        self.status = status
        self.headers = headers

    @classmethod
    def text(cls, body, status=200, *, tag=None):
        return cls, body, status, tag

    @classmethod
    def many(cls, *parts, **names):
        return cls.__name__, parts, sorted(names.items())

    @classmethod
    def fails(cls):
        raise ValueError(cls.kind)

    @functools.lru_cache(maxsize=None)
    def cached(value):
        return value * 2

    @staticmethod
    def plain(value, other=5):
        return value, other

    def shown(self, suffix=""):
        return str(self.body) + suffix

    class Inner:
        def __init__(self, value):
            self.value = value


class Sub(Resp):
    kind = "sub"


class Meta(type):
    def text(cls, body):
        return "meta", body

    def only_meta(cls, body):
        return cls.__name__, body


class WithMeta(metaclass=Meta):
    @classmethod
    def text(cls, body):
        return "class", body


class MetaWithProperty(type):
    @property
    def text(cls):
        return lambda body: ("property", body)


class Shadowed(metaclass=MetaWithProperty):
    @classmethod
    def text(cls, body):
        return "class", body


class Bare:
    pass


class OnlyNew:
    def __new__(cls, *values):
        made = object.__new__(cls)
        made.values = values
        return made


class Descriptor:
    def __get__(self, instance, owner):
        return lambda value: (owner.__name__, instance is None, value)


class Described:
    made = Descriptor()
    # Names around the eight-byte steps of the name cache, and past its limit.
    a = 1
    abcdefg = 7
    abcdefgh = 8
    abcdefghi = 9
    abcdefgX = 80
    abcdefghijklmno = 15
    abcdefghijklmnop = 16
    abcdefghijklmnoq = 17
    abcdefghijklmnopqrstuvwxyzabcdefghijkl = 38
    abcdefghijklmnopqrstuvwxyzabcdefghijklm = 39
    abcdefghijklmnopqrstuvwxyzabcdefghijklmn = 40
    abcdefghijklmnopqrstuvwxyzabcdefghijklmo = 41
    abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyz = 52
'''

PROGRAM = '''import weakref
from shapes import Bare, Described, OnlyNew, Resp, Shadowed, Sub, WithMeta


def attempt(work):
    try:
        return work()
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def calls():
    cls, body, status, tag = Resp.text("x")
    print(cls is Resp, body, status, tag)
    cls, body, status, tag = Sub.text("y", status=404, tag="t")
    print(cls is Sub, body, status, tag)
    print(Resp.many(), Sub.many(1, 2, b=3, a=4), Resp.many(*[1, 2], **{"k": 1}))
    print(Resp.plain(1), Sub.plain(1, other=2), Resp.cached(21))
    print(Resp.shown(Resp("body"), "!"), Resp.Inner(3).value)
    print(WithMeta.text(1), WithMeta.only_meta(2), Shadowed.text(3), Described.made(4))
    print(attempt(lambda: Resp.text()))
    print(attempt(lambda: Resp.text("x", bad=1)))
    print(attempt(lambda: Resp.fails()), attempt(lambda: Sub.fails()))
    print(attempt(lambda: Resp.missing(1)))
    print(attempt(lambda: Resp.kind()))
    print(Resp.__mro__[0] is Resp, Sub.__mro__[1] is Resp)


def replaced():
    kept = Resp.__dict__["text"]
    results = []
    for step in range(4):
        if step == 1:
            Resp.text = classmethod(lambda cls, body: ("lambda", cls.kind, body))
        elif step == 2:
            Resp.text = staticmethod(lambda body: ("static", body))
        elif step == 3:
            Resp.text = kept
        results.append(Resp.text("z")[:3] if step in (1, 2) else Resp.text("z")[1:])
        results.append(Sub.text("s")[:3] if step in (1, 2) else Sub.text("s")[1:])
    print(results)


def made():
    print(type(Bare()).__name__, attempt(lambda: Bare(1)), attempt(lambda: Bare(a=1)))
    print(OnlyNew(1, 2).values, OnlyNew().values, Resp("b", 1).status, attempt(lambda: Resp()))
    Bare.__init__ = lambda self, value: setattr(self, "value", value)
    print(Bare(5).value)
    del Bare.__init__
    print(attempt(lambda: Bare(5)))


def names():
    total = []
    for _ in range(3):
        total.append((Described.a, Described.abcdefg, Described.abcdefgh, Described.abcdefghi,
                      Described.abcdefgX, Described.abcdefghijklmno, Described.abcdefghijklmnop,
                      Described.abcdefghijklmnoq,
                      Described.abcdefghijklmnopqrstuvwxyzabcdefghijkl,
                      Described.abcdefghijklmnopqrstuvwxyzabcdefghijklm,
                      Described.abcdefghijklmnopqrstuvwxyzabcdefghijklmn,
                      Described.abcdefghijklmnopqrstuvwxyzabcdefghijklmo,
                      Described.abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyz))
    print(total[0], total[0] == total[1] == total[2])
    stem = "abcdefghijklmnopqrstuvwxyzabcdefghijklmnopqrstuvwxyz"
    print([getattr(Described, stem[:size], None) for size in range(1, 53)])
    print(attempt(lambda: Described.abcdef), attempt(lambda: Described.abcdefghj))


def counts():
    body = Described()
    dropped = weakref.ref(body)
    for _ in range(100):
        Resp.text(body)
        Resp.text(body, tag=body)
        Resp.plain(body)
        attempt(Resp.fails)
    print(dropped() is None)
    body = None
    print(dropped() is None)


calls()
replaced()
made()
names()
counts()
'''


def _call_body(statement: str) -> str:
    source = "from shapes import Resp\n\n\ndef probe(value):\n    " + statement + "\n"
    module = infer_module(parse_and_lift(source, "loads.py", "loads"))
    text = str(L1CodeGen(module, ir_scaffold_mode="on").generate(module))
    body = re.search(r"^define [^\n]*@user_loads_probe\w*\([^\n]*\{\n.*?^\}", text, re.M | re.S)
    assert body is not None
    return body.group(0)


@pytest.mark.parametrize("statement", ("return Resp.text(value)", "return Resp.text(value, status=1)"))
def test_imported_class_method_is_loaded_unbound(statement: str) -> None:
    body = _call_body(statement)
    assert len(re.findall(r"call [^\n]*@py_obj_load_method\(", body)) == 1
    assert not re.search(r"call [^\n]*@py_obj_getattr\(", body)


@pytest.mark.integration
def test_class_receiver_calls_native(tmp_path: Path) -> None:
    (tmp_path / "shapes.py").write_text(SHAPES, encoding="utf-8")
    reference = subprocess.run([sys.executable, "-c", PROGRAM], cwd=tmp_path,
                               text=True, capture_output=True, timeout=60)
    assert (reference.returncode, reference.stderr) == (0, "")
    source = tmp_path / "program.py"
    source.write_text(PROGRAM, encoding="utf-8")
    executable = tmp_path / "program"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env.pop("PCC_WITH_THREADS", None)
    build = subprocess.run(
        ["uv", "run", "--project", str(repo_root()), "pcc", "--backend", "self",
         str(source), "-o", str(executable)],
        cwd=tmp_path, text=True, capture_output=True, timeout=900, env=env,
    )
    assert build.returncode == 0, build.stderr[-4000:]
    run = subprocess.run([str(executable)], text=True, capture_output=True,
                         timeout=120, env={**env, "PCC_GC_BACKEND": "0"})
    assert run.returncode == 0, run.stderr[-2000:]
    assert run.stdout == reference.stdout
