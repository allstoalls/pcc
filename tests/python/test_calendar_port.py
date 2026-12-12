"""The ``calendar`` port: CPython's date arithmetic without ``global_enum``.

CPython's calendar imports ``enum.global_enum`` and reads ``JANUARY`` or
``MONDAY`` as globals the decorator injects at run time.  pcc lowers IntEnum
classes at compile time, so the compiled CPython module stopped at
``from enum import IntEnum, global_enum`` with ImportError; protobuf's
well_known_types imports calendar for ``timegm``.  A compiled program now
gets the owned port, which must agree with CPython on every value and error.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

MAIN = """\
import calendar
import datetime
from calendar import MONDAY, timegm


def attempt(fn, *args):
    try:
        print(fn(*args))
    except Exception as exc:
        print(type(exc).__name__, exc, isinstance(exc, IndexError))


print(calendar.isleap(1900), calendar.isleap(2000), calendar.isleap(2024))
print(calendar.leapdays(1900, 2025), calendar.leapdays(-400, 400))
print(calendar.JANUARY, calendar.DECEMBER, MONDAY, calendar.SUNDAY)
print(calendar.Month.MARCH + 1, calendar.Day.FRIDAY == calendar.FRIDAY)
print(calendar.weekday(2024, 1, 1), calendar.weekday(1970, 1, 1), calendar.weekday(1, 1, 1))
print(calendar.weekday(-5, 3, 1), calendar.weekday(12000, 3, 1), calendar.weekday(9999, 12, 31))
first, length = calendar.monthrange(2024, 2)
print(first, length, *calendar.monthrange(2023, 2), *calendar.monthrange(2000, 12))
print(timegm((1970, 1, 1, 0, 0, 0)), timegm((2024, 3, 10, 12, 34, 56, 6, 70, 0)))
print(timegm((1969, 12, 31, 23, 59, 59)), timegm((2024, 2, 40, 0, 0, 0)))
moment = datetime.datetime(2021, 6, 15, 8, 30, 15, tzinfo=datetime.timezone.utc)
print(timegm(moment.utctimetuple()))
attempt(calendar.weekday, 2024, 13, 1)
attempt(calendar.weekday, 2024, 2, 30)
attempt(calendar.monthrange, 2024, 0)
attempt(timegm, (0, 1, 1, 0, 0, 0))
attempt(timegm, (2024, 13, 1, 0, 0, 0))
print(calendar.error is ValueError, calendar.mdays[2])
"""

EXPECTED = """\
False True True
31 194
1 12 0 6
4 True
0 3 0
2 2 4
3 29 2 28 4 31
0 1710074096
-1 1710115200
1623745815
ValueError month must be in 1..12, not 13 False
ValueError day 30 must be in range 1..29 for month 2 in year 2024 False
IllegalMonthError bad month number 0; must be 1-12 True
ValueError year must be in 1..9999, not 0 False
ValueError month must be in 1..12, not 13 False
True 28
"""


def test_compiled_calendar_matches_cpython(tmp_path: Path):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "main.py"
    main.write_text(MAIN, encoding="utf-8")
    reference = subprocess.run(
        [sys.executable, str(main)], cwd=tmp_path, capture_output=True, text=True, timeout=60,
    )
    assert reference.returncode == 0, reference.stderr
    assert reference.stdout == EXPECTED
    binary = tmp_path / "main_bin"
    compile_python(str(main), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    run = subprocess.run(
        [str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=60, env=environment,
    )
    assert run.returncode == 0, run.stdout + run.stderr
    assert run.stdout == EXPECTED
