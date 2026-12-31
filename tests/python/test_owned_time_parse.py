"""strptime of the owned C library, POSIX.1-2017 strptime()."""
import ctypes
import platform
import sys
from pathlib import Path

import pytest

from pcc.backend.owned_object_emit import emit_owned_object
from pcc.frontends.python import owned_runtime_build as owned
from pcc.ir.optimization.driver import optimize_ir

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime"
MODULES = ("freestanding_time_calendar", "freestanding_time_format", "freestanding_time_parse")
KEPT = -77  # The value of every member before the call.
NAMES = ("sec", "min", "hour", "mday", "mon", "year", "wday", "yday", "isdst", "gmtoff")
UNAVAILABLE = (None if sys.platform == "darwin" and platform.machine() == "arm64"
               else "owned in-process loader requires Darwin arm64")

# Conversions that POSIX defines, on which the systems agree: format, input.
AGREED = (
    ("%Y-%m-%d", "2024-02-29"), ("%Y-%m-%d", "1970-01-01rest"), ("%Y-%m-%d", "2023-12-31"), ("%Y-%m-%d", "2023/12/31"),
    ("%d %b %Y", "7 mar 2021"), ("%d %B %Y", "07 MARCH 2021"), ("%d %b %Y", "7 May 2021"), ("%d %h %Y", "7 June 2021"),
    ("%A, %d %b %y", "Friday, 01 Jan 69"), ("%a %d", "Thu 9"), ("%a", "Thx"), ("%A", "wednesday"), ("%H:%M:%S", "23:59:60"),
    ("%H:%M", "24:00"), ("%H%M", "0930"), ("%M", "60"), ("%T", "01:02:03"), ("%R", "01:02"), ("%D", "03/04/05"),
    ("%I:%M %p", "12:30 AM"), ("%I:%M %p", "12:30 pm"), ("%I:%M %p", "07:05 PM"), ("%I", "13"),
    ("%r", "11:22:33 PM"), ("%j %Y", "060 2024"), ("%Y %j", "2023 365"), ("%j", "367"), ("%j", "0"), ("%m", "13"), ("%m", "0"),
    ("%d", "32"), ("%e", " 5"), ("%w", "6"), ("%w", "7"), ("%y", "68"), ("%y", "99"), ("%%%Y", "%1999"), ("%%", "x"),
    ("%c", "Tue Nov  5 06:07:08 2013"), ("  %Y \t%m", "2020   6"), ("%Y%n%m%t%d", "2020 \n 6 7"), ("%Ey", "12"), ("%Od", "12"),
    ("", "abc"), ("abc", "abd"), ("abc", "abcd"), ("%", "x"), ("%Y-%m-%dT%H:%M:%S", "2001-02-03T04:05:06Z"),
)
# Extensions, and what the systems do differently: format, input, the consumed length or None, the members.
OWNED = (
    ("%C %y", "19 05", 5, dict(year=5)), ("%C", "21", 2, dict(year=200)), ("%y %C", "44 18", 5, dict(year=-56)),
    ("%I", "12", 2, dict(hour=0)), ("%I", "0", None, {}), ("%H %p", "14 AM", 5, dict(hour=14)), ("%p %I", "PM 3", 4, dict(hour=15)),
    ("%F %z", "2024-03-10 -08:30", 17, dict(year=124, mon=2, mday=10, yday=69, wday=0, gmtoff=-30600)),
    ("%z", "+0530", 5, dict(gmtoff=19800)), ("%z", "Z", 1, dict(gmtoff=0)), ("%z", "+05", 3, dict(gmtoff=18000)),
    ("%z", "+5", None, {}), ("%z", "+1500", None, {}), ("%z", "0500", None, {}), ("%z", "+0560", None, {}),
    ("%Z|%H", "CET |9", None, {}), ("%Z %H", "CET 9", 5, dict(hour=9)),
    ("%Y %U %w", "2024 9 3", 8, dict(year=124, mon=2, mday=6, yday=65, wday=3)),
    ("%Y %W %u", "2024 09 7", 9, dict(year=124, mon=2, mday=3, yday=62, wday=0)),
    ("%Y %W", "2024 1", 6, dict(year=124, mon=0, mday=1, yday=0, wday=1)),
    ("%Y %U %a", "2025 0 Mon", 10, dict(year=124, mon=11, mday=30, yday=364, wday=1)),
    ("%G-W%V-%u", "2020-W53-7", 10, dict(wday=0)), ("%g", "20", 2, {}), ("%k:%M", " 7:08", 5, dict(hour=7, min=8)),
    ("%l%p", " 7PM", 4, dict(hour=19)), ("%Q", "1", None, {}), ("%s", "1", None, {}), ("%E", "1", None, {}), ("%Y", "x", None, {}),
    ("%Y", "12345", 4, dict(year=-666)), ("%Y %m", "2020 02", 7, dict(year=120, mon=1)),
)


class Record(ctypes.Structure):
    _fields_ = [(name, ctypes.c_int) for name in NAMES[:-1]] + [("gmtoff", ctypes.c_long), ("zone", ctypes.c_char_p)]


def parsed(function, form, text):
    record, source = Record(*[KEPT] * 10), ctypes.create_string_buffer(text.encode())
    start = ctypes.addressof(source)
    end = function(start, form.encode(), ctypes.byref(record))
    return None if end is None else (end - start, {name: getattr(record, name) for name in NAMES if getattr(record, name) != KEPT})


@pytest.fixture(scope="module")
def strptime(tmp_path_factory):
    from pcc.backend.host_owned_load import load_functions
    directory, units, target = tmp_path_factory.mktemp("strptime"), [], "arm64-apple-darwin"
    for name in MODULES:
        output = directory / (name + ".ll")
        owned._compile_runtime_module(name, str(RUNTIME / "py" / (name + ".py")), str(output), target)
        units.append((name, optimize_ir(output.read_text(), owned.runtime_ir_passes(str(RUNTIME)))))
    memory, symbols = load_functions(units, target)
    function = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p)(symbols["_strptime"])
    function.memory = memory
    return function


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("form,text", AGREED)
def test_result_is_that_of_the_system(strptime, form, text):
    system = ctypes.CDLL(None).strptime
    system.argtypes, system.restype = (ctypes.c_void_p, ctypes.c_char_p, ctypes.c_void_p), ctypes.c_void_p
    assert parsed(strptime, form, text) == parsed(system, form, text)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("form,text,length,members", OWNED)
def test_extensions_and_open_points(strptime, form, text, length, members):
    assert parsed(strptime, form, text) == (None if length is None else (length, members))


@pytest.mark.parametrize("target", ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin",
                                    "x86_64-pc-windows-msvc"))
def test_every_runtime_offers_strptime(target, tmp_path):
    from pcc.backend.ar_writer import _defined_symbols
    assert owned.runtime_modules(str(RUNTIME), target).count(MODULES[2]) == 1
    output = tmp_path / "parse.ll"
    owned._compile_runtime_module(MODULES[2], str(RUNTIME / "py" / (MODULES[2] + ".py")), str(output), target)
    data = emit_owned_object(optimize_ir(output.read_text(), owned.runtime_ir_passes(str(RUNTIME))), target)
    _kind, symbols = _defined_symbols(data)
    assert ("_strptime" if "darwin" in target else "strptime") in symbols
