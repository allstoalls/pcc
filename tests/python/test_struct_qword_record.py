from __future__ import annotations

import struct as cpython_struct

import pytest

from pcc.stdlib import struct as owned_struct


@pytest.mark.parametrize("fmt, values, expected_shape", [
    ("<2Q", (0, 2**64 - 1), (2, 0)),
    ("<QQq", (2**64 - 1, 2**63, -(2**63)), (3, 4)),
    ("<qQ2q", (-1, 2**64 - 1, 2**63 - 1, -7), (4, 13)),
    ("<3q", (-2, 0, 11), (3, 7)),
    (">QQq", (1, 2, -3), None),
    ("<QxQ", (1, 2), None),
    ("<Qd", (1, 2.5), None),
    ("<5Q", (1, 2, 3, 4, 5), None),
])
def test_fixed_record_shape_and_reference(fmt, values, expected_shape):
    layout = owned_struct.Struct(fmt)
    reference = cpython_struct.Struct(fmt)
    assert layout._qword_record == expected_shape
    raw = reference.pack(*values)
    assert layout.unpack(raw) == reference.unpack(raw)
    for payload in (b"xx" + raw, bytearray(b"xx" + raw), memoryview(b"xx" + raw)):
        assert layout.unpack_from(payload, 2) == reference.unpack_from(payload, 2)
        assert layout.unpack_from(payload, -len(raw)) == values
    with pytest.raises(owned_struct.error):
        layout.unpack_from(raw[:-1], 0)


_QWORD_PARITY_PROGRAM = "import struct\n\ndef main():\n    cases = (\n        ('<2Q', (0, 18446744073709551615)),\n        ('<QQq', (18446744073709551615, 9223372036854775808, -9223372036854775808)),\n        ('<qQ2q', (-1, 18446744073709551615, 9223372036854775807, -7)),\n        ('<3q', (-2, 0, 11)),\n        ('>QQq', (1, 2, -3)),\n        ('<QxQ', (1, 2)),\n        ('<Qd', (1, 2.5)),\n        ('<5Q', (1, 2, 3, 4, 5)),\n    )\n    for fmt, values in cases:\n        layout = struct.Struct(fmt)\n        raw = layout.pack(*values)\n        print(fmt, layout.unpack(raw))\n        print(layout.unpack_from(b'xx' + raw, 2))\n        print(layout.unpack_from(b'xx' + raw, -len(raw)))\n        print(layout.unpack_from(bytearray(b'xx' + raw), 2))\n        print(list(layout.iter_unpack(raw * 3)))\n        try:\n            layout.iter_unpack(raw[:-1])\n        except struct.error:\n            print('partial-iterator-rejected')\n        try:\n            layout.unpack_from(raw[:-1], 0)\n        except struct.error:\n            print('truncated-rejected')\nmain()\n"


@pytest.mark.integration
def test_native_fixed_qword_records_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    import subprocess
    import sys

    source = tmp_path / "qword_record.py"
    source.write_text(_QWORD_PARITY_PROGRAM, encoding="utf-8")
    output = tmp_path / "qword_record"
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, check=True)
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    result = subprocess.run([str(output)], capture_output=True, text=True, check=True)
    assert result.stdout == reference.stdout
    assert result.stderr == reference.stderr == ""


@pytest.mark.parametrize("raw,start,count", [(b"", 0, 2), (b"x" * 24, 1, 3), (b"x" * 32, -1, 4), (b"x" * 32, 0, 0)])
def test_fixed_record_checks_actual_bounds_before_native_read(monkeypatch, raw, start, count):
    def disallowed(*args):
        pytest.fail("an invalid fixed record must not reach a native read")
    monkeypatch.setattr(owned_struct, "load_i64", disallowed)
    with pytest.raises(owned_struct.error):
        owned_struct._unpack_native_qword_record(raw, start, count, 0)


@pytest.mark.parametrize("fmt,values", [("<2Q", (1, 2**64 - 1)), ("<QQq", (0, 2**63, -7)), ("<qQ2q", (-1, 0, 2, -3))])
def test_fixed_record_iterator_reference(fmt, values):
    record = owned_struct.Struct(fmt)
    reference = cpython_struct.Struct(fmt)
    data = reference.pack(*values) * 5
    assert tuple(record.iter_unpack(data)) == tuple(reference.iter_unpack(data))
    with pytest.raises(owned_struct.error):
        record.iter_unpack(data[:-1])
