"""Integer packing at every width boundary matches CPython, natively too.

64-bit fields used to range-check against ``0x10000000000000000``: a bigint
literal reparsed on every pack plus bigint division and comparison, which made
``Struct.pack`` about half of a native ELF encoder's time. The checks are
shifts now and 8-byte values are written as two 32-bit halves.
"""
from __future__ import annotations

import importlib
import os
import struct as cpython_struct
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python
from struct_record_model import Runtime


_FORMATS = ("b", "B", "h", "H", "i", "I", "l", "L", "q", "Q", "?")
_ORDERS = ("<", ">", "!", "=", "@")
_VALUES = (
    0, 1, -1, 127, 128, -128, -129, 255, 256, 32767, 32768, -32768, -32769, 65535, 65536,
    2**31 - 1, 2**31, -2**31, -2**31 - 1, 2**32 - 1, 2**32,
    2**62, 2**63 - 1, 2**63, -2**63, -2**63 - 1, 2**64 - 1, 2**64, -2**64, 3**50, -3**50,
    True, False,
)


def _outcome(module, fmt, value):
    try:
        return ("ok", module.pack(fmt, value))
    except module.error:
        return ("error",)


def test_integer_pack_boundaries_match_cpython():
    pcc_struct = importlib.import_module("pcc.stdlib.struct")
    for order in _ORDERS:
        for code in _FORMATS:
            fmt = order + code
            for value in _VALUES:
                assert _outcome(pcc_struct, fmt, value) == _outcome(cpython_struct, fmt, value), (fmt, value)
    layout = pcc_struct.Struct("<QqIhB?3x2s")
    expected = cpython_struct.Struct("<QqIhB?3x2s")
    values = (2**64 - 1, -2**63, 2**32 - 1, -1, 255, True, b"z")
    assert layout.pack(*values) == expected.pack(*values)
    buffer = bytearray(40)
    reference = bytearray(40)
    layout.pack_into(buffer, 3, *values)
    expected.pack_into(reference, 3, *values)
    assert buffer == reference


_PROGRAM = '''
import struct

VALUES = [0, 1, -1, 127, 128, -128, 255, 256, 32767, -32768, 65535,
          2**31 - 1, -2**31, 2**32 - 1, 2**63 - 1, 2**63, -2**63, 2**64 - 1, 2**64, -2**64 - 1]


def main():
    for order in "<>":
        for code in "bBhHiIqQ":
            fmt = order + code
            for value in VALUES:
                try:
                    print(fmt, value, struct.pack(fmt, value).hex())
                except struct.error:
                    print(fmt, value, "error")
    layout = struct.Struct("<QqIhB?3x2s")
    print(layout.pack(2**64 - 1, -2**63, 2**32 - 1, -1, 255, True, b"z").hex())
    buffer = bytearray(40)
    layout.pack_into(buffer, 3, 2**63, -5, 7, -2, 1, False, b"ab")
    print(bytes(buffer).hex())


RECORDS = [
    ("<QIIIHHBBHI", (2**64 - 1, 2**32 - 1, 0, 7, 65535, 1, 255, 0, 2, 9)),
    ("<BBHHhiI", (1, 2, 3, 4, -5, -6, 7)),
    ("@bq", (-1, -2**63)),
    ("=hHiI", (-32768, 65535, -2**31, 2**32 - 1)),
    ("<qQx2x", (2**63 - 1, 2**63)),
    ("<HI", (65536, 1)),
    ("<IH", (1, -1)),
    ("<Qq", (2**64, 0)),
    ("<qQ", (0, -1)),
    ("<HB", (True, 3)),
    ("<HB", (1, 2.0)),
    ("<HB", (1,)),
]


def records():
    for fmt, values in RECORDS:
        try:
            print(fmt, struct.Struct(fmt).pack(*values).hex())
        except struct.error:
            print(fmt, "error")
        except TypeError:
            print(fmt, "type")


main()
records()
'''


@pytest.mark.integration
def test_native_integer_pack_boundaries_match_cpython_under_every_collector(tmp_path, pcc_runtime_archive):
    source = tmp_path / "struct_edges.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True,
                              timeout=30, check=True).stdout
    binary = tmp_path / "struct_edges"
    compile_python(str(source), str(binary), backend="self",
                   runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60,
                            env=dict(os.environ))
    assert result.returncode == 0, f"{result.stderr}"
    assert result.stdout == expected, f""



_RECORD_FORMATS = ("<QIIIHHBBHI", "<BBHHhiI", "@bq", "=hHiI", "<qQx2x", "<bB3xhH", "iqh", "<Q", "<b", ">QqIihHbB", "!3H2xq")
_RECORD_VALUES = (0, 1, -1, 127, -128, 255, 256, -32768, 65535, 2**31, -2**31 - 1, 2**32 - 1, 2**62 - 1, 2**62, -2**62, -2**62 - 1,
                  2**63 - 1, 2**63, -2**63, -2**63 - 1, 2**64 - 1, 2**64, -2**64, 3**50, -3**50)


def test_native_int_record_pack_matches_cpython():
    # The runtime writes each integer into one fresh bytes payload; the model
    # checks its bytes and pads, and that it leaves each error to the caller.
    pcc_struct = importlib.import_module("pcc.stdlib.struct")
    for fmt in _RECORD_FORMATS:
        layout = pcc_struct.Struct(fmt)
        codes = pcc_struct._int_record_codes(layout._plan, layout._byteorder, layout.size)
        assert codes is not None, fmt
        expected = cpython_struct.Struct(fmt)
        model = Runtime()
        for value in _RECORD_VALUES:
            for slot in range(layout._value_count):
                values = [slot + 3] * layout._value_count
                values[slot] = value
                try:
                    want = expected.pack(*values)
                except cpython_struct.error:
                    want = None
                assert model.pack(codes, layout.size, values) == want, (fmt, values)
                if want is not None:
                    assert model.unpack(codes, len(values), b"ab" + want + b"c", 2) == tuple(values) == expected.unpack(want)


def test_native_int_record_declines_non_int_and_other_kinds():
    pcc_struct = importlib.import_module("pcc.stdlib.struct")
    model = Runtime()
    codes = pcc_struct._int_record_codes(pcc_struct.Struct("<HB")._plan, "little", 3)
    # bool and float keep the plan walk's conversion and its errors.
    assert model.pack(codes, 3, (True, 1)) is None
    assert model.pack(codes, 3, (1, 2.0)) is None
    for fmt in ("<8sH", "<?B", "<cB", "<dI", "<2000000B"):
        layout = pcc_struct.Struct(fmt)
        assert pcc_struct._int_record_codes(layout._plan, layout._byteorder, layout.size) is None, fmt
    for fmt, wanted in ((">HB", [34, 33]), ("!I", [36]), ("<300xh", [255, 255, 128 + 46, 18])):
        layout = pcc_struct.Struct(fmt)
        assert list(pcc_struct._int_record_codes(layout._plan, layout._byteorder, layout.size)) == wanted, fmt
    # Fields that do not cover the whole record would leave payload bytes
    # unwritten.
    assert pcc_struct._int_record_codes(pcc_struct.Struct("<HB")._plan, "little", 4) is None
    assert list(pcc_struct._int_record_codes(pcc_struct.Struct("@BI")._plan, "little", 8)) == [1, 131, 4]
    # The CPython oracle never selects the native route.
    assert pcc_struct.Struct("<QI")._int_record is None
