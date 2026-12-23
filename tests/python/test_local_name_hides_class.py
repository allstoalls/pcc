"""A parameter or local variable with the name of a class is an ordinary value, against CPython."""
import os
import subprocess
import sys

import pytest


PROGRAM = '''\
def show(label, call):
    try:
        print(label, call())
    except Exception as e:
        print(label, type(e).__name__, e)


class time:
    kind = "class"
    count = 0

    def __init__(self, zone=None):
        self.zone = zone
        self.count = 5

    @property
    def tag(self):
        return ("tag", self.zone)

    def name(self):
        return ("name", self.zone)

    @classmethod
    def make(cls):
        return cls.__name__

    @staticmethod
    def plain():
        return "plain"

    def __enter__(self):
        return ("enter", self.zone)

    def __exit__(self, *args):
        return False


class other:
    def __init__(self, zone=None):
        self.zone = zone

    tag = "other tag"
    kind = "other kind"

    def name(self):
        return "other name"

    def make(self):
        return "other make"

    def plain(self):
        return "other plain"


class problem(ValueError):
    pass


def attributes(time):
    return time.tag, time.kind, time.zone


def methods(time):
    return time.name(), time.make(), time.plain()


def bound(time):
    first, second, third = time.name, time.make, time.plain
    return first(), second(), third()


def store(time):
    time.kind = "changed"
    time.count = 9
    return time.kind, time.count


def delete(time):
    del time.zone
    return hasattr(time, "zone")


def call(time):
    return time(3)


def local(value):
    time = value
    return time.tag, time.name()


def loop(values):
    return [time.tag for time in values], [time.name() for time in values]


def loop_statement(values):
    found = []
    for time in values:
        found.append(time.tag)
        found.append(time.name())
    return found


def nested(time):
    def inner():
        return time.tag, time.name()
    return inner()


def anonymous(value):
    return (lambda time: (time.tag, time.name(), time.kind))(value)


def manager(time):
    with time as entered:
        return entered


def catch(problem):
    try:
        raise KeyError("k")
    except problem as e:
        return type(e).__name__


def check(value, time):
    return isinstance(value, time)


def local_class(flag):
    class time:
        kind = "local"

        def name(self):
            return "local name"
    if flag:
        time = other
    return time.kind, time().name()


class Holder:
    @classmethod
    def combine(cls, time, zone=True):
        if zone is True:
            zone = time.tag
        return zone, time.name()

    def method(self, time):
        return time.tag, time.name(), time.make()


for item in (time("z"), other("o")):
    show("attributes", lambda: attributes(item))
    show("methods", lambda: methods(item))
    show("bound", lambda: bound(item))
    show("local", lambda: local(item))
    show("loop", lambda: loop([item]))
    show("statement", lambda: loop_statement([item]))
    show("nested", lambda: nested(item))
    show("anonymous", lambda: anonymous(item))
    show("combine", lambda: Holder.combine(item))
    show("method", lambda: Holder().method(item))
    show("manager", lambda: manager(item))
    show("store", lambda: store(item))
    show("delete", lambda: delete(item))
show("call", lambda: call(lambda x: ("called", x)))
show("call", lambda: call(other).zone)
show("catch", lambda: catch(KeyError))
show("catch", lambda: catch(ValueError))
show("check", lambda: check(3, int))
show("check", lambda: check(3, str))
show("local class", lambda: local_class(False))
show("local class", lambda: local_class(True))
print(time.kind, time.count, other.kind, time.make(), time.plain())
'''


@pytest.mark.integration
def test_results_match_cpython(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "main.py"
    main.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
