"""collections.namedtuple replacement and the tuple iteration protocol."""
import subprocess
import sys

import pytest


PROGRAM = r'''
from collections import namedtuple

Point = namedtuple("Point", "x y z", defaults=(None,))
shared = []
p = Point(shared, y=shared)
r = p._replace(z=shared)
print(r is p, r.x is shared, r.y is shared, r.z is shared, p.z is None)
print(Point._make((3, 4, 5))._replace(z=4, x=1))
print(p._replace() is p, p._replace(y=0).y)
empty = namedtuple("Empty", "")()
print(empty._replace() is empty)


class Child(Point):
    pass


c = Child(1, 2, 3)
print(type(c._replace(x=8)) is Child, c._replace(y=3))


def changed(self):
    print("iterate")
    return iter((6, 7, 8))


Child.__iter__ = changed
print(c._replace(y=9).x, c._replace(x=0).z)


class Maker(Point):
    @classmethod
    def _make(cls, values):
        print("make", type(values).__name__)
        return tuple(values)


print(Maker(1, 2, 3)._replace(x=4))
for obj in (p, Maker(1, 2, 3)):
    try:
        obj._replace(wrong=8, y=1)
    except TypeError as error:
        print(str(error))


class Sized(Point):
    def __len__(self):
        print("length")
        return 2


try:
    Sized(1, 2)._replace(y=10)
except TypeError as error:
    print(str(error))
'''


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_live_maker_and_iteration(tmp_path, python_program_compiler, pcc_runtime_archive):
    source, binary = tmp_path / "records.py", tmp_path / "records"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True,
                              check=True, text=True, timeout=20).stdout
    assert expected.count("make map") == 2 and expected.count("iterate") == 2
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (actual.returncode, actual.stderr) == (0, "")
    assert actual.stdout.splitlines() == expected.splitlines()
