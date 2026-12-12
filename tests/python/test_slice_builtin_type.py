"""slice is the builtin type every slice is an instance of, as in CPython 3.15.

The name slice is the class itself (so type(s) is slice and the class can
be called as a value), slice.indices normalizes a slice for a length,
slices compare and hash by (start, stop, step) as CPython's slice_hash
does, start, stop and step are read-only, and a call with no, four or
keyword arguments raises CPython's TypeError when it runs. pcc once left
the name unbound (NameError), had no indices method, compared slices by
identity, accepted attribute stores and refused slice() at compile time.
The program must print CPython 3.15's output.
"""

import os
import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python


_PROGRAM = '''def check(label, fn):
    try:
        print(label, fn())
    except Exception as error:
        print(label, "EXC", type(error).__name__, error)


s = slice(1, 10, 3)
check("repr", lambda: repr(s))
check("name", lambda: (slice, slice.__name__, type(s) is slice, isinstance(s, slice)))
check("indices", lambda: (s.indices(5), slice(-3, None, -1).indices(10), slice(None).indices(4), slice(-100, 100).indices(7)))
check("indices-step0", lambda: slice(None, None, 0).indices(4))
check("indices-neglen", lambda: slice(1).indices(-1))
check("indices-badlen", lambda: slice(1).indices("x"))
check("indices-badstart", lambda: slice("a", 2).indices(3))
check("indices-arity", lambda: s.indices())
check("cmp", lambda: (slice(1, 2) == slice(1, 2), slice(1, 2) != slice(1, 3), slice(1, 2) < slice(1, 3), slice(2) > slice(1), slice(1) == 1))
check("hash", lambda: (hash(slice(1, 2)), hash(slice(-5, None, 3)), hash(slice(1, 2)) == hash(slice(1, 2)), hash(slice(1, 2)) == hash((1, 2, None)), len({slice(1, 2), slice(1, 2)})))
check("call-value", lambda: ([slice][0](2, 8), [slice][0](4)))
check("call-value-bad", lambda: [slice][0](1, 2, 3, 4))
check("too-many", lambda: slice(1, 2, 3, 4))
check("kw", lambda: slice(1, stop=2))
check("none-args", lambda: slice())
args = (1, 9, 2)
check("starred", lambda: slice(*args))
check("set-start", lambda: setattr(s, "start", 0))
check("set-other", lambda: setattr(s, "other", 0))
check("del-stop", lambda: delattr(s, "stop"))
check("subscript", lambda: ([0, 1, 2, 3, 4, 5, 6][slice(1, None, 2)], "abcdef"[slice(None, None, -1)]))
'''

_EXPECTED = """repr slice(1, 10, 3)
name (<class 'slice'>, 'slice', True, True)
indices ((1, 5, 3), (7, -1, -1), (0, 4, 1), (0, 7, 1))
indices-step0 EXC ValueError slice step cannot be zero
indices-neglen EXC ValueError length should not be negative
indices-badlen EXC TypeError 'str' object cannot be interpreted as an integer
indices-badstart EXC TypeError slice indices must be integers or None or have an __index__ method
indices-arity EXC TypeError slice.indices() takes exactly one argument (0 given)
cmp (True, True, True, True, False)
hash (-2178470213028018262, 7316048491221025178, True, False, 1)
call-value (slice(2, 8, None), slice(None, 4, None))
call-value-bad EXC TypeError slice expected at most 3 arguments, got 4
too-many EXC TypeError slice expected at most 3 arguments, got 4
kw EXC TypeError slice() takes no keyword arguments
none-args EXC TypeError slice expected at least 1 argument, got 0
starred slice(1, 9, 2)
set-start EXC AttributeError readonly attribute
set-other EXC AttributeError 'slice' object has no attribute 'other' and no __dict__ for setting new attributes
del-stop EXC AttributeError readonly attribute
subscript ([1, 3, 5], 'fedcba')
"""


@pytest.fixture(scope="module")
def slice_program(tmp_path_factory):
    work = tmp_path_factory.mktemp("slice_builtin_type")
    path = work / "slice_builtin_type.py"
    path.write_text(_PROGRAM, encoding="utf-8")
    executable = work / "slice_builtin_type.out"
    compile_python(str(path), str(executable), backend="self",
                   ir_scaffold_mode="on")
    return executable


def test_slice_is_a_builtin_type_with_cpython_members(slice_program):
    run = subprocess.run(
        [str(slice_program)], capture_output=True, text=True, timeout=60,
        env=dict(os.environ, PATH="/nonexistent"),
    )
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout == _EXPECTED
