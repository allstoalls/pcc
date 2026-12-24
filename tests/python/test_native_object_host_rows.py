"""The host's column passes over relocation rows match one row at a time."""

from pathlib import Path
import random
import struct

import pytest

from pcc.backend import macho_prelink, macho_spec as spec, native_object
from pcc.backend import native_object_host_rows as host

_ROW = struct.Struct("<QIIBB2xqIIq")
_NONE = 0xFFFFFFFF
_FORMS = {
    spec.ARM64_RELOC_UNSIGNED: (0, 3), spec.ARM64_RELOC_BRANCH26: (1, 2), spec.ARM64_RELOC_PAGE21: (1, 2),
    spec.ARM64_RELOC_PAGEOFF12: (0, 2), spec.ARM64_RELOC_GOT_LOAD_PAGE21: (1, 2),
    spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12: (0, 2),
}


def _targets_row_by_row(data, start, count, data_size, symbol_count):
    targets = set()
    previous = -1
    for index in range(count):
        at = start + index * _ROW.size
        offset, symbol, kind, pcrel, length, addend, section, minuend, companion = _ROW.unpack_from(data, at)
        if (offset <= previous or offset > 0x7FFFFFFF or offset & 3 or symbol >= symbol_count
                or addend or section != _NONE or minuend != _NONE or companion != -1
                or _FORMS.get(kind) != (pcrel, length)
                or offset > data_size - (8 if kind == spec.ARM64_RELOC_UNSIGNED else 4)):
            return None
        targets.add(symbol)
        previous = offset
    return targets


def _some_rows(chooser, kinds):
    rows = []
    offset = 0
    for _ in range(chooser.randrange(1, 7)):
        kind = chooser.choice(kinds)
        rows.append((offset, chooser.randrange(5), kind, *_FORMS[kind], 0, _NONE, _NONE, -1))
        offset += 4 * chooser.choice((1, 1, 2, 3))
    return rows, offset


def test_target_columns_accept_exactly_the_plain_rows():
    chooser = random.Random(20261224)
    accepted = 0
    for _ in range(12000):
        rows, end = _some_rows(chooser, list(_FORMS))
        front = b"x" * chooser.randrange(3)
        table = bytearray(b"".join([_ROW.pack(*row) for row in rows]))
        for _ in range(chooser.choice((0, 0, 1, 1, 2))):
            at = chooser.randrange(len(table))
            if at % _ROW.size not in (18, 19):  # padding carries no meaning
                table[at] = chooser.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 128, 255, chooser.randrange(256)))
        data = front + bytes(table) + b"z" * chooser.randrange(3)
        size = end + chooser.choice((0, 0, 4, -4, -1))
        symbols = chooser.choice((5, 5, 4))
        expected = _targets_row_by_row(data, len(front), len(rows), size, symbols)
        assert native_object._ascending_symbol_targets(data, len(front), len(rows), size, symbols) == expected
        accepted += expected is not None
    assert 3000 < accepted < 9000


def test_an_unknown_kind_with_all_ones_is_not_a_plain_row():
    row = _ROW.pack(0, 0, 200, 255, 255, 0, _NONE, _NONE, -1)
    assert native_object._ascending_symbol_targets(row, 0, 1, 8, 1) is None


def test_projected_columns_renumber_in_descending_order():
    chooser = random.Random(20261225)
    names = ["a", "b", "c", "d", "e"]
    for _ in range(2000):
        rows, _end = _some_rows(chooser, [kind for kind in _FORMS if kind != spec.ARM64_RELOC_UNSIGNED])
        numbers = {name: chooser.randrange(1 << 32) for name in names}
        bias = chooser.randrange(1 << 20) * 4
        front = b"x" * chooser.randrange(3)
        data = front + b"".join([_ROW.pack(*row) for row in rows]) + b"z"
        expected = b"".join([
            struct.pack("<IIBBBB", offset + bias, numbers[names[symbol]], pcrel, length, 1, kind)
            for offset, symbol, kind, pcrel, length, *_rest in reversed(rows)
        ])
        assert host.project_ordered_text_rows(data, len(front), len(rows), bias, names, numbers) == expected
        assert native_object._project_ordered_text_rows(
            data, len(front), len(rows), bias, names, numbers) == expected
    # The general loop reports a name that was never numbered.
    data = _ROW.pack(0, 4, spec.ARM64_RELOC_BRANCH26, 1, 2, 0, _NONE, _NONE, -1)
    del numbers["e"]
    assert host.project_ordered_text_rows(data, 0, 1, 0, names, numbers) is None
    with pytest.raises(KeyError):
        native_object._project_ordered_text_rows(data, 0, 1, 0, names, numbers)


class _View:
    def compact_relocation_rows(self, section):
        return section


def test_symbol_uses_of_columns_and_of_single_rows():
    branch, page, got = spec.ARM64_RELOC_BRANCH26, spec.ARM64_RELOC_PAGE21, spec.ARM64_RELOC_GOT_LOAD_PAGE21
    meaning = {branch: 7, page: 1, got: 3, spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12: 3, spec.ARM64_RELOC_UNSIGNED: 1}
    chooser = random.Random(20261226)
    for _ in range(3000):
        rows = [(chooser.randrange(99), chooser.randrange(6), 0, 2, chooser.random() < 0.9,
                 chooser.choice(list(meaning))) for _ in range(chooser.randrange(7))]
        expected = bytearray(6)
        for _place, symbol, _pcrel, _length, extern, kind in rows:
            if extern:
                expected[symbol] |= meaning[kind]
        packed = [struct.pack("<IIBBBB", *row) for row in rows]
        assert macho_prelink._mark_uses(_View(), [b"".join(packed), b""], 6) == bytes(expected)
    outside = struct.pack("<IIBBBB", 0, 6, 1, 2, 1, branch)
    with pytest.raises(macho_prelink.PrelinkUnavailable, match="outside the symbol table"):
        macho_prelink._mark_uses(_View(), [outside], 6)


@pytest.mark.parametrize("module", (native_object, macho_prelink))
def test_the_column_passes_stay_out_of_the_native_compiler(module):
    from pcc.frontends.python.pipeline_import_scan import _without_inactive_implementation_imports

    source = Path(module.__file__).read_text()
    marker = "from .native_object_host_rows import"
    assert marker in _without_inactive_implementation_imports(source, implementation="cpython")
    assert marker not in _without_inactive_implementation_imports(source, implementation="pcc")
