"""Integers above the signed 64-bit range that a C value creates are ordinary objects."""

import os
import subprocess

PROGRAM = """
from pcc.extern import extern, c_int64, c_obj

_from_u64 = extern("PyLong_FromUInt64", (c_int64,), c_obj)
_from_ulong = extern("PyLong_FromUnsignedLongLong", (c_int64,), c_obj)


def unsigned(value):
    return _from_u64(value)


def main():
    kept = []
    for bits in (0, 5, 1 << 62, (1 << 63) - 1, -(1 << 63), -5, -1):
        values = [1, unsigned(bits), _from_ulong(bits)]
        kept.append(values)
        wide = (unsigned(bits) << 64) | values[1]
        print(values, values[1] == values[2], len({values[1], values[2]}), wide)
    for round in range(200):
        kept.append((unsigned(-round - 1), str(unsigned(-7))))
    print(kept[6], kept[7], kept[-1], sum(item[0] for item in kept[7:]))


main()
"""


def _expected():
    lines = []
    kept = []
    for bits in (0, 5, 1 << 62, (1 << 63) - 1, -(1 << 63), -5, -1):
        value = bits % (1 << 64)
        kept.append([1, value, value])
        lines.append(f"{kept[-1]} True 1 {(value << 64) | value}")
    for round in range(200):
        kept.append(((-round - 1) % (1 << 64), str(-7 % (1 << 64))))
    lines.append(f"{kept[6]} {kept[7]} {kept[-1]} {sum(item[0] for item in kept[7:])}")
    return "\n".join(lines) + "\n"


def test_unsigned_64_bit_objects_are_managed(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "unsigned.py"
    program = tmp_path / ("unsigned.exe" if os.name == "nt" else "unsigned")
    source.write_text(PROGRAM, encoding="utf-8")
    python_program_compiler(str(source), str(program), backend="self", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(program)], capture_output=True, text=True, timeout=30,
                         env=dict(os.environ, PCC_GC_REFCOUNT_PROVENANCE_PROBE="2"))
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, _expected(), "")
