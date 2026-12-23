"""types.CodeType: calls, isinstance and replace()."""
import types


def f(a, b=1, *, c):
    return a


code = types.CodeType(2, 0, 1, 3, 4, 3, b"xy", (None,), ("n",), ("a", "b", "c"), "file.pyx", "g", "K.g", 12, b"\0", b"", (), ())
print(type(code).__name__, isinstance(code, types.CodeType), isinstance(f.__code__, types.CodeType), isinstance(3, types.CodeType))
print(code.co_argcount, code.co_posonlyargcount, code.co_kwonlyargcount, code.co_nlocals, code.co_flags, code.co_varnames,
      code.co_filename, code.co_name, code.co_qualname, code.co_firstlineno, code.co_consts, code.co_freevars)
other = code.replace(co_firstlineno=30, co_name="h")
print(other.co_name, other.co_firstlineno, other.co_filename, code.co_name, type(other) is types.CodeType)
g = f.__code__.replace(co_name="z")
print(g.co_name, g.co_argcount, g.co_varnames, f.__code__.co_name)
kind = types.CodeType
print(isinstance(code, kind), isinstance("a", kind), kind is type(f.__code__), kind.__name__)
try:
    code.replace(co_bad=1)
except TypeError as error:
    print(error)
try:
    types.CodeType(2, 0, 1, 3, 4, 3, "xy", (None,), ("n",), ("a", "b", "c"), "file.pyx", "g", "K.g", 12, b"\0", b"")
except TypeError as error:
    print(error)
try:
    types.CodeType(2, 0, -1, 3, 4, 3, b"xy", (None,), ("n",), ("a", "b", "c"), "file.pyx", "g", "K.g", 12, b"\0", b"")
except ValueError as error:
    print(error)
