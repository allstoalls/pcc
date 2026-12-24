"""A class with ``__new__`` and ``__init__`` evaluates its call's operands once."""
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

PROGRAM = '''
count = 0


def step():
    global count
    count += 1
    return count


class Both:
    def __new__(cls, value, *, extra=0):
        global count
        made = super().__new__(cls)
        made.seen = value
        count += 100
        return made

    def __init__(self, value, *, extra=0):
        self.value = value + extra

    @classmethod
    def make(cls):
        return cls(step(), extra=step())

    def again(self):
        return self.__class__(step())


class Child(Both):
    pass


class Other:
    def __new__(cls, value):
        return value

    def __init__(self, value):
        print("never")


class Reads:
    @property
    def item(self):
        return step()


def local(value):
    made = Both(value, extra=2)
    return made.seen, made.value


def show(made):
    print(type(made).__name__, made.seen, made.value, count)


show(Both(step()))
show(Both(count))
show(Both(Reads().item, extra=[step()][0]))
show(Both.make())
show(Child.make())
show(Child(step(), extra=step()).again())
print(Other(step()), local(5), local(1.5), count)
print([Both(step()).value for _ in range(3)], count)
'''


def test_operands_are_evaluated_once(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "program.py"
    source.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / "program"
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, expected.stdout, expected.stderr)
