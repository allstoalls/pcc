"""A replaced builtins.__import__."""
import builtins
import sys

real = builtins.__import__
seen = []


def tracing(name, globals=None, locals=None, fromlist=(), level=0):
    seen.append((name, None if globals is None else globals["__name__"], locals is globals, fromlist, level))
    if name == "forbidden" or name == "textwrap":
        raise ImportError("not here: " + name)
    if name == "made_up":
        import types

        module = types.ModuleType(name)
        module.answer = 42
        return module
    return real(name, globals, locals, fromlist, level)


def inside():
    import keyword
    from string import ascii_letters, digits as numbers

    return keyword.iskeyword("if"), len(ascii_letters), numbers


builtins.__import__ = tracing
try:
    import colorsys
    import os.path
    import os.path as other
    from collections import abc, OrderedDict as Ordered
    import made_up
    from made_up import answer

    print(made_up.answer, answer, inside(), other is os.path)
    for name in ("textwrap", "forbidden"):
        try:
            if name == "textwrap":
                import textwrap
            else:
                from forbidden import thing
        except ImportError as error:
            print(type(error).__name__, error)
    print(__import__("keyword").__name__, __import__("os.path").__name__)
finally:
    builtins.__import__ = real
for entry in seen:
    if entry[1] in ("__main__", None):  # the library's own imports differ
        print(entry)
import textwrap

print(textwrap.dedent("  x"))
print(builtins.__import__ is real, real.__name__)
