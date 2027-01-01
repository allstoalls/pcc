"""Functions without a receiver that a statement of a class body defines."""
import pytest

from tests.python.program_comparison import assert_same_as_cpython

PROGRAM = """
import sys


class Countdown:
    __slots__ = "loop", "deadline"

    if sys.platform == "win32":
        @staticmethod
        def _now() -> float:
            return 1.5
    else:
        @staticmethod
        def _now() -> float:
            return 2.5

        @classmethod
        def make(cls, n: int):
            return cls(n)

        def plus(self, n: int = 1) -> float:
            return self.deadline + n

    def __init__(self, timeout=None):
        self.deadline = self._now() + timeout


c = Countdown(3)
print(c.deadline, Countdown._now(), c._now(), Countdown.make(4).deadline, c.plus(), c.plus(5))
print(type(Countdown.__dict__["_now"]), type(Countdown.__dict__["make"]), Countdown.__dict__["_now"].__name__)


class C:
    if True:
        def nothing():
            return "none"

        def many(*args, k=2):
            return len(args), k

        @classmethod
        def kind(cls):
            return cls.__name__

        @staticmethod
        def two(a, b=3):
            return a, b
    for i in range(2):
        def loop(*, x=i):
            return x


c = C()
print(C.nothing(), c.many(1, 2), C.many(1, k=5), C.kind(), c.kind(), C.two(1), c.two(1, 2), C.loop(), C.loop(x=7))
try:
    c.nothing()
except TypeError as error:
    print(error)
"""


@pytest.mark.integration
@pytest.mark.parametrize("python_program_compiler", ("pcc0", "pcc1"), indirect=True)
def test_functions_without_a_receiver(tmp_path, python_program_compiler, pcc_runtime_archive):
    assert_same_as_cpython(tmp_path, {"main.py": PROGRAM}, python_program_compiler, pcc_runtime_archive)
