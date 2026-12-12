"""``obj.strftime(fmt)`` calls the receiver's own method.

A one-argument ``strftime`` call used to be lowered by method name alone to
the runtime's current-time formatter. The receiver was evaluated and thrown
away, so ``datetime.date(2000, 1, 2).strftime("%Y")`` printed the current
year, and a user class's ``strftime`` was never called. Python looks the
method up on the receiver's type (Language Reference 6.3.1, attribute
references; 6.3.4, calls).

The receiver's own method needs the formatter that ``datetime.strftime``
uses: ``time.strftime(format, t)`` with an explicit time tuple (Library
Reference, ``time.strftime``; ``datetime`` "strftime() and strptime()
Behavior"). The owned ``time`` module now validates the tuple as CPython's
``gettmarg()``/``checktm()`` do and formats it with C ``strftime``.

``datetime._wrap_strftime(object, format, timetuple)`` also exposed a
parameter named like a builtin type: ``object.utcoffset()`` was resolved on
the builtin ``object`` through libpython, which replaced the whole function
with a fail-closed stub in a no-libpython build.

Formats whose output depends on the platform C library or the local time
zone (``%Z``, ``%z`` on a plain tuple, unknown conversions) stay out of the
comparison.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]

_PROGRAM = '''\
import datetime
import time


def show(label, call):
    try:
        print(label, repr(call()))
    except Exception as error:
        print(label, type(error).__name__, error)


T = (2000, 1, 2, 3, 4, 5, 6, 2, 0)


def time_tuples():
    show("fields", lambda: time.strftime(
        "%Y-%m-%d %H:%M:%S %a %A %b %B %j %w %u %U %W %p %I %e %y %C", T))
    show("iso", lambda: time.strftime("%G %g %V", (2021, 1, 1, 0, 0, 0, 4, 1, 0)))
    show("year 99", lambda: time.strftime("%Y", (99, 1, 1, 0, 0, 0, 0, 1, 0)))
    show("zero fields", lambda: time.strftime("%m %d %j", (2000, 0, 0, 0, 0, 0, 0, 0, 0)))
    show("composite", lambda: time.strftime("%c|%x|%X|%D|%T|%F|%R|%r", T))
    show("escapes", lambda: time.strftime("100%% %n%t", T))
    show("empty", lambda: time.strftime("", T))
    show("utf8", lambda: time.strftime("\\u5e74%Y", T))
    show("long", lambda: len(time.strftime("%Y" * 400, T)))
    show("nul", lambda: time.strftime("a\\0%Y", T))
    show("struct_time", lambda: time.strftime("%Y %j", time.struct_time(T)))
    show("gmtime", lambda: time.strftime("%Y-%m-%d %H:%M", time.gmtime(86400 * 365)))
    show("second 61", lambda: time.strftime("%S", (2000, 1, 1, 0, 0, 61, 0, 1, 0)))
    show("weekday -1", lambda: time.strftime("%a", (2000, 1, 1, 0, 0, 0, -1, 1, 0)))
    show("weekday 9", lambda: time.strftime("%a", (2000, 1, 1, 0, 0, 0, 9, 1, 0)))
    show("dst 5", lambda: time.strftime("%Y", (2000, 1, 1, 0, 0, 0, 0, 1, 5)))


def time_tuple_errors():
    show("month", lambda: time.strftime("%Y", (2000, 13, 1, 0, 0, 0, 0, 1, 0)))
    show("day", lambda: time.strftime("%Y", (2000, 1, 32, 0, 0, 0, 0, 1, 0)))
    show("hour", lambda: time.strftime("%Y", (2000, 1, 1, 24, 0, 0, 0, 1, 0)))
    show("minute", lambda: time.strftime("%Y", (2000, 1, 1, 0, 60, 0, 0, 1, 0)))
    show("second", lambda: time.strftime("%Y", (2000, 1, 1, 0, 0, 62, 0, 1, 0)))
    show("weekday", lambda: time.strftime("%Y", (2000, 1, 1, 0, 0, 0, -3, 1, 0)))
    show("yearday", lambda: time.strftime("%Y", (2000, 1, 1, 0, 0, 0, 0, 367, 0)))
    show("length", lambda: time.strftime("%Y", (2000, 1, 1, 0, 0, 0, 0, 1)))
    show("list", lambda: time.strftime("%Y", [2000, 1, 1, 0, 0, 0, 0, 1, 0]))
    show("float", lambda: time.strftime("%Y", (2000.0, 1, 1, 0, 0, 0, 0, 1, 0)))
    show("int max", lambda: time.strftime("%Y", (2 ** 31, 1, 1, 0, 0, 0, 0, 1, 0)))
    show("year min", lambda: time.strftime("%Y", (-2 ** 31, 1, 1, 0, 0, 0, 0, 1, 0)))
    show("format", lambda: time.strftime(5, T))


class Stamp:
    def __init__(self, label):
        self.label = label

    def strftime(self, fmt):
        return "stamp " + self.label + " " + fmt


order = []


def logged(label, value):
    order.append(label)
    return value


def untyped(value, fmt):
    return value.strftime(fmt)


def receivers():
    day = datetime.date(2000, 1, 2)
    print("date", day.strftime("%Y-%m-%d"))
    print("datetime", datetime.datetime(2000, 1, 2, 3, 4, 5, 6).strftime(
        "%Y-%m-%d %H:%M:%S.%f %a %j"))
    print("date words", datetime.date(1999, 12, 31).strftime("%A %d %B %Y"))
    print("date year 99", datetime.date(99, 3, 4).strftime("%Y|%F|%C|%G"))
    zone = datetime.timezone(datetime.timedelta(hours=5, minutes=30), "IST")
    print("aware", datetime.datetime(2000, 1, 2, tzinfo=zone).strftime("%z|%:z|%Z"))
    print("time of day", datetime.time(13, 5, 9, 7).strftime("%H:%M:%S.%f %p"))
    print("classmethod result", datetime.date.fromordinal(730121).strftime("%Y-%m-%d"))
    parsed = datetime.datetime.fromisoformat("2000-01-02T03:04:05")
    print("parsed", parsed.strftime("%H:%M %j"))
    print("user", Stamp("a").strftime("%Y"))
    print("untyped date", untyped(day, "%d/%m/%Y"))
    print("untyped user", untyped(Stamp("b"), "%d"))
    print("order", logged("receiver", Stamp("c")).strftime(logged("format", "%j")), order)
    today = datetime.date.today()
    print("today", today.strftime("%Y") == str(today.year))
    now = time.strftime("%Y-%m-%d")
    print("now", len(now), now[4], now[7])


time_tuples()
time_tuple_errors()
receivers()
'''


def _run_cpython(path):
    run = subprocess.run(
        [sys.executable, str(path)], capture_output=True, text=True,
        timeout=120, cwd=str(path.parent),
    )
    assert run.returncode == 0, run.stderr
    return run.stdout


def _run_pcc(source, tmp_path):
    binary = tmp_path / (source.stem + ".exe")
    build = subprocess.run(
        [
            sys.executable, "-m", "pcc",
            "--ir-scaffold=on", "--backend", "self",
            str(source), "-o", str(binary),
        ],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        timeout=1800,
    )
    assert build.returncode == 0, build.stdout + build.stderr
    run = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        cwd=str(tmp_path),
    )
    assert run.returncode == 0, run.stdout + run.stderr
    return run.stdout


def _write_program(tmp_path):
    source = tmp_path / "strftime_receivers.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    return source


def test_strftime_receivers_cpython_reference(tmp_path):
    output = _run_cpython(_write_program(tmp_path))
    assert "date 2000-01-02" in output
    assert "user stamp a %Y" in output
    assert "untyped user stamp b %d" in output
    assert "month ValueError month out of range" in output
    assert "order stamp c %j ['receiver', 'format']" in output


@pytest.mark.pcc_gate(probe="self_backend")
def test_strftime_receivers_match_cpython(tmp_path):
    source = _write_program(tmp_path)
    assert _run_pcc(source, tmp_path) == _run_cpython(source)
