"""A function binds the name of a local class in several statements.

The class of the other branch, a second class of the same name and an
assignment all bind one local. The second class is hoisted under a name of its
own, and every read after it went to that one: the first branch then raised
UnboundLocalError for ``Local_nest1``.
"""
from __future__ import annotations

import subprocess
import sys

import pytest

_PROGRAM = '''
def branches(k):
    if k:
        class Local:
            a = 1

            def get(self):
                return self.a
    else:
        class Local:
            a = 2

            def get(self):
                return self.a + 10
    return Local().get(), Local.a, Local.__name__, Local.__qualname__


def again():
    class Local:
        def get(self):
            return "first"
    first = Local
    one = Local()

    class Local:
        def get(self):
            return "second"
    return one.get(), Local().get(), first().get(), first is Local, isinstance(one, Local)


def loop():
    out = []
    for i in range(3):
        if i % 2:
            class Item:
                kind = "odd"

                def __init__(self, n):
                    self.n = n
        else:
            class Item:
                kind = "even"

                def __init__(self, n):
                    self.n = -n
        out.append((Item(i).n, Item.kind))
    return out


def derived(k):
    if k:
        class Base:
            def who(self):
                return "yes"
    else:
        class Base:
            def who(self):
                return "no"

    class Derived(Base):
        def who(self):
            return "derived " + super().who()
    return Derived().who(), [c.__name__ for c in Derived.__mro__]


def value_or_class(k):
    if k:
        class Local:
            def get(self):
                return 5
    else:
        Local = dict
    return Local().get("a", 7) if not k else Local().get()


def tried():
    try:
        class E(ValueError):
            code = 1
        raise E("one")
    except ValueError as e:
        got = type(e).__name__, e.code

    class E(KeyError):
        code = 2
    try:
        raise E("two")
    except E as e:
        return got, e.code, E.__mro__[1].__name__


def show(call):
    try:
        print(call())
    except Exception as e:
        print(type(e).__name__, e)


show(lambda: branches(1))
show(lambda: branches(0))
show(again)
show(loop)
show(lambda: derived(1))
show(lambda: derived(0))
show(lambda: value_or_class(1))
show(lambda: value_or_class(0))
show(tried)
'''


@pytest.mark.integration
def test_a_read_takes_the_class_statement_that_ran_last(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "rebound_classes.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0 and "Error" not in expected.stdout.replace("KeyError", ""), expected
    output = tmp_path / "rebound_classes"
    python_program_compiler(str(source), str(output), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(output)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stderr) == (0, "")
    assert ran.stdout == expected.stdout
