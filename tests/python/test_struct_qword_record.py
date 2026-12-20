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


@pytest.mark.parametrize("grow", [False, True])
def test_mutable_record_does_not_use_immutable_payload_loads(monkeypatch, grow):
    """Python struct.unpack_from accepts any readable buffer, including a resized one."""
    def reject(*args):
        pytest.fail("a mutable record reached the raw bytes decoder")

    monkeypatch.setattr(owned_struct, "_NATIVE_PAYLOAD_READS", True)
    monkeypatch.setattr(owned_struct, "_unpack_native_little", reject)
    fmt = "<4sHBxIqQ"
    values = (b"test", 65535, 255, 0xFEEDBEEF, -(2**63), 2**64 - 1)
    payload = cpython_struct.pack(fmt, *values)
    data = bytearray(b"xy") if grow else bytearray(b"xy" + payload)
    if grow:
        data.extend(payload)
    layout = owned_struct.Struct(fmt)
    assert layout.unpack_from(data, 2) == values
    assert layout.unpack_from(data, -len(payload)) == values
    assert list(layout.iter_unpack(data[2:])) == [values]
    assert owned_struct.Struct("<QQ").unpack_from(data, -16) == (2**63, 2**64 - 1)
    with pytest.raises(owned_struct.error):
        layout.unpack_from(data, 3)


_MUTABLE_RECORD_PROGRAM = """
import struct

def elf_header():
    layout = struct.Struct("<16sHHIQQQIHHHHHH")
    ident = b'\\x7fELF\\x02\\x01\\x01' + b'\\0' * 9
    data = layout.pack(ident, 2, 183, 1, 0x401000, 64, 0, 0, 64, 56, 3, 0, 0, 0)
    image = bytearray(4096)
    image[:layout.size] = data
    record = layout.unpack_from(image, 0)
    print(record[0][6], record[1], record[2], record[3], record[4], record[8])
    grown = bytearray(b"xy")
    alias = grown
    grown.extend(data)
    print(layout.unpack_from(alias, -layout.size) == record)
    alias[22] = 5
    print(layout.unpack_from(grown, 2)[3], record[3])
    pair = struct.Struct("<Qq")
    buf = bytearray()
    buf.extend(pair.pack(2**64 - 1, -(2**63)))
    buf.extend(pair.pack(2**63, -1))
    print(list(pair.iter_unpack(buf)))

elf_header()
"""


@pytest.mark.integration
def test_native_fixed_qword_records_match_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    import subprocess
    import sys

    source = tmp_path / "qword_record.py"
    source.write_text(_QWORD_PARITY_PROGRAM + _MUTABLE_RECORD_PROGRAM, encoding="utf-8")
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
