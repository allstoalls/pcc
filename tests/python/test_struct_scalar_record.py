from __future__ import annotations

import struct as cpython_struct
import subprocess
import sys

import pytest

from pcc.stdlib import struct as owned_struct


_CASES = [
    ("<b", -128), ("<B", 255), ("<h", -32768), ("<H", 65535),
    ("<i", -2147483648), ("<I", 4294967295),
    ("<q", -9223372036854775808), ("<Q", 18446744073709551615),
    (">q", -7), (">Q", 18446744073709551615),
]


@pytest.mark.parametrize("fmt,value", _CASES)
def test_single_field_reference(fmt, value):
    record = owned_struct.Struct(fmt)
    raw = cpython_struct.pack(fmt, value)
    for payload in (b"xy" + raw, bytearray(b"xy" + raw), memoryview(b"xy" + raw)):
        assert record.unpack_from(payload, 2) == (value,)
        assert record.unpack_from(payload, -len(raw)) == (value,)
    with pytest.raises(owned_struct.error):
        record.unpack_from(raw[:-1], 0)


_PROGRAM = """\
import struct

def main():
    cases = """ + repr(tuple(_CASES)) + """
    for fmt, value in cases:
        record = struct.Struct(fmt)
        raw = record.pack(value)
        print(fmt, record.unpack_from(b'xy' + raw, 2))
        print(record.unpack_from(b'xy' + raw, -len(raw)))
        print(record.unpack_from(bytearray(b'xy' + raw), 2))
        try:
            record.unpack_from(raw[:-1], 0)
        except struct.error:
            print('truncated-rejected')
main()
"""


@pytest.mark.integration
def test_native_single_field_matches_reference(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "scalar_record.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    output = tmp_path / "scalar_record"
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, check=True)
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    result = subprocess.run([str(output)], capture_output=True, text=True, check=True)
    assert result.stdout == reference.stdout
    assert result.stderr == reference.stderr == ""


_RECORDS = [
    ("<iI", (-2147483648, 4294967295)),
    ("<QIIIHHBBHI", (18446744073709551615, 4294967295, 0, 7, 65535, 32768, 255, 128, 1, 4294967295)),
    ("<bBhHiIqQ", (-128, 255, -32768, 65535, -1, 2147483648, -9223372036854775808, 9223372036854775808)),
    ("<2xB3xh", (200, -2)),
    ("<IBBHQ", (1, 15, 1, 64, 4096)),
]


@pytest.mark.parametrize("fmt,values", _RECORDS)
def test_record_reference(fmt, values):
    record = owned_struct.Struct(fmt)
    raw = cpython_struct.pack(fmt, *values)
    for payload in (b"xyz" + raw, bytearray(b"xyz" + raw)):
        assert record.unpack_from(payload, 3) == values
        assert record.unpack_from(payload, -len(raw)) == values
    with pytest.raises(owned_struct.error):
        record.unpack_from(raw, 1)


_RECORD_PROGRAM = """\
import struct

def main():
    for fmt, values in """ + repr(_RECORDS) + """:
        record = struct.Struct(fmt)
        raw = record.pack(*values)
        for payload in (b'xyz' + raw, bytearray(b'xyz' + raw)):
            fields = record.unpack_from(payload, 3)
            print(fmt, fields, [type(field).__name__ for field in fields])
            print(record.unpack_from(payload, -len(raw)) == fields)
        for offset in (1, -1, len(raw) + 1):
            try:
                record.unpack_from(raw, offset)
            except struct.error:
                print('truncated-rejected')
main()
"""


@pytest.mark.integration
def test_native_record_matches_reference(tmp_path, pcc_runtime_archive, python_program_compiler):
    source = tmp_path / "record.py"
    source.write_text(_RECORD_PROGRAM, encoding="utf-8")
    output = tmp_path / "record"
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, check=True)
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    result = subprocess.run([str(output)], capture_output=True, text=True, check=True)
    assert result.stdout == reference.stdout
    assert result.stderr == reference.stderr == ""
