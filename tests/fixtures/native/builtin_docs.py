# Docstrings and signatures of the built-in types, functions and methods.
VALUES = (5, 2 ** 70, 2.5, "x", b"x", [1], (1,), {1: 2}, {1}, None, True, 1j, range(3), len, ValueError("x"),
          slice(1), frozenset(), iter([1]), bytearray(), memoryview(b"x"), (one for one in ()), Ellipsis,
          NotImplemented, zip(), enumerate(()), reversed([]), map(str, ()), filter(None, ()), object())
for value in VALUES:
    print(type(value).__name__, repr(value.__doc__), type(value).__doc__ == value.__doc__,
          type(value).__text_signature__)
for one in (BaseException, Exception, KeyError, OSError, StopIteration, UnicodeDecodeError, ExceptionGroup,
            KeyboardInterrupt, DeprecationWarning, ModuleNotFoundError, object, classmethod, staticmethod, super):
    print(one.__name__, repr(one.__doc__), "__doc__" in vars(one), vars(one)["__doc__"] == one.__doc__)
print(repr(type.__doc__), repr(property.__doc__), type.__text_signature__, property.__text_signature__)
for function in (len, abs, print, sorted, isinstance, getattr, open, sum, max, ord, hash, iter, vars, compile):
    print(function.__name__, repr(function.__doc__), function.__text_signature__)
for method in (list.append, [].append, str.join, "".join, dict.get, {}.get, int.bit_length, (5).bit_length,
               float.hex, bytes.fromhex, dict.fromkeys, str.maketrans, set.add, tuple.index, list.sort,
               str.__add__, "x".__add__, int.__add__, list.__len__, dict.__getitem__, bytes.split, bytearray.extend):
    print(method.__name__, repr(method.__doc__), method.__text_signature__)


class Documented:
    "doc"


class Bare:
    pass


class Number(int):
    pass


class Failure(ValueError):
    pass


class Named(ValueError):
    "named"


print(Documented().__doc__, Bare().__doc__, Bare.__doc__, Number(3).__doc__, Failure.__doc__, Failure("x").__doc__,
      Named("x").__doc__, hasattr(2.0, "__doc__"), getattr(5, "__doc__", None) == int.__doc__)
