"""A str that no memory is left for raises MemoryError.

The runtime's allocation of a str gave NULL without an exception, and then the
operation raised ``RuntimeError: ... returned NULL without an exception``.
"""
from __future__ import annotations

from tests.python.cpython_comparison import run_both

PROGRAM = '''
def shown(f, *values):
    try:
        return repr(f(*values))[:40]
    except (MemoryError, OverflowError) as error:
        return type(error).__name__
def times(a, b): return a * b
def grown(a, b):
    a *= b
    return a
for text in ("s", "ab", "\\u00e9", b"s", b"ab", [1], (1, 2), bytearray(b"x")):
    for n in (1 << 60, 1 << 61, 1 << 62, (1 << 63) - 1, 1 << 63, -(1 << 63), -(1 << 70)):
        for f in (times, grown):
            print(type(text).__name__, len(text), n, shown(f, text, n), shown(f, n, text), flush=True)
for n in (1 << 60, 1 << 62):
    for name in ("ljust", "rjust", "center", "zfill"):
        print(name, n, shown(getattr("a", name), n), flush=True)
    print(shown(times, "", n), shown(times, "s", 3))
'''


def test_a_text_without_memory_raises_as_in_cpython(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, PROGRAM)


PADDED = '''
class S(str): pass
texts = ["", "a", "ab", "+", "-", "+7", "-12", "\\u00e9", "-\\u00e9", "\\u4e2d\\u6587", "\\U0001f600x", " +1", S("-5"), S("")]
for text in texts:
    for width in (-3, 0, 1, 2, 3, 4, 7, 8, 40):
        print(ascii(text), width, ascii(text.zfill(width)), len(text.zfill(width)))
        for fill in (" ", "*", "\\u00e9", "\\u4e2d", "\\U0001f600"):
            rows = [text.ljust(width, fill), text.rjust(width, fill), text.center(width, fill)]
            print([ascii(row) for row in rows], [len(row) for row in rows], [row.encode() for row in rows][2], [hash(row) == hash(str(row)) for row in rows])
        print(ascii(text.ljust(width)), ascii(text.rjust(width)), ascii(text.center(width)), text.center(width)[1:3] == text.center(width)[1:][:2])
for bad in ("", "ab", b"x", 3, None):
    for name in ("ljust", "rjust", "center"):
        try: print(getattr("a", name)(5, bad))
        except TypeError as error: print(name, error)
'''


def test_a_padded_text_is_the_one_of_cpython(tmp_path, pcc_runtime_archive):
    run_both(tmp_path, pcc_runtime_archive, PADDED)
