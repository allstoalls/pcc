"""Bounded host symbol ownership; inspect actual arm64 Mach-O bytes, never execute."""

import sys
from pathlib import Path

import pytest

from pcc.backend import macho_exec, macho_link, macho_obj as obj, macho_spec as spec
from pcc.backend import native_object as native, precise_stackmap as maps
from pcc.backend.ar_writer import write_archive
from tests.python.test_macho_windowed_prepare import _budget


def _borrowed_name_inputs(tmp_path, count=8, references=512, *, weak_groups=0, duplicate_strong=False, unique_locals=0, local_suffix="",
                          external_local_collision=False):
    names = tuple("_external_symbol_" + str(i) for i in range(references))
    archives = ("_archive_a", "_archive_b")
    weak_only = tuple(f"_weak_only_{i}" for i in range(weak_groups))
    strong_last = tuple(f"_strong_last_{i}" for i in range(weak_groups))
    archive_winner = tuple(f"_archive_winner_{i}" for i in range(weak_groups))
    coalesced = (*weak_only, *strong_last, *archive_winner)
    paths = []
    for index in range(count):
        defined = ["_main" if index == 0 else "_unit" + str(index), "_shared_local"]
        if index == 0:
            # Occupy the first possible generated local rename spelling.
            defined += ["_shared_local$link1", *names]
        locals_ = tuple(f"_unit_local_{index}_{i}{local_suffix}" for i in range(unique_locals))
        defined += [*coalesced, *locals_]
        refs = ("_shared_local",) + (archives if index == 0 else names) + coalesced
        strong = strong_last if index == count - 1 or (duplicate_strong and index == 0) else ()
        sections = [
            obj.Section(
                "__text", "__TEXT", data=b"\xc0\x03\x5f\xd6" * len(defined),
                align_log2=2, flags=obj.TEXT_SECTION_FLAGS,
                symbols=tuple(obj.TextSymbol(name, i * 4, external=name not in locals_ and (name != "_shared_local"
                                                 or (external_local_collision and index == count - 1)),
                                             weak_definition=name in coalesced and name not in strong)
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
        if name == archives[0]:
            symbols += tuple(obj.TextSymbol(symbol, (i + 2) * 4,
                                           weak_definition=symbol in weak_only)
                             for i, symbol in enumerate((*weak_only, *archive_winner)))
        image = obj.emit_object([
            obj.Section("__text", "__TEXT", data=b"\xc0\x03\x5f\xd6" * len(symbols),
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
            # A separately encoded scalar value measures content cardinality
            # without extending the descriptor's original name lifetime.
            name.encode("utf-8", "surrogatepass"),
        ))
    # Only scalar census values: the observer never retains a descriptor or
    # the string objects whose lifetime is under test.
    return (
        descriptor.archive_object is not None, rows, len(descriptor.sections),
        sum(map(len, descriptor.stack_functions)), sum(map(len, descriptor.regions)),
    )


def _reference_placement_amounts(census, budget, *, exact_local_collisions=True):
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
    sharded_amount = fixed + sum(local_names) + max(rename_sets + scratch, placement_sets)
    # Independently derive the exact one-name capacity from the copied scalar
    # census. No production helper or assertion of a lower global cap.
    distinct = len({row[4] for row in external_defs})
    removed = (ledger.mapping(len(external_defs))
               + (shard_count - 1) * ledger.mapping(0)
               + 2 * ledger.sequence(shard_count) + shard_count * 128)
    # New names cannot collide with any original name by construction.
    # Use independently copied original spellings to count the locals that
    # collide with an external or an earlier local, including archive rows.
    used = {row[4] for row in external}
    collision_sizes = []
    for row, size in zip(locals_, local_names):
        if row[4] in used:
            collision_sizes.append(size)
        used.add(row[4])
    rename_saving = (ledger.mapping(local_count) - ledger.mapping(len(collision_sizes))
                     + sum(local_names) - sum(collision_sizes))
    ordered_amount = sharded_amount - removed + ledger.mapping(distinct + 1) + 4096
    if exact_local_collisions:
        ordered_amount -= rename_saving
    return old_amount, sharded_amount, ordered_amount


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
    old_amount, sharded_amount, new_amount = _reference_placement_amounts(census, budget)
    assert actual_amount == new_amount
    assert old_amount > sharded_amount > new_amount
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
    original_definitions = host.OrderedSymbolDefinitions

    class ObservedDefinitions(original_definitions):
        def __init__(self):
            allocated.append(True)
            super().__init__()

    with monkeypatch.context() as m:
        m.setattr(host, "OrderedSymbolDefinitions", ObservedDefinitions)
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

    sharded_definitions = host.ShardedSymbolDefinitions

    class ObservedSharded(sharded_definitions):
        def __init__(self):
            allocated.append(True)
            super().__init__()

    with monkeypatch.context() as m:
        m.setattr(macho_link, "_symbol_name", copied_name)
        m.setattr(host, "ShardedSymbolDefinitions", ObservedSharded)
        m.setattr(host, "OrderedSymbolDefinitions", ObservedDefinitions)
        opaque = _budget(old_peak - 1)
        opaque.retained_bytes = 1024
        with pytest.raises(macho_link.LinkError, match="Mach-O detached merge metadata"):
            host.prepare_executable_from_paths(paths, archives=(archive,), compact_budget=opaque)
    assert allocated == [] and opaque.retained_bytes == 1024



def test_ordered_host_provenance_keeps_weak_strong_archive_owners_and_budget(tmp_path, monkeypatch):
    """Exercise real duplicate-rich PCO and archive maps, not a scalar cost model."""
    from pcc.backend import macho_host_prepare as host

    count = 8
    paths, archive = _borrowed_name_inputs(tmp_path, count=count, references=128, weak_groups=128)
    original_read = host._read_descriptor
    original_archive = host._archive_descriptor
    original_keep = host._Ledger.keep
    original_merge = macho_link._merge_input_symbols
    census, placement, selections = [], [], []

    def read(path, ledger):
        descriptor = original_read(path, ledger)
        census.append(_observe_descriptor(descriptor, ledger))
        return descriptor

    def read_archive(raw, index, ledger):
        descriptor = original_archive(raw, index, ledger)
        census.append(_observe_descriptor(descriptor, ledger))
        return descriptor

    def keep(ledger, amount, *, label="Mach-O retained preparation owners"):
        if label == "Mach-O detached merge metadata":
            placement.append((ledger.retained, amount))
        return original_keep(ledger, amount, label=label)

    def merge(*args):
        if args[0] == 0:
            owners = args[8]
            result = []
            for name, index, weak in (("_weak_only_0", 0, True),
                                      ("_strong_last_0", count - 1, False),
                                      ("_archive_winner_0", count, False)):
                owner = owners.owner(name)
                assert (owner.input_index, owner.weak_definition) == (index, weak)
                assert census[index][1][owner.symbol_index][4] == name.encode()
                result.append((name, owner.input_index, owner.symbol_index, owner.weak_definition))
            selections.append(tuple(result))
        return original_merge(*args)

    def build(use_ordered, limit):
        budget = _budget(limit)
        budget.retained_bytes = 1024
        census.clear()
        placement.clear()
        with monkeypatch.context() as m:
            if not use_ordered:
                m.setattr(host, "_ordered_provenance_admitted", lambda *_: False)
            m.setattr(host, "_read_descriptor", read)
            m.setattr(host, "_archive_descriptor", read_archive)
            m.setattr(host._Ledger, "keep", keep)
            m.setattr(macho_link, "_merge_input_symbols", merge)
            view = host.prepare_executable_from_paths(paths, archives=(archive,), compact_budget=budget)
        image = macho_exec.link_prepared_executable(view, compact_budget=budget)
        assert len(census) == count + 2 and len(placement) == 1 and budget.retained_bytes == 1024
        retained, amount = placement[0]
        _, sharded, ordered = _reference_placement_amounts(census, budget)
        assert amount == (ordered if use_ordered else sharded)
        return image, retained + amount + 1024

    before, before_peak = build(False, 64_000_000)
    after, after_peak = build(True, 64_000_000)
    assert before == after and selections[0] == selections[1]
    import hashlib
    occurrences = [row[4] for _archive, rows, *_ in census for row in rows
                   if row[0] & spec.N_EXT and row[0] & spec.N_TYPE == spec.N_SECT]
    print("ordered host fixture: external occurrences=%d distinct=%d old_peak=%d new_peak=%d image_sha256=%s" % (
        len(occurrences), len(set(occurrences)), before_peak, after_peak,
        hashlib.sha256(after).hexdigest(),
    ))
    assert spec.parse_object(after).header["filetype"] == spec.MH_EXECUTE
    # The complete actual image includes the unmodified entry stack-map
    # table, real local name collisions and both selected archive bodies.
    # This duplicate-rich input must reserve materially fewer bytes, with
    # the original budget policy and all record/section/name terms intact.
    assert before_peak - after_peak > 1_000_000
    tight_image, _ = build(True, before_peak - 1)
    assert tight_image == before
    with pytest.raises(macho_link.LinkError, match="Mach-O detached merge metadata"):
        build(False, before_peak - 1)

    allocated = []
    ordered_class = host.OrderedSymbolDefinitions

    class TrackedOrdered(ordered_class):
        def __init__(self):
            allocated.append(True)
            super().__init__()

    with monkeypatch.context() as m:
        m.setattr(host, "OrderedSymbolDefinitions", TrackedOrdered)
        with pytest.raises(macho_link.LinkError, match="Mach-O detached merge metadata"):
            build(True, after_peak - 1)
    assert allocated == []

    # If the exact archive census were to change, insertion must refuse
    # before a new unique provenance owner escapes the admitted capacity.
    original_accumulate = macho_exec._accumulate_external_symbol_state

    def missing_census(symbols, defined, undefined):
        original_accumulate(symbols, defined, undefined)
        defined.discard("_weak_only_0")

    with monkeypatch.context() as m:
        m.setattr(macho_exec, "_accumulate_external_symbol_state", missing_census)
        with pytest.raises(macho_link.LinkError, match="external definition census changed"):
            host.prepare_executable_from_paths(paths, archives=(archive,), compact_budget=_budget(64_000_000))

    # Losing strong definitions were never silently discarded by the old
    # owner lookup; the shared placement must still reject them in both paths.
    bad_dir = tmp_path / "duplicate-strong"
    bad_dir.mkdir()
    bad_paths, bad_archive = _borrowed_name_inputs(
        bad_dir, count=3, references=8, weak_groups=2, duplicate_strong=True,
    )
    for ordered in (False, True):
        with monkeypatch.context() as m:
            if not ordered:
                m.setattr(host, "_ordered_provenance_admitted", lambda *_: False)
            with pytest.raises(macho_link.LinkError, match="duplicate definition"):
                host.prepare_executable_from_paths(bad_paths, archives=(bad_archive,), compact_budget=_budget(64_000_000))


@pytest.mark.parametrize("name", ("_local", "_é" * 40, "_λ" * 40, "_𐍈" * 40, "_\udcff" * 40))
def test_local_collision_name_bound_covers_wide_unicode(name):
    from pcc.backend import macho_host_prepare as host
    ledger = host._Ledger(_budget())
    suffix = "$link1234$1234567890123456"
    bound = host._collision_rename_name_bytes(name, len(suffix), ledger)
    assert bound >= ledger.rounded(sys.getsizeof(name + suffix))
    assert bound >= ledger.rounded(sys.getsizeof("") + len(name) + 64)


@pytest.mark.parametrize("external_collision", (False, True))
def test_distinct_local_names_need_no_new_spelling_or_map_entry(tmp_path, monkeypatch, external_collision):
    """Many genuine local definitions, only a handful of actual collision owners."""
    import hashlib
    from pcc.backend import macho_host_prepare as host

    paths, archive = _borrowed_name_inputs(tmp_path, count=6, references=16, unique_locals=512,
                                         local_suffix="x" * 2048, external_local_collision=external_collision)
    census, placement, actual_collisions = [], [], []
    original_read = host._read_descriptor
    original_archive = host._archive_descriptor
    original_keep = host._Ledger.keep
    original_renames = macho_link._local_symbol_renames
    original_census = host._local_collision_census

    def read(path, ledger):
        descriptor = original_read(path, ledger)
        census.append(_observe_descriptor(descriptor, ledger))
        return descriptor

    def read_archive(raw, index, ledger):
        descriptor = original_archive(raw, index, ledger)
        census.append(_observe_descriptor(descriptor, ledger))
        return descriptor

    def keep(ledger, amount, *, label="Mach-O retained preparation owners"):
        if label == "Mach-O detached merge metadata":
            placement.append((ledger.retained, amount))
        return original_keep(ledger, amount, label=label)

    def renames(tables, admit_collision=None):
        result = original_renames(tables, admit_collision=admit_collision)
        actual_collisions.append((sum(map(len, result)), "_shared_local" in result[0]))
        return result

    def build(limit):
        budget = _budget(limit)
        census.clear()
        placement.clear()
        actual_collisions.clear()
        with monkeypatch.context() as m:
            m.setattr(host, "_read_descriptor", read)
            m.setattr(host, "_archive_descriptor", read_archive)
            m.setattr(host._Ledger, "keep", keep)
            m.setattr(macho_link, "_local_symbol_renames", renames)
            view = host.prepare_executable_from_paths(paths, archives=(archive,), compact_budget=budget)
        image = macho_exec.link_prepared_executable(view, compact_budget=budget)
        _, _, old = _reference_placement_amounts(census, budget, exact_local_collisions=False)
        _, _, new = _reference_placement_amounts(census, budget)
        retained, admitted = placement[0]
        assert admitted == new and actual_collisions == [(7, external_collision)]
        return image, retained + old, retained + new

    baseline, old_peak, new_peak = build(128_000_000)
    print(f"actual PCO/archive collision owners=7 old_peak={old_peak} new_peak={new_peak} "
          f"image_sha256={hashlib.sha256(baseline).hexdigest()}")
    assert old_peak - new_peak > 2_000_000
    tight, _, _ = build(old_peak - 1)
    assert tight == baseline
    eager_budget = _budget(128_000_000)
    eager = macho_exec.prepare_executable_object(
        [native.decode_packed_native_object(Path(path).read_bytes()) for path in paths],
        archives=(archive,), _consume_inputs=True, _source_view=True, compact_budget=eager_budget,
    )
    assert macho_exec.link_prepared_executable(eager, compact_budget=eager_budget) == baseline

    # Independent owner checks: reject a falsified collision census before
    # the unaffordable candidate is allocated (the callback must run first).
    def undercount(*args):
        count, name_bytes = original_census(*args)
        return count - 1, name_bytes

    def undercount_bytes(*args):
        count, name_bytes = original_census(*args)
        return count, name_bytes - 1

    def overcount(*args):
        count, name_bytes = original_census(*args)
        return count + 1, name_bytes

    for incorrect in (undercount, undercount_bytes, overcount):
        with monkeypatch.context() as m:
            m.setattr(host, "_local_collision_census", incorrect)
            with pytest.raises(macho_link.LinkError, match="local collision census changed"):
                host.prepare_executable_from_paths(paths, archives=(archive,), compact_budget=_budget(128_000_000))
    with pytest.raises(macho_link.LinkError, match="Mach-O detached merge metadata"):
        build(new_peak - 1)
