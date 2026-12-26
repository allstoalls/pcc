"""``__module__``, ``__qualname__`` and ``__name__`` of functions.

A function has its definition's names until it is given others, and makes them
at their first read.
"""

import subprocess
import sys
import textwrap

PROGRAM = """
    import functools
    import types


    def outer():
        def inner(a=1):
            "doc"
            return a

        class Local:
            def method(self):
                return lambda: self

        return inner, Local().method, Local().method()


    class Text(str):
        pass


    def attempt(work, *args):
        try:
            print(work(*args))
        except Exception as error:
            print(type(error).__name__, error)


    inner, method, function = outer()
    for one in (outer, inner, method, function, outer()[0]):
        print(one.__module__, one.__qualname__, one.__name__, one.__dict__)
        print(one.__qualname__ is one.__qualname__, one.__module__ is one.__module__)
    first, second = outer()[0], outer()[0]
    first.__qualname__ = "renamed"
    first.__module__ = "elsewhere"
    print(first.__qualname__, first.__module__, second.__qualname__, second.__module__, first.__name__)
    first.__qualname__ = Text("text")
    print(type(first.__qualname__).__name__, repr(first).split(" at ")[0])
    for name in ("__name__", "__qualname__"):
        attempt(setattr, first, name, 3)
        attempt(delattr, first, name)
    for name in ("__module__", "__doc__"):
        delattr(second, name)
        print(name, getattr(second, name))
    attempt(inner, 1, 2)
    attempt(first, 1, 2)
    made = types.FunctionType(inner.__code__, globals(), None, (5,))
    print(made.__module__, made.__qualname__, made(), made.__doc__)


    @functools.wraps(inner)
    def wrapper(*args):
        return inner(*args)


    print(wrapper.__qualname__, wrapper.__module__, wrapper.__doc__, wrapper(4))
    """


def test_names_match_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / "names.py", tmp_path / "names.out"
    source.write_text(textwrap.dedent(PROGRAM), encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, "")
