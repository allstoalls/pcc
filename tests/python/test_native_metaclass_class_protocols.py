"""len/subscript/membership/truth on a class use its metaclass's methods.

CPython resolves ``len(cls)``, ``cls[key]``, ``key in cls`` and ``bool(cls)``
on ``type(cls)``, which is how enum classes support ``len(Color)``,
``Color["RED"]`` and ``Color.RED in Color``. Natively ``len(cls)`` returned 0,
``cls[key]`` raised "'type' object is not subscriptable" and ``key in cls``
answered False without consulting the metaclass.

isinstance and issubclass ask the metaclass too: ``type(cls).__instancecheck__``
and ``__subclasscheck__`` decide, after the exact-type test, and a hook falls
back on type's own methods (``super().__instancecheck__(x)``,
``type.__subclasscheck__(cls, sub)``), which check without asking a hook again.
Natively only an instance used as classinfo was asked; a metaclass's hooks never
ran, and type had neither method, so a cooperative hook raised AttributeError
and ``type.__subclasscheck__``/``int.__instancecheck__`` became fail-closed
stubs.
"""
from __future__ import annotations

import os
import subprocess
import sys


PROGRAM = """
class Registry(type):
    def __len__(cls):
        return len(cls.entries)

    def __getitem__(cls, key):
        return cls.entries[key]

    def __contains__(cls, key):
        return key in cls.entries

    def __iter__(cls):
        return iter(sorted(cls.entries))


class Empty(type):
    def __bool__(cls):
        return False


class Codes(metaclass=Registry):
    entries = {"a": 1, "b": 2, "c": 3}


class Nothing(metaclass=Empty):
    pass


class Plain:
    pass


def attempt(label, fn):
    try:
        print(label, fn())
    except Exception as exc:
        print(label, type(exc).__name__)


def main():
    attempt("len", lambda: len(Codes))
    attempt("item", lambda: Codes["b"])
    attempt("missing", lambda: Codes["z"])
    attempt("in", lambda: "c" in Codes)
    attempt("not in", lambda: "z" in Codes)
    attempt("iter", lambda: list(Codes))
    attempt("bool", lambda: bool(Codes))
    attempt("falsy", lambda: bool(Nothing))
    attempt("plain bool", lambda: bool(Plain))
    attempt("plain item", lambda: Plain[0])


main()
"""

EXPECTED = (
    "len 3\n"
    "item 2\n"
    "missing KeyError\n"
    "in True\n"
    "not in False\n"
    "iter ['a', 'b', 'c']\n"
    "bool True\n"
    "falsy False\n"
    "plain bool True\n"
    "plain item TypeError\n"
)


def test_class_protocols_dispatch_to_the_metaclass(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "metaclass_protocols.py"
    exe = tmp_path / "metaclass_protocols.out"
    src.write_text(PROGRAM)
    ref = subprocess.run(
        [sys.executable, str(src)], capture_output=True, text=True, timeout=60,
    )
    assert ref.returncode == 0, ref.stderr
    assert ref.stdout == EXPECTED
    compile_python(
        str(src),
        str(exe),
        ir_scaffold_mode="on",
    )
    for backend in (0,):
        native = subprocess.run(
            [str(exe)], capture_output=True, text=True, timeout=60,
            env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
        )
        assert native.returncode == 0, f"GC{backend}: {native.stderr}"
        assert native.stdout == EXPECTED, f"GC{backend}"


HOOK_PROGRAM = """
def check(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, "EXC", type(error).__name__, error)


class Meta(type):
    calls = []

    def __instancecheck__(cls, inst):
        Meta.calls.append(("inst", cls.__name__))
        return inst == 5

    def __subclasscheck__(cls, sub):
        Meta.calls.append(("sub", cls.__name__))
        return sub is int

    def hello(cls):
        return "hello " + cls.__name__


class A(metaclass=Meta):
    pass


class B(A):
    pass


class Plain:
    pass


check("type", lambda: (type(A).__name__, type(B).__name__, type(A) is Meta))
check("meta-method", lambda: (A.hello(), B.hello(), hasattr(A, "hello"), hasattr(A(), "hello")))
check("isinstance", lambda: (isinstance(5, A), isinstance(6, A), isinstance(A(), A), isinstance(B(), A)))
check("exact-skip", lambda: (Meta.calls.clear(), isinstance(A(), A), list(Meta.calls))[1:])
check("issubclass", lambda: (issubclass(int, A), issubclass(str, A), issubclass(B, A), issubclass(A, A)))
check("tuple", lambda: (isinstance(5, (str, A)), issubclass(int, (str, A)), isinstance("x", (Plain, A))))
check("calls", lambda: (Meta.calls.clear(), isinstance(5, B), issubclass(bool, B), list(Meta.calls))[1:])
check("plain", lambda: (isinstance(Plain(), Plain), issubclass(Plain, object), isinstance(A, Meta), isinstance(A, type), issubclass(Meta, type)))


def f(x):
    return isinstance(x, A), issubclass(type(x), A)


check("in-function", lambda: (f(5), f("x")))


class Super(type):
    def __instancecheck__(cls, inst):
        return inst == "s" or super().__instancecheck__(inst)

    def __subclasscheck__(cls, sub):
        return sub is str or type.__subclasscheck__(cls, sub)


class S(metaclass=Super):
    pass


class T(S):
    pass


check("super", lambda: (isinstance("s", S), isinstance(T(), S), isinstance(5, S)))
check("type-call", lambda: (issubclass(str, S), issubclass(T, S), issubclass(int, S)))
check("hook-arg", lambda: issubclass(5, A))
check("type-dunders", lambda: (type.__instancecheck__(int, 5), type.__subclasscheck__(int, bool), type.__instancecheck__(S, T())))


class Always(type):
    def __instancecheck__(cls, inst):
        return True


class Yes(metaclass=Always):
    pass


check("direct", lambda: (type.__instancecheck__(int, 5), type.__subclasscheck__(int, bool), type.__instancecheck__(Yes, 5), type.__subclasscheck__(Yes, int)))


def attrs():
    return callable(type.__instancecheck__), hasattr(int, "__instancecheck__"), hasattr(Always, "__subclasscheck__")


check("attr", attrs)
check("bound", lambda: (int.__instancecheck__(5), int.__subclasscheck__(bool), Yes.__instancecheck__(5), Yes.__subclasscheck__(int)))
check("meta-attr", lambda: (Always.__subclasscheck__(Yes, int), Always.__instancecheck__(Yes, 7)))
check("bad-recv", lambda: type.__instancecheck__(5, 5))
check("arity", lambda: type.__instancecheck__(int))
check("kw", lambda: type.__instancecheck__(int, 5, x=1))
check("arg1", lambda: type.__subclasscheck__(int, 5))


def g(cls, x):
    return type.__instancecheck__(cls, x), type.__subclasscheck__(cls, type(x))


check("type-in-function", lambda: (g(int, 5), g(Yes, 5), g(str, 5)))
"""

HOOK_EXPECTED = (
    "type ('Meta', 'Meta', True)\n"
    "meta-method ('hello A', 'hello B', True, False)\n"
    'isinstance (True, False, True, False)\n'
    'exact-skip (True, [])\n'
    'issubclass (True, False, False, False)\n'
    'tuple (True, True, False)\n'
    "calls (True, False, [('inst', 'B'), ('sub', 'B')])\n"
    'plain (True, True, True, True, True)\n'
    'in-function ((True, True), (False, False))\n'
    'super (True, True, False)\n'
    'type-call (True, True, False)\n'
    'hook-arg False\n'
    'type-dunders (True, True, True)\n'
    'direct (True, True, False, False)\n'
    'attr (True, True, True)\n'
    'bound (True, True, True, False)\n'
    'meta-attr (False, True)\n'
    "bad-recv EXC TypeError descriptor '__instancecheck__' for 'type' objects doesn't apply to a 'int' object\n"
    'arity EXC TypeError type.__instancecheck__() takes exactly one argument (0 given)\n'
    'kw EXC TypeError type.__instancecheck__() takes no keyword arguments\n'
    'arg1 EXC TypeError issubclass() arg 1 must be a class\n'
    'type-in-function ((True, True), (False, False), (False, False))\n'
)


def test_isinstance_and_issubclass_ask_the_metaclass(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    src = tmp_path / "metaclass_hooks.py"
    exe = tmp_path / "metaclass_hooks.out"
    src.write_text(HOOK_PROGRAM)
    ref = subprocess.run(
        [sys.executable, str(src)], capture_output=True, text=True, timeout=60,
    )
    assert ref.returncode == 0, ref.stderr
    assert ref.stdout == HOOK_EXPECTED
    compile_python(str(src), str(exe), ir_scaffold_mode="on")
    native = subprocess.run([str(exe)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    assert native.stdout == HOOK_EXPECTED
