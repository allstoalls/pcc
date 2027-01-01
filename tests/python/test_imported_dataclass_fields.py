"""A dataclass of another module takes the field values that its own module gives it."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

RECORDS = '''
from dataclasses import dataclass, field


@dataclass
class Plain:
    name: str
    flag: bool
    size: float
    count: int = 3
    on: bool = True
    rate: float = 0.5


@dataclass(frozen=True)
class Frozen:
    flag: bool = False
    rate: float = 1.5
    late: bool = field(default=True, kw_only=True)


@dataclass
class Child(Plain):
    more: bool = False


def here():
    return Plain("here", True, 2.5), Frozen(True, 2.5, late=False), Child("c", False, 1.0, more=True)
'''

MAIN = '''
from dataclasses import dataclass, replace
import records
from records import Child, Frozen, Plain


@dataclass
class Mine(Plain):
    last: float = 9.5
    sure: bool = True


def show(*values):
    for value in values:
        print(value)


def main():
    show(*records.here())
    a = Plain("a", True, 1.25)
    b = Plain("b", False, 2, 4, False, 7)
    print(a.flag, a.size, a.on, a.rate, b.flag, b.size, b.count, b.on, b.rate)
    print(a.flag is True, b.on is False, type(b.size).__name__, type(b.rate).__name__)
    f = Frozen(True, late=False)
    print(f.flag, f.rate, f.late, f == Frozen(True, 1.5, late=False), f == Frozen())
    show(Child("c", True, 0.25, more=True), Child("d", None, None, None), Mine("m", True, 0.5), Mine("n", False, 1.5, sure=False))
    show(records.Plain("q", 1, "text", on="yes"), replace(a, flag=False, rate=8.5), replace(f, flag=None))
    for flag in (True, False, None, 0, "x"):
        for made in (Plain("p", flag, flag), Frozen(flag, flag, late=flag), Child("p", flag, flag, more=flag)):
            print(made)


main()
'''


def test_bool_and_float_fields_of_an_imported_dataclass(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, MAIN, records=RECORDS)
