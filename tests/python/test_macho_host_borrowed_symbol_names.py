"""Bounded host symbol ownership; inspect actual arm64 Mach-O bytes, never execute."""

import sys
from pathlib import Path

import pytest

from pcc.backend import macho_exec, macho_link, macho_obj as obj, macho_spec as spec
from pcc.backend import native_object as native, precise_stackmap as maps
from pcc.backend.ar_writer import write_archive
from tests.python.test_macho_windowed_prepare import _budget


def _borrowed_name_inputs(tmp_path, count=8, references=512):
    names = tuple("_external_symbol_" + str(i) for i in range(references))
    archives = ("_archive_a", "_archive_b")
    paths = []
    for index in range(count):
        defined = ["_main" if index == 0 else "_unit" + str(index), "_shared_local"]
        if index == 0:
            # Occupy the first possible generated local rename spelling.
            defined += ["_shared_local$link1", *names]
        refs = ("_shared_local",) + (archives if index == 0 else names)
        sections = [
            obj.Section(
                "__text", "__TEXT", data=b"\xc0\x03\x5f\xd6" * len(defined),
                align_log2=2, flags=obj.TEXT_SECTION_FLAGS,
                symbols=tuple(obj.TextSymbol(name, i * 4, external=name != "_shared_local")
                              for i, name in enumerate(defined)),
            ),
            obj.Section(
                "__data", "__DATA", data=b"\0" * (8 * len(refs)), align_log2=3,
                relocations=tuple(obj.Relocation(
                    i * 8, name, spec.ARM64_RELOC_UNSIGNED, False, 3,
                ) for i, name in enumerate(refs)),
            ),
        ]
        if index == 0:
            payload = maps.encode_stack_map(maps.PreciseStackMap(
                arch=maps.ARCH_AARCH64,
                functions=(maps.FunctionStackMap(
                    function_id=maps.function_id("_main"), function_address=0,
                    code_size=4, frame_size=0, records=(),
                ),),
            ))
            offset, = maps.function_address_offsets(payload)
            sections.append(obj.Section(
                "__pcc_stackmaps", "__DATA", data=payload, align_log2=3,
                relocations=(obj.Relocation(offset, "_main", spec.ARM64_RELOC_UNSIGNED, False, 3),),
            ))
        value = native.NativeObject.from_sections(
            sections, undefined=archives if index == 0 else names,
        )
        path = tmp_path / f"borrowed-{index}.pco"
        path.write_bytes(native.encode_native_object(value))
        paths.append(str(path))

    members = []
    for name in (*archives, "_archive_unused"):
        symbols = (obj.TextSymbol(name, 0), obj.TextSymbol("_shared_local", 4, external=False))
        image = obj.emit_object([
            obj.Section("__text", "__TEXT", data=b"\xc0\x03\x5f\xd6" * 2,
                        align_log2=2, flags=obj.TEXT_SECTION_FLAGS, symbols=symbols),
            obj.Section("__data", "__DATA", data=b"\0" * 8, align_log2=3,
                        relocations=(obj.Relocation(
                            0, "_shared_local", spec.ARM64_RELOC_UNSIGNED, False, 3,
                        ),)),
        ])
        members.append((name + ".o", image))
    return paths, write_archive(members)


def _observe_descriptor(descriptor, ledger):
    rows = []
    for symbol in descriptor.symbols:
        name = macho_link._symbol_name(symbol)
        assert type(name) is str
        if descriptor.archive_object is None:
            assert type(symbol) is native.PackedNativeSymbol and symbol.name is name
        else:
            assert type(symbol) is dict and symbol["name"] is name
            assert name != "_archive_unused"
        kind = macho_link._symbol_type(symbol)
        rows.append((
            kind, macho_link._symbol_is_weak_reference(symbol), len(name), sys.getsizeof(name),
        ))
    # Only scalar census values: the observer never retains a descriptor or
    # the string objects whose lifetime is under test.
    return (
        descriptor.archive_object is not None, rows, len(descriptor.sections),
        sum(map(len, descriptor.stack_functions)), sum(map(len, descriptor.regions)),
    )


def _reference_placement_amounts(census, budget):
    """Independent source census of the old/new name term and scratch overlap."""
    from pcc.backend import macho_host_prepare as host

    ledger = host._Ledger(budget)
    rows = [row for _archive, rows, *_counts in census for row in rows]
    local_tables = [[row for row in rows if row[0] & spec.N_TYPE == spec.N_SECT
                     and not row[0] & spec.N_EXT] for _archive, rows, *_counts in census]
    locals_ = [row for table in local_tables for row in table]
    external = [row for row in rows if row[0] & spec.N_EXT]
    external_defs = [row for row in external if row[0] & spec.N_TYPE == spec.N_SECT]
    undefined = [row for row in rows if row[0] & spec.N_TYPE == spec.N_UNDF]
    weak = sum(row[1] for row in undefined)
    n, local_count, count = len(rows), len(locals_), len(census)
    sections = sum(entry[2] for entry in census)
    functions = sum(entry[3] for entry in census)
    regions = sum(entry[4] for entry in census)
    shard_count = host.ShardedSymbolDefinitions._SHARD_COUNT
    # All existing non-name model terms stay unchanged. In particular, a
    # reference-only occurrence still receives the full 256-byte allowance.
    fixed = ledger.sequence(n) + n * 256
    fixed += ledger.mapping(len(external_defs)) + ledger.mapping(local_count)
    fixed += (shard_count - 1) * ledger.mapping(0)
    fixed += 2 * ledger.sequence(shard_count) + shard_count * 128
    fixed += max(0, count - 1) * ledger.mapping(0)
    fixed += 6 * ledger.sequence(sections) + ledger.integers(6 * sections)
    fixed += ledger.mapping(sections) + 4096 * count
    fixed += ledger.mapping(functions) + ledger.sequence(functions)
    fixed += regions * 1024 + 16384
    set_bytes = budget._set_bytes
    rename_sets = (set_bytes(n + local_count) + set_bytes(len(external) + local_count)
                   + set_bytes(max(map(len, local_tables)))) if local_count else 0
    placement_sets = (set_bytes(len(external_defs) + local_count) + set_bytes(n)
                      + set_bytes(weak) + set_bytes(len(undefined) - weak))
    legacy_names = sum(ledger.rounded(sys.getsizeof("") + row[2] + 64) for row in rows)
    # The only allocations here are new local collision names. At most n
    # original and local_count generated spellings can block a candidate.
    # Use the production's slightly larger 2*n bound without calling its
    # name helper, so a dropped Unicode/scratch term is caught.
    suffix_chars = 6 + len(str(count - 1)) + len(str(2 * n + 1))
    local_names = [ledger.rounded(row[3] + max(64, 4 * suffix_chars)) for row in locals_]
    scratch = 0
    if local_names:
        scratch = (3 * max(local_names) + 4 * ledger.rounded(sys.getsizeof("") + 4 * suffix_chars)
                   + ledger.integers(8) + 4096)
    old_amount = fixed + legacy_names + max(rename_sets, placement_sets)
    new_amount = fixed + sum(local_names) + max(rename_sets + scratch, placement_sets)
    return old_amount, new_amount


def test_borrowed_names_charge_only_new_local_spelling_owners(tmp_path, monkeypatch):
    from pcc.backend import macho_host_prepare as host
    paths, archive = _borrowed_name_inputs(tmp_path)
    budget = _budget(40_000_000)
    budget.retained_bytes = 1024
    census, placement, borrowed_ids = [], [], set()
    read, archive_read, keep = host._read_descriptor, host._archive_descriptor, host._Ledger.keep
    new_text_symbol = macho_link.new_text_symbol
    merge_symbols = macho_link._merge_input_symbols

    def observe(descriptor, ledger):
        census.append(_observe_descriptor(descriptor, ledger))
        borrowed_ids.update(id(macho_link._symbol_name(symbol)) for symbol in descriptor.symbols)
        return descriptor

    def read_descriptor(path, ledger):
        return observe(read(path, ledger), ledger)

    def archive_descriptor(raw, index, ledger):
        return observe(archive_read(raw, index, ledger), ledger)

    def record_keep(ledger, amount, *, label="Mach-O retained preparation owners"):
        if label == "Mach-O detached merge metadata":
            placement.append((ledger.retained, amount))
        return keep(ledger, amount, label=label)

    # In the actual shared merger each TextSymbol's name is either the
    # original descriptor's object or a collision spelling in local_rename.
    def observed_merge(*args, **kwargs):
        before = set(borrowed_ids)
        borrowed_ids.update(id(name) for name in args[5].values())
        try:
            return merge_symbols(*args, **kwargs)
        finally:
            borrowed_ids.intersection_update(before)

    def observed_symbol(name, *args):
        assert id(name) in borrowed_ids
        symbol = new_text_symbol(name, *args)
        assert symbol.name is name
        return symbol

    with monkeypatch.context() as m:
        m.setattr(host, "_read_descriptor", read_descriptor)
        m.setattr(host, "_archive_descriptor", archive_descriptor)
        m.setattr(host._Ledger, "keep", record_keep)
        m.setattr(macho_link, "_merge_input_symbols", observed_merge)
        m.setattr(macho_link, "new_text_symbol", observed_symbol)
        view = host.prepare_executable_from_paths(paths, archives=(archive,), compact_budget=budget)
    image = macho_exec.link_prepared_executable(view, compact_budget=budget)
    assert len(census) == len(paths) + 2 and sum(entry[0] for entry in census) == 2
    assert budget.retained_bytes == 1024
    retained, actual_amount = placement[0]
    assert len(placement) == 1
    old_amount, new_amount = _reference_placement_amounts(census, budget)
    assert actual_amount == new_amount
    assert old_amount > new_amount
    old_peak = retained + old_amount + 1024
    new_peak = retained + new_amount + 1024

    # Real input objects, unchanged outer limit/rows. This is a threshold
    # below the exact previous reservation yet above the new one.
    tight = _budget(old_peak - 1)
    tight.retained_bytes = 1024
    tight_view = host.prepare_executable_from_paths(paths, archives=(archive,), compact_budget=tight)
    assert macho_exec.link_prepared_executable(tight_view, compact_budget=tight) == image
    assert tight.retained_bytes == 1024
    eager_budget = _budget(40_000_000)
    eager = macho_exec.prepare_executable_object(
        [native.decode_packed_native_object(Path(path).read_bytes()) for path in paths],
        archives=(archive,), _consume_inputs=True, _source_view=True, compact_budget=eager_budget,
    )
    assert macho_exec.link_prepared_executable(eager, compact_budget=eager_budget) == image
    assert spec.parse_object(image).header["filetype"] == spec.MH_EXECUTE

    # The new exact placement threshold still refuses before allocating the
    # provenance owner, including the caller's previous retained bytes.
    refused = _budget(new_peak - 1)
    refused.retained_bytes = 1024
    allocated = []
    original_definitions = host.ShardedSymbolDefinitions

    class ObservedDefinitions(original_definitions):
        def __init__(self):
            allocated.append(True)
            super().__init__()

    with monkeypatch.context() as m:
        m.setattr(host, "ShardedSymbolDefinitions", ObservedDefinitions)
        with pytest.raises(macho_link.LinkError, match="Mach-O detached merge metadata"):
            host.prepare_executable_from_paths(paths, archives=(archive,), compact_budget=refused)
    assert allocated == [] and refused.retained_bytes == 1024

    # If a replaced name reader returns an equal but independently allocated
    # spelling, the exact-identity admission guard must not take the credit.
    original_name = macho_link._symbol_name

    def copied_name(symbol):
        original = original_name(symbol)
        copied = (" " + original)[1:]
        assert copied == original and copied is not original
        return copied

    with monkeypatch.context() as m:
        m.setattr(macho_link, "_symbol_name", copied_name)
        m.setattr(host, "ShardedSymbolDefinitions", ObservedDefinitions)
        opaque = _budget(old_peak - 1)
        opaque.retained_bytes = 1024
        with pytest.raises(macho_link.LinkError, match="Mach-O detached merge metadata"):
            host.prepare_executable_from_paths(paths, archives=(archive,), compact_budget=opaque)
    assert allocated == [] and opaque.retained_bytes == 1024


@pytest.mark.parametrize("name", ("_local", "_é" * 40, "_λ" * 40, "_𐍈" * 40, "_\udcff" * 40))
def test_local_collision_name_bound_covers_wide_unicode(name):
    from pcc.backend import macho_host_prepare as host
    ledger = host._Ledger(_budget())
    suffix = "$link1234$1234567890123456"
    bound = host._collision_rename_name_bytes(name, len(suffix), ledger)
    assert bound >= ledger.rounded(sys.getsizeof(name + suffix))
    assert bound >= ledger.rounded(sys.getsizeof("") + len(name) + 64)
