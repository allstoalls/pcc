"""The predeclared names (https://go.dev/ref/spec#Predeclared_identifiers), and those of the package `unsafe`."""
from __future__ import annotations

from . import types as t
from .objects import Builtin, Constant, Package, TypeName

SCOPE, UNSAFE = {}, {}


class _Basic(TypeName):
    """A predeclared type."""

    def __init__(self, name, type):
        super().__init__(name, None, None, None)
        self._is = type

    def type(self, arguments=()):
        return self._is


class _Predeclared(TypeName):
    """`error` and `comparable`: declared types without a package."""

    def __init__(self, name, underlying):
        super().__init__(name, None, None, None)
        self._is = underlying

    def underlying_of(self, type):
        return self._is


class _Value(Constant):
    def __init__(self, name, type, value):
        super().__init__(name, None, None, None, 0)
        self._type = type, value


for _name in """bool string int int8 int16 int32 int64 uint uint8 uint16 uint32 uint64 uintptr float32 float64
complex64 complex128""".split():
    SCOPE[_name] = _Basic(_name, t.BASIC[_name])
SCOPE["byte"], SCOPE["rune"], SCOPE["any"] = _Basic("byte", t.UINT8), _Basic("rune", t.INT32), _Basic("any", t.ANY)
SCOPE["error"] = _Predeclared("error", t.interface([("Error", None, t.function((), (t.STRING,)))]))
SCOPE["comparable"] = _Predeclared("comparable", t.interface((), None, True))
ERROR = SCOPE["error"].type()
SCOPE["true"], SCOPE["false"] = _Value("true", t.UNTYPED_BOOL, True), _Value("false", t.UNTYPED_BOOL, False)
SCOPE["nil"], SCOPE["iota"] = _Value("nil", t.NIL, None), _Value("iota", t.UNTYPED_INT, None)
for _name in """append cap clear close complex copy delete imag len make max min new panic print println real
recover""".split():
    SCOPE[_name] = Builtin(_name, None, None, None)
UNSAFE["Pointer"] = _Basic("Pointer", t.POINTER)
for _name in "Add Alignof Offsetof Sizeof Slice SliceData String StringData".split():
    UNSAFE[_name] = Builtin(_name, None, None, None)


def unsafe_package(program):
    package = Package("unsafe", program)
    package.name, package.names = "unsafe", dict(UNSAFE)
    return package
