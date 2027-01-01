"""What a statement makes only for itself is gone after it: compared operands,
added fields, printed values, a method of ``super()``, a class attribute and the
class that a class method gets.

Each statement runs the same number of times in two processes of its own. One
object that stays per round would show as at least sixteen bytes per round.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

PROGRAM = '''
import sys


class Meter:
    rate = 0.5
    count = 2 ** 70

    def __init__(self):
        self.total: float = 0.0
        self.number = 1000

    def add(self, more):
        self.total += more

    def label(self, i):
        return "m" + str(self.number + i)

    @classmethod
    def bound(cls):
        return cls.label

    @classmethod
    def bump(cls):
        cls.count += 1
        cls.rate *= 1.5 if cls.rate < 100 else 0.01
        return cls.count

    @classmethod
    def read(cls, value):
        return cls(), value / 2


class Louder(Meter):
    def label(self, i):
        return ("loud", super().label(i))


class Money:
    def __init__(self, amount):
        self.amount = amount

    def __eq__(self, other):
        return self.amount == other

    def __lt__(self, other):
        return self.amount < other

    __hash__ = None


class Refused:
    def __eq__(self, other):
        raise ValueError("no")

    __hash__ = None


def fresh(value):
    return value + 0 if type(value) in (float, int) else Money(value.amount)


def equal(a, b, i, out):
    half = i + 0.5
    return [1.0 if fresh(half) == 1.5 else 0.1, fresh(half) != 3, fresh(a) == 1.5, fresh(half) == fresh(a)]


def ordered(a, b, i, out):
    half = i + 0.5
    if fresh(half) < 3 or 100 > fresh(half):
        return 1
    return [1.0 if fresh(a) < 1.5 else 0.1, fresh(half) < fresh(half)]


def refused(a, b, i, out):
    try:
        return fresh(i + 0.5) == Refused()
    except ValueError:
        return False


def added(a, b, i, out):
    b.add(i + 0.25)


def printed(a, b, i, out):
    print(*(i, 2), "n" + str(i) if i >= 0 else a, file=out)


def inherited(a, b, i, out):
    return b.label(i)


def of_class(a, b, i, out):
    Meter.rate = Meter.rate + 0.5
    return Meter.rate, Meter.__name__[0], Meter.__name__.lower(), Meter.bound(), Meter.bump()


def by_class(a, b, i, out):
    half = i + 0.5
    try:
        return [b.read(half + 1), b.read(b.read(half + 2)[1] + 1), b.read(str(half) + "s")]
    except TypeError:
        return b.read(half + 3)


def by_name(a, b, i, out):
    half = i + 0.5
    b.add(more=half * 1e-9)
    try:
        return [b.read(value=half + 1), b.read(value=b.read(value=half + 2)[1] + 1), b.label(i=i + 1), b.read(value=str(half) + "s")]
    except TypeError:
        return b.read(value=half + 3)


class Out:
    def write(self, text):
        return len(text)

    def flush(self):
        pass


which, rounds = sys.argv[1], int(sys.argv[2])
statement = {"equal": equal, "ordered": ordered, "refused": refused, "added": added, "printed": printed, "inherited": inherited, "of_class": of_class, "by_class": by_class, "by_name": by_name}[which]
money, meter, out = Money(5), Louder(), Out()
for i in range(rounds):
    statement(money, meter, i, out)
print(which, "ran")
'''
STATEMENTS = ("equal", "ordered", "refused", "added", "printed", "inherited", "of_class", "by_class", "by_name")


def _peak(binary, statement, rounds):
    process = subprocess.Popen([str(binary), statement, str(rounds)], stdout=subprocess.PIPE, text=True)
    said = process.stdout.read()
    _, status, usage = os.wait4(process.pid, 0)
    process.stdout.close()
    process.returncode = os.waitstatus_to_exitcode(status)
    assert (process.returncode, said) == (0, f"{statement} ran\n")
    return usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)


@pytest.mark.integration
@pytest.mark.skipif(sys.platform == "win32", reason="the peak of one child process comes from wait4")
def test_a_statement_keeps_nothing(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, binary = tmp_path / "statements.py", tmp_path / "statements"
    source.write_text(PROGRAM, encoding="utf-8")
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    few, many = 20_000, 220_000
    grown = {name: (_peak(binary, name, many) - _peak(binary, name, few)) / (many - few) for name in STATEMENTS}
    assert {name: bytes_kept for name, bytes_kept in grown.items() if bytes_kept >= 8} == {}
