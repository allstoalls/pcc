"""The closed-world range proof that admits typed-int loops to raw i64.

A function this proof approves runs with unchecked machine arithmetic, so an
approval whose interval is too small silently wraps where Python would grow.
"""

from __future__ import annotations

import textwrap

import pytest

from pcc.frontends.python import py_parse
from pcc.frontends.python.codegen.typed_int_bounded_proof import (
    compute_bounded_int_abi_function_names,
)
from pcc.frontends.python.py_lift import lift_module


def _approved(source: str) -> list[str]:
    text = textwrap.dedent(source)
    module = lift_module(py_parse.parse(text, filename="case.py"), "case.py", "case")
    return compute_bounded_int_abi_function_names(module)


_K = 4_000_000_000_000_000_000


@pytest.mark.parametrize(
    "source",
    (
        """
        def bench(n: int) -> int:
            acc: int = 0
            i: int = 0
            while i < n:
                acc = acc + (i % 7) + (i // 13)
                i = i + 1
            return acc

        print(bench(10000))
        """,
        f"""
        def bench(n: int) -> int:
            s: int = 0
            i: int = 0
            while i < n:
                s = s + i * {_K}
                i = i + 1
            return s

        print(bench(2))
        """,
        """
        def sum_ints(xs: list[int]) -> int:
            s: int = 0
            for x in xs:
                s = s + x
            return s

        print(sum_ints([1, 2, 3, 4]))
        """,
    ),
    ids=("mod_and_floordiv", "increment_last", "literal_list"),
)
def test_bounded_accumulator_loops_are_approved(source):
    assert _approved(source) != []


@pytest.mark.parametrize(
    ("source", "python_result"),
    (
        # The increment runs first, so the accumulator reads i up to n, not
        # n - 1: 0 + 1*K + 2*K exceeds i64.
        (
            f"""
            def bench(n: int) -> int:
                s: int = 0
                i: int = 0
                while i < n:
                    i = i + 1
                    s = s + i * {_K}
                return s

            print(bench(2))
            """,
            3 * _K,
        ),
        # The delta reads the accumulator, which triples every turn.
        (
            """
            def bench(n: int) -> int:
                s: int = 1
                i: int = 0
                while i < n:
                    s = s + s * 2
                    i = i + 1
                return s

            print(bench(50))
            """,
            3 ** 50,
        ),
        # The loop's bound is the accumulator, so the turn count is not the
        # bound's entry value.
        (
            """
            def bench(n: int) -> int:
                s: int = 5
                i: int = 0
                while i < s:
                    s = s + 1
                    i = i + 1
                return s

            print(bench(1))
            """,
            None,
        ),
    ),
    ids=("increment_first", "delta_reads_accumulator", "bound_is_accumulator"),
)
def test_loops_outside_their_entry_interval_keep_arbitrary_precision(
    source,
    python_result,
):
    assert _approved(source) == []
    if python_result is not None:
        assert python_result >= 1 << 63


def test_a_list_has_the_interval_of_its_own_elements():
    # The loop runs over ys, whose sum is no i64, and not over the [1] that
    # the parameter xs got.
    assert _approved(
        """
        def added(xs: list[int], ys: list[int]) -> int:
            xs = ys
            total: int = 0
            for x in xs:
                total = total + x
            return total

        print(added([1], [9000000000000000000, 9000000000000000000]))
        """
    ) == []


def test_the_target_of_a_loop_has_no_value_before_it():
    # Python raises UnboundLocalError for an empty list.
    assert _approved(
        """
        def last(xs: list[int]) -> int:
            for x in xs:
                x = x + 1
            return x

        print(last([]))
        """
    ) == []


_ONLY_TWO = """
def bench(n: int) -> int:
    s: int = 0
    i: int = 0
    while i < n:
        s = s + 4000000000000000000
        i = i + 1
    return s

print(bench(2))
"""


@pytest.mark.parametrize(
    "rest",
    (
        "if True:\n    def more(k: int) -> int:\n        return bench(k)\n\nprint(more(5))\n",
        "def more(k: int) -> int:\n    return bench(k)\n\ndef more(k: int) -> int:\n    return bench(k)\n\nprint(more(5))\n",
        "print(globals()['bench'](5))\n",
        "print(eval('bench(5)'))\n",
        "import sys\nprint(sys.modules['__main__'].bench(5))\n",
        "import sys\nprint(sys._getframe().f_globals['bench'](5))\n",
        "from sys import modules as all_of_them\nprint(all_of_them['__main__'].bench(5))\n",
        "import __main__ as here\nprint(here.bench(5))\n",
        "import timeit\nprint(timeit.timeit('bench(5)', 'from __main__ import bench', number=1))\n",
        "class bench:\n    pass\n",
        "from other import bench\n",
        "try:\n    pass\nexcept ValueError as bench:\n    pass\n",
    ),
    ids=(
        "def_under_if", "two_defs_of_a_caller", "globals", "eval", "sys_modules", "frame", "modules_by_another_name",
        "main_module", "timeit", "class_of_the_name", "import_of_the_name", "error_of_the_name",
    ),
)
def test_every_call_of_the_function_is_seen(rest):
    assert _approved(_ONLY_TWO) == ["bench"]
    assert _approved(_ONLY_TWO + rest) == []
