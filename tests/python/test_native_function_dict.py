"""Function attributes expose their actual mutable dictionary."""

import os
import subprocess
import sys

from pcc.frontends.python.pipeline import compile_python


def test_function_dictionary_alias_mutation_and_replacement(tmp_path, pcc_runtime_archive):
    source = tmp_path / "function_dict.py"
    source.write_text('''
import gc
def make():
    def function():
        return 42
    return function
def main():
    function = make()
    attributes = function.__dict__
    print(attributes is function.__dict__, len(attributes))
    attributes["note"] = [1, 2]
    gc.collect()
    print(function.note)
    function.__dict__ = {"flag": True}
    gc.collect()
    print(function.flag, "note" in function.__dict__, attributes["note"])
    try:
        function.__dict__ = 3
    except TypeError:
        print("type error")
    print(function())
main()
''', encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=10)
    assert expected.returncode == 0, expected.stderr
    output = tmp_path / "function_dict"
    compile_python(str(source), str(output), backend="self",
                   runtime_archive=str(pcc_runtime_archive))
    for gc in (0,):
        result = subprocess.run([str(output)], capture_output=True, text=True, timeout=15,
                                env=dict(os.environ, PCC_GC_BACKEND=str(gc)))
        assert result.returncode == 0, f"GC{gc}: {result.stderr}"
        assert result.stdout == expected.stdout, f"GC{gc}: {result.stdout}"


MEMBERS = """
import functools


def deco(f):
    @functools.wraps(f)
    def inner(*a):
        return f(*a)
    return inner


def plain(a, b=2):
    "doc"
    return a


@deco
def wrapped():
    return 1


class C:
    def m(self):
        return 1

    m.tag = 9


def main():
    def local():
        return 0
    for f in (plain, wrapped, C.m, local):
        print(f.__name__, f.__qualname__, f.__module__, f.__doc__, sorted(f.__dict__))
    plain.x = 5
    print(plain.__dict__, vars(plain))
    plain.__qualname__ = "Q"
    plain.__module__ = "M"
    plain.__doc__ = "new"
    print(plain.__qualname__, plain.__module__, plain.__doc__, plain.__defaults__, plain.__dict__)
    plain.__dict__ = {"flag": 1}
    print(plain.__qualname__, plain.__module__, plain.__doc__, plain.__defaults__, plain.flag, plain.__dict__)
    print(hasattr(plain, "x"), repr(plain)[:12], C().m.__dict__, C().m.tag)
    del plain.flag
    print(plain.__dict__, wrapped.__wrapped__.__name__)


main()
"""


def test_function_members_stay_out_of_its_dictionary(tmp_path, pcc_runtime_archive):
    """__module__, __qualname__ and the other members that CPython keeps in
    the function survive a replaced ``__dict__`` and never appear in it."""
    source = tmp_path / "function_members.py"
    source.write_text(MEMBERS, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=10)
    assert expected.returncode == 0, expected.stderr
    output = tmp_path / "function_members"
    compile_python(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=15)
    assert (result.returncode, result.stdout) == (0, expected.stdout), result.stderr
