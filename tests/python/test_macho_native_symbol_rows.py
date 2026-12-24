"""The linker's Mach-O symbol and relocation readers over raw loads.

The compiled linker reads ordinary tables in place and leaves everything else
to the generic ``struct`` reader, so a native build must return exactly the
rows the host's generic reader returns, or fail where it fails.
"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys

import pytest

import pcc
from pcc.backend import macho_spec
from pcc.backend.macho_parallel import (
    OrderedSymbolDefinitions,
    ParallelLinkError,
    ShardedSymbolDefinitions,
    SymbolDefinition,
)


def _symbol_cases() -> list[tuple[bytes, int, int, int, int]]:
    """(file bytes, symoff, nsyms, stroff, strsize)"""

    def case(names, *, tail=b"", values=None, pad=0, strx=None):
        table, offsets = bytearray(b"\0"), []
        for name in names:
            offsets.append(len(table))
            table += name + b"\0"
        table += tail
        rows = b"".join(struct.pack(
            "<IBBHQ", (strx or offsets)[index], (0x0F, 0x0E, 0x01, 0xFF)[index % 4],
            index % 256, (0x0080, 0x0040, 0xFFFF, 0)[index % 4],
            (values or [index * 4])[index % len(values or [index * 4])],
        ) for index in range(len(names)))
        head = b"H" * pad
        return head + rows + bytes(table), pad, len(names), pad + len(rows), len(table)

    cases = [case([b"_" + b"x" * length for length in range(18)], pad=pad) for pad in (0, 3)]
    cases += [case([b"_main", b"", b"ltmp0", b"_f$link3"], tail=b"\0" * size) for size in range(9)]
    cases.append(case([b"_a", b"_b"], values=[(1 << 63) - 1, 0x100000000]))
    # Left to the generic reader: a value or name outside the fast contract.
    cases.append(case([b"_a", b"_b"], values=[1 << 63, (1 << 64) - 1]))
    cases.append(case(["_caf\u00e9".encode(), b"_raw\xff", b"_ascii"]))
    cases.append(case([b"_a", b"_b"], tail=b"unterminated"))
    cases.append(case([b"_a", b"_b"], strx=[1, 4096]))
    data, symoff, count, stroff, strsize = case([b"_a", b"_b"])
    cases.append((data, symoff, count, stroff, strsize - 1))
    cases.append((data, symoff, count, stroff, strsize + 100))
    cases.append((data, symoff, 0, stroff, 0))
    cases.append((data, len(data) - 8, count, stroff, strsize))
    return cases


_PROGRAM = '''
import sys
import spec_under_test as spec


def attempt(function):
    try:
        return repr(function())
    except Exception as exc:
        return "raised"


def main():
    if len(sys.argv) > 2 and not spec._NATIVE_PAYLOAD_READS:
        print("host reader")
        return
    for line in open(sys.argv[1]).read().splitlines():
        kind, payload, numbers = line.split("|")
        data = bytes.fromhex(payload)
        values = [int(value) for value in numbers.split(",")]
        if kind == "symbols":
            body = dict(zip(("symoff", "nsyms", "stroff", "strsize"), values))
            command = spec.LoadCommand(spec.LC_SYMTAB, 24, 0, b"", body)
            obj = spec.MachOObject({}, [command], data)
            print(attempt(obj.symbols))
        else:
            section = {"reloff": values[0], "nreloc": values[1]}
            obj = spec.MachOObject({}, [], data)
            print(attempt(lambda: obj.relocations(section)))
            print(attempt(lambda: obj.relocation_infos(section)))


main()
'''


@pytest.mark.integration
def test_native_rows_match_the_generic_reader(tmp_path, pcc_runtime_archive, python_program_compiler):
    lines = [
        "symbols|" + data.hex() + "|" + ",".join(map(str, numbers))
        for data, *numbers in _symbol_cases()
    ]
    rows = struct.pack("<iIiIiI", 0x7FFFFFFC, 0xFFFFFFFF, -4, 0x2D000001, 0, 0x4C00FFFF)
    for offset, count in ((0, 3), (8, 2), (24, 0), (8, 3), (100, 1), (100, 0)):
        lines.append(f"relocations|{rows.hex()}|{offset},{count}")
    case = tmp_path / "case.txt"
    case.write_text("\n".join(lines), encoding="utf-8")
    shutil.copyfile(macho_spec.__file__, tmp_path / "spec_under_test.py")
    source = tmp_path / "read_rows.py"
    source.write_text(_PROGRAM, encoding="utf-8")

    # The copied module imports pcc, which CI does not install.
    root = os.path.dirname(os.path.dirname(pcc.__file__))
    expected = subprocess.run(
        [sys.executable, str(source), str(case)], capture_output=True, text=True, check=True,
        env={**os.environ, "PYTHONPATH": root}).stdout
    assert expected.count("raised") >= 3 and "caf\\xe9" in ascii(expected)

    output = tmp_path / "read_rows"
    python_program_compiler(str(source), str(output), backend="self",
                            runtime_archive=str(pcc_runtime_archive), ir_scaffold_mode="on")
    result = subprocess.run(
        [str(output), str(case), "native"], capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == expected.splitlines()


def test_ordered_definitions_agree_with_the_sharded_collector():
    definitions = []
    for index in range(200):
        name = "_s" + str(index * index % 37)
        definitions.append((name, SymbolDefinition(index // 9, index % 9, index % 3 != 0)))
    ordered, sharded = OrderedSymbolDefinitions(), ShardedSymbolDefinitions()
    for name, definition in definitions:
        ordered.add(name, definition)
    for name, definition in reversed(definitions):
        sharded.add(name, definition)
    sharded.freeze()
    for name in {name for name, _definition in definitions} | {"_absent"}:
        assert ordered.owner(name) == sharded.owner(name)
    with pytest.raises(ParallelLinkError, match="non-empty"):
        ordered.add("", SymbolDefinition(0, 0))
