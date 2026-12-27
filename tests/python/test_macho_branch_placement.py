"""The executable linker can center a shared chunk only with a strict reach bound."""
import itertools
import platform
import struct
import subprocess
import sys

import pytest

from pcc.backend import macho_exec as link, macho_link, macho_spec as spec
from pcc.backend.arm64_asm_driver import assemble_file
from pcc.backend.native_object import NativeObject


def _out(name, size):
    return link._Out("__TEXT", name, spec.S_ATTR_PURE_INSTRUCTIONS, 2, bytearray(size))


def _layout(monkeypatch, traffic):
    # Distance and table size both count in bytes, here at a smaller scale.
    monkeypatch.setattr(link, "_BRANCH_REACH", 160)
    monkeypatch.setattr(link, "_VENEER_ISLAND_SPAN", 96)
    code = [_out("__text" + (str(i) if i else ""), 24) for i in range(10)]
    stubs = _out("__stubs", 12)
    islands = [_out("__veneers", 12) for _ in range(link._veneer_island_count(252, 12))]
    ordered, end = link._place_reachable_text(code, stubs, islands, 32, traffic)
    assert end == 32 + 252 + len(islands) * 12
    for index, out in enumerate(ordered):
        prior = ordered[index - 1]
        assert out.fileoff == (32 if not index else prior.fileoff + len(prior.data))
        assert out.addr == link.TEXT_BASE + out.fileoff
        assert not out.addr % 4
    assert set(map(id, ordered)) == set(map(id, code + islands + [stubs]))
    return [s.sectname for s in ordered if s.sectname.startswith("__text")]


def test_center_the_actual_high_fan_in_chunk_only_for_a_proven_reduction(monkeypatch):
    # A source at each end. Both can reach a chunk at the center.
    incoming = [("__text", "__text9", 120), ("__text8", "__text9", 97)]
    original = _layout(monkeypatch, [])
    centered = _layout(monkeypatch, incoming)
    assert centered != original
    assert centered[4] == "__text9"
    assert [s for s in centered if s != "__text9"] == original[:-1]
    # The number of distinct paths is unchanged, but moving shared code can
    # now force just as many other sites out of range. A tie must not move it.
    competing = [("__text", "__text5", 120)]
    assert _layout(monkeypatch, incoming + competing) == original
    assert _layout(monkeypatch, incoming[1:]) == original


@pytest.mark.parametrize("width", [4, 16, 64])
def test_branch_counts_cover_exact_sites_and_targets(width):
    reach = 3 * width
    source = _out("code", width)
    target = _out("called", width)
    # Include exact signed limits, offsets of either sign and a zero gap.
    for gap in range(0, 5 * width, 4):
        source.addr = 512
        for distance in (gap, -gap):
            target.addr = source.addr + distance
            edges = [(source.sectname, target.sectname, 7)]
            lower, upper = link._branch_bounds([source, target], edges, reach)
            distances = (distance + b - a for a, b in itertools.product(range(0, width, 4), repeat=2))
            for delta in distances:
                actual = 0 if -reach <= delta < reach else 7
                assert lower <= actual <= upper


def test_branch_table_requires_large_valid_numbered_code(monkeypatch):
    def section(index):
        return dict(segname_str="__TEXT", sectname_str="__text" + (str(index) if index else ""),
                    flags=spec.S_ATTR_PURE_INSTRUCTIONS, size=64)

    sections = [section(i) for i in range(4)]
    assert not link._branch_matrix(sections)
    monkeypatch.setattr(link, "_BRANCH_REACH", 256)
    matrix = link._branch_matrix(sections)
    matrix[1][1] = 23
    matrix[1][3] = 7
    matrix[2][0] = 94
    assert link._cross_chunk_branches(sections, matrix) == [
        ("__text", "__text2", 7), ("__text1", "__stubs", 94),
    ]
    assert not link._branch_matrix(sections[:3])
    assert not link._branch_matrix([section(i) for i in range(256)])
    for field, value in (("sectname_str", "__custom"), ("size", 69), ("flags", 0)):
        assert not link._branch_matrix([*sections[:3], dict(sections[3], **{field: value})])
    data = [*sections, dict(section(4), segname_str="__DATA")]
    matrix = link._branch_matrix(data)
    matrix[1][5] = 1
    assert not link._cross_chunk_branches(data, matrix)


def test_a_rejected_layout_restores_offsets_even_with_nearby_islands(monkeypatch):
    monkeypatch.setattr(link, "_BRANCH_REACH", 160)
    monkeypatch.setattr(link, "_VENEER_ISLAND_SPAN", 96)
    code = [_out("__text" + (str(i) if i else ""), 24) for i in range(10)]
    stubs = _out("__stubs", 0)
    islands = [_out("__veneers", 12)]
    original, _ = link._place_text(code, stubs, islands, 32)
    assert not link._islands_cover(original, 160)
    before = [(out.addr, out.fileoff) for out in code]
    new, _ = link._place_reachable_text(code, stubs, islands, 32, [("__text", "__text9", 90)])
    assert list(map(id, new)) == list(map(id, original))
    assert [(out.addr, out.fileoff) for out in code] == before


def _linked_edges(monkeypatch):
    monkeypatch.setattr(macho_link, "_TEXT_CHUNK_BYTES", 1)
    monkeypatch.setattr(link, "_BRANCH_REACH", 160)
    monkeypatch.setattr(link, "_VENEER_ISLAND_SPAN", 96)
    objects = []
    for index in range(10):
        name = "_main" if not index else f"_f{index}"
        body = ("stp x29, x30, [sp, #-16]!\n mov x29, sp\n bl _f9\n"
                " add x0, x0, #10\n ldp x29, x30, [sp], #16\n ret\n")
        if index == 9:
            body = "mov x0, #32\n ret\n nop\n nop\n nop\n nop\n"
        source = ".section __TEXT,__text,regular,pure_instructions\n" + f".globl {name}\n{name}:\n " + body
        sections, undefined = assemble_file(source)
        objects.append(NativeObject.from_sections(sections, undefined=undefined))
    return link.link_executable(objects)


def test_real_branches_and_nlist_ordinals_follow_reordered_code(monkeypatch):
    payload = _linked_edges(monkeypatch)
    parsed = spec.parse_object(payload)
    sections = parsed.sections()
    order = [s["sectname_str"] for s in sections if s["sectname_str"].startswith("__text")]
    assert order[4] == "__text9"
    symbols = {s["name"]: s for s in parsed.symbols()}
    for i in range(10):
        symbol = symbols[f"_f{i}" if i else "_main"]
        owner = sections[symbol["n_sect"] - 1]
        assert owner["sectname_str"] == (f"__text{i}" if i else "__text")
        assert owner["addr"] == symbol["n_value"]
        if i != 9:
            word = struct.unpack_from("<I", payload, owner["offset"] + 8)[0]
            assert word >> 26 == 0b100101
            signed = ((word & 0x03FFFFFF) ^ (1 << 25)) - (1 << 25)
            assert symbol["n_value"] + 8 + signed * 4 == symbols["_f9"]["n_value"]
    assert payload == _linked_edges(monkeypatch)


@pytest.mark.integration
@pytest.mark.pcc_gate(probe=lambda: sys.platform == "darwin" and platform.machine() == "arm64")
def test_centered_executable_runs_its_entry_and_calls_across_chunks(tmp_path, monkeypatch):
    image = tmp_path / "centered"
    image.write_bytes(_linked_edges(monkeypatch))
    image.chmod(0o700)
    run = subprocess.run([str(image)], capture_output=True, timeout=10)
    assert (run.returncode, run.stdout, run.stderr) == (42, b"", b"")
