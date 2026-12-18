"""``SyntaxError``'s members and text against CPython's.

Python Library Reference, ``SyntaxError``: the details tuple gives filename,
lineno, offset, text, end_lineno and end_offset, and str() of the exception is
its message with the file's base name and the line. IndentationError, TabError
and user subclasses have the same members; other exceptions have none.
"""
from __future__ import annotations

import subprocess
import sys

_PROGRAM = '''
def show(e):
    print(type(e).__name__, str(e), repr(e), e.args)
    print([e.msg, e.filename, e.lineno, e.offset, e.text, e.end_lineno, e.end_offset,
           e.print_file_and_line])


show(SyntaxError())
show(SyntaxError("bad"))
show(SyntaxError("bad", ("/a/b/c.py", 3, 4, "x = (\\n")))
show(SyntaxError("bad", ("/a/b/c.py", 3, 4, "x = (\\n", 5, 6)))
show(SyntaxError("bad", (None, 3, 4, None)))
show(SyntaxError("bad", ("f", None, None, None)))
show(IndentationError("indent", ("f.py", 1, 1, "", 1, 2)))
show(TabError("tab", ("f.py", 1, 1, "")))
show(SyntaxError("a", "bc", "d"))
e = SyntaxError("bad", ("/a/b/c.py", 3, 4, "x"))
e.msg = "worse"
e.lineno = 9
e.filename = "z/q.py"
show(e)
e.filename = None
show(e)
del e.lineno
show(e)


class Parse(SyntaxError):
    def __init__(self, text, where):
        super().__init__(text, (where, 7, 1, "t"))
        self.extra = where


p = Parse("own", "dir/m.py")
show(p)
print(p.extra)
try:
    raise p
except SyntaxError as q:
    print(q.msg, q.lineno, isinstance(q, Exception))


class Other(Exception):
    pass


q = Other("m")
q.msg = "attribute"
q.lineno = 3
q.filename = "f"
print(str(q), q.msg, q.lineno, q.filename, hasattr(q, "text"), hasattr(ValueError(), "lineno"))
try:
    SyntaxError("a", name=1)
except TypeError as t:
    print(t)
'''


def test_syntax_error_members_and_text(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "syntax_error.py"
    binary = tmp_path / "syntax_error.out"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, (native.stdout, native.stderr)
    assert native.stdout == expected.stdout
