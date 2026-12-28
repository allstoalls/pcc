"""Host-only integration contracts for file-owned source payload windows."""

from dataclasses import replace
import io
import sys
import tracemalloc
import weakref

import pytest

from pcc.backend import (
    macho_codesign as codesign,
    macho_exec,
    macho_host_output as output,
    macho_host_payload as payloads,
    macho_host_prepare as host,
    macho_obj as obj,
    macho_spec as spec,
    native_object as native,
    precise_stackmap as maps,
)
from tests.python.test_macho_consuming_join import _section_targets
from tests.python.test_macho_owned_output import _factory_budget, _stack_inputs
from tests.python.test_macho_windowed_parity import _write_pcos


def _data(size=4096, *, index=0):
    return obj.Section(
        "__data" + str(index), "__DATA", data=bytes([index + 1]) * size,
        align_log2=3, symbols=(obj.TextSymbol("_main", 0),) if not index else (),
    )


def _row():
    return native._FINAL_LINK_RELOCATION.pack(0, 0, 0, 3, 1, spec.ARM64_RELOC_UNSIGNED)


def _stage(builders, budget, row_builders=None):
    """Use real admission, authenticated anonymous stores and detached metadata.

    Builders avoid retaining an aggregate Section/payload graph in the test.
    The production factory is unchanged; tests may lower its cap only after
    all original parts have been written and retired.
    """
    ledger = host._Ledger(budget)
    rows = host._StagedRelocationRows(len(builders), budget, ledger.keep)
    store = payloads._StagedSectionPayloads(len(builders), budget, ledger.keep)
    descriptors = []
    try:
        for index, build in enumerate(builders):
            section = build()
            descriptors.append(host._StagedSourceSection(
                section.sectname, section.segname, len(section.data),
                section.align_log2, section.flags, section.symbols,
                section.data_in_code, section.zerofill_size, False,
            ))
            # Copy a possible interned builder literal into exclusively owned
            # bytes, then retire the authoring Section before spool admission.
            parts = [bytes(bytearray(section.data))]
            section = None
            ledger.keep(sum(ledger.immutable(len(part)) for part in parts))
            ledger.retained -= store.write_owned_parts(parts)
            rows.write_owned(row_builders[index]() if row_builders else b"")
        return descriptors, rows.seal(), store.seal()
    except BaseException:
        rows.close()
        store.close()
        raise


def _source(staged, budget):
    descriptors, rows, store = staged
    return native.OwnedMergedSourceView(
        descriptors, compact_budget=budget,
        _row_storage=rows, _payload_storage=store,
    )


def _simple_source(budget):
    return _source(_stage((lambda: _data(),), budget, (_row,)), budget)


def _signature_matches(image, budget):
    signature = codesign.parse_signature(image)
    output.check_signature_verification(image, signature, budget)
    with memoryview(image) as whole, whole[:signature.dataoff] as prefix:
        expected = codesign.build_signature(
            prefix, identifier=signature.identifier,
            exec_seg_base=signature.exec_seg_base,
            exec_seg_limit=signature.exec_seg_limit,
            exec_seg_flags=signature.exec_seg_flags,
        )
    assert image[signature.dataoff:] == expected


def test_source_validation_fits_one_window_below_aggregate_payload_bytes(monkeypatch):
    budget = _factory_budget()
    budget.retained_bytes = 137
    staged = _stage(tuple(lambda i=i: _data(65536, index=i) for i in range(8)), budget)
    descriptors, rows, store = staged
    assert store.logical_bytes == 8 * 65536
    assert all(type(section) is host._StagedSourceSection for section in descriptors)
    assert all(not hasattr(section, "data") for section in descriptors)
    budget.limit_bytes = 256 * 1024
    assert store.max_window_bytes < budget.limit_bytes < store.logical_bytes
    metadata_calls, payload_calls, admissions = [], [], []
    names = native._validate_source_section_names
    section_rows = native._final_section_rows
    validate = native._validate_section
    check = budget.check_peak

    def metadata(section, *args):
        assert not hasattr(section, "data")
        assert store.read_bytes == store.active_bytes == 0
        metadata_calls.append(section.sectname)
        return names(section, *args)

    def layout(sections, data, *args, **kwargs):
        assert data is None
        assert kwargs["payload_sizes"] == (65536,) * 8
        assert store.read_bytes == store.active_bytes == 0
        return section_rows(sections, data, *args, **kwargs)

    def checked(section, **kwargs):
        assert type(section.data) is bytes and len(section.data) == 65536
        assert store.active_bytes == store.backing_bytes(len(payload_calls))
        assert budget.retained_bytes > store.active_bytes
        payload_calls.append(section.sectname)
        return validate(section, **kwargs)

    def admitted(raw, *, records=0, entries=0, label="stack-map"):
        admissions.append((label, raw + budget.retained_bytes))
        return check(raw, records=records, entries=entries, label=label)

    monkeypatch.setattr(native, "_validate_source_section_names", metadata)
    monkeypatch.setattr(native, "_final_section_rows", layout)
    monkeypatch.setattr(native, "_validate_section", checked)
    monkeypatch.setattr(budget, "check_peak", admitted)
    source = _source(staged, budget)
    try:
        assert metadata_calls == payload_calls == ["__data" + str(i) for i in range(8)]
        assert len([label for label, _ in admissions
                    if label == "Mach-O source payload validation replay"]) == 8
        assert max(amount for _, amount in admissions) < budget.limit_bytes
        assert source._source_sections == ()
        assert source._payloads == [b""] * 8
        assert source._raw_relocations == [b""] * 8
        assert store.read_bytes == store.logical_bytes and store.consumed == 0
        assert store.active_bytes == rows.active_bytes == 0
        assert budget.retained_bytes == 137
    finally:
        host.close_staged_source_rows(source)


def test_source_replay_refusal_precedes_payload_allocation_and_closes_both_stores(monkeypatch):
    budget = _factory_budget()
    budget.retained_bytes = 137
    staged = _stage((lambda: _data(4097),), budget)
    _, rows, store = staged
    files = (rows.stream, store.stream)
    allocations = []
    original_buffer, check = io.BytesIO, budget.check_peak

    class Buffer(original_buffer):
        def __init__(self, initial):
            allocations.append(len(initial))
            super().__init__(initial)

    def reject(raw, *, records=0, entries=0, label="stack-map"):
        if label == "Mach-O source payload validation replay":
            budget.limit_bytes = raw + budget.retained_bytes - 1
        return check(raw, records=records, entries=entries, label=label)

    monkeypatch.setattr(payloads.io, "BytesIO", Buffer)
    monkeypatch.setattr(budget, "check_peak", reject)
    with pytest.raises(maps.PreciseStackMapError, match="source payload validation replay"):
        _source(staged, budget)
    assert allocations == [0]  # only the preceding empty row replay
    assert store.read_bytes == 0
    assert all(file.closed for file in files)
    assert rows.stream is store.stream is None
    assert budget.retained_bytes == 137


@pytest.mark.parametrize("phase", [
    "Mach-O staged name validation", "Mach-O retained preparation owners",
    "Mach-O staged numeric index construction",
])
def test_staged_symbol_budget_rejects_before_allocation(monkeypatch, phase):
    budget = _factory_budget()
    budget.retained_bytes = 137
    staged = _stage((lambda: _data(),), budget)
    _, rows, store = staged
    check = budget.check_peak

    def refuse(raw, *, records=0, entries=0, label="stack-map"):
        if label == phase:
            budget.limit_bytes = raw + budget.retained_bytes - 1
        return check(raw, records=records, entries=entries, label=label)

    def unexpected(*args):
        pytest.fail("allocated beyond the admitted symbol phase")

    monkeypatch.setattr(budget, "check_peak", refuse)
    if phase == "Mach-O staged name validation":
        monkeypatch.setattr(native, "_validate_source_section_names", unexpected)
    if phase != "Mach-O staged numeric index construction":
        monkeypatch.setattr(native, "_final_symbol_rows", unexpected)
    else:
        original = native._final_symbol_rows
        def rows_built(*args):
            result = original(*args)
            assert result
            return result
        monkeypatch.setattr(native, "_final_symbol_rows", rows_built)
    with pytest.raises(maps.PreciseStackMapError, match=phase):
        _source(staged, budget)
    assert store.read_bytes == 0
    assert rows.stream is store.stream is None
    assert budget.retained_bytes == 137


def test_staged_symbol_validation_retires_names_before_index_build(monkeypatch):
    budget = _factory_budget()
    symbols = tuple(obj.TextSymbol("_alias" + str(i), 0) for i in range(1024))
    staged = _stage((lambda: replace(_data(), symbols=symbols),), budget)
    # Enough for the rows and index, but not another concurrent name table.
    budget.limit_bytes = 9 * 1024 * 1024 // 4
    original_names = native._validate_source_undefined_names
    original_rows = native._final_symbol_rows
    references = []

    def validate(names, seen):
        original_names(names, seen)
        references.append(weakref.ref(seen))

    def build(*args):
        assert len(references) == 1 and references[0]() is None
        return original_rows(*args)

    monkeypatch.setattr(native, "_validate_source_undefined_names", validate)
    monkeypatch.setattr(native, "_final_symbol_rows", build)
    source = _source(staged, budget)
    try:
        assert [row["name"] for row in source.symbols()] == [s.name for s in symbols]
    finally:
        host.close_staged_source_rows(source)


def test_symbol_rows_and_index_each_fit_one_table_allowance():
    """Admission charges one table allowance for each of these two phases."""
    count = 4096
    symbols = tuple(obj.TextSymbol("_alias" + str(i), (1 << 33) + i, external=bool(i % 2))
                    for i in range(count))
    undefined = tuple("_needed" + str(i) for i in range(count))
    allowance = host._Ledger(_factory_budget()).mapping(2 * count)
    tracemalloc.start()
    try:
        rows = native._final_symbol_rows(
            [replace(_data(), symbols=symbols)], undefined, set(), [1 << 34],
        )
        rows_retained, rows_peak = tracemalloc.get_traced_memory()
        tracemalloc.reset_peak()
        index = {row["name"]: position for position, row in enumerate(rows)}
        _, index_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert len(index) == len(rows) == 2 * count
    assert 0 < rows_peak < allowance
    assert 0 < index_peak - rows_retained < allowance


def test_source_recounts_surviving_metadata_before_opening_payload_window(monkeypatch):
    budget = _factory_budget()

    def section():
        return obj.Section(
            "__data", "__DATA", data=b"\0" * (1024 * 1024), align_log2=3,
            symbols=(obj.TextSymbol("_main", 0),) + tuple(
                obj.TextSymbol("_alias" + str(index), 0) for index in range(399)
            ),
        )

    staged = _stage((section,), budget)
    store = staged[2]
    backing = store.backing_bytes(0)
    budget.limit_bytes = 3 * 1024 * 1024 // 2
    admissions, check = [], budget.check_peak

    def admitted(raw, *, records=0, entries=0, label="stack-map"):
        admissions.append((label, raw + budget.retained_bytes))
        return check(raw, records=records, entries=entries, label=label)

    monkeypatch.setattr(budget, "check_peak", admitted)
    source = _source(staged, budget)
    try:
        construction, = [amount for label, amount in admissions
                         if label == "Mach-O retained preparation owners"]
        index_construction, = [amount for label, amount in admissions
                               if label == "Mach-O staged numeric index construction"]
        surviving, = [amount for label, amount in admissions
                      if label == "Mach-O staged source surviving metadata"]
        cache_admission, = [amount for label, amount in admissions
                            if label == "Mach-O staged symbol-name cache"]
        replay, = [amount for label, amount in admissions
                   if label == "Mach-O source payload validation replay"]
        # The cache borrows the canonical strings but adds a tuple after the
        # surviving-metadata census. Size its pointer storage independently.
        cache_bytes = budget._rounded(sys.getsizeof((None,) * len(source.symbols())))
        peak_construction = max(construction, index_construction)
        assert peak_construction < budget.limit_bytes < peak_construction + backing
        assert surviving + cache_bytes <= cache_admission < index_construction
        assert replay == surviving + cache_bytes + backing < budget.limit_bytes
        assert max(amount for _, amount in admissions) < budget.limit_bytes
        assert len(source.symbols()) == 400
        assert source._payloads == [b""]
        assert store.read_bytes == 1024 * 1024 and store.active_bytes == 0
    finally:
        host.close_staged_source_rows(source)


def test_public_payload_copies_are_fresh_charged_and_prevent_owned_consume():
    budget = _factory_budget()
    source = _simple_source(budget)
    store, rows = source._host_payload_store, source._host_row_store
    files = (store.stream, rows.stream)
    section = source.sections()[0]
    first = source.section_data(section)
    second = source.section_data(section)
    assert type(first) is type(second) is bytes
    assert first == second and first is not second
    assert store.public_copy_bytes == 2 * store.backing_bytes(0)
    assert source._payloads == [b""] and store.consumed == 0
    with pytest.raises(native.NativeObjectError, match="transfer requires owned output"):
        source.take_section_data(section)
    pending = [source]
    source = None
    with pytest.raises(macho_exec.LinkError, match="cannot consume staged payloads with public copies"):
        output.link_owned_executable(pending.pop(), compact_budget=budget)
    assert all(file.closed for file in files)
    assert first == second == b"\x01" * 4096


def test_staged_symbol_index_retires_only_under_exclusive_ownership(tmp_path, monkeypatch):
    paths = _stack_inputs(tmp_path, count=3, records=16, data_bytes=64)
    init = output._OwnedOutput.__init__
    observed = []

    def inspect(state, source, budget, *args, **kwargs):
        init(state, source, budget, *args, **kwargs)
        observed.append((len(source._symbol_index), len(source._symbols), state.source_bytes))

    monkeypatch.setattr(output._OwnedOutput, "__init__", inspect)
    images = []
    for aliased in (True, False):
        budget = _factory_budget()
        pending = [host.prepare_executable_from_paths(
            paths, compact_budget=budget, _staged_rows=True,
        )]
        index_alias = pending[0]._symbol_index if aliased else None
        images.append(output.link_owned_executable(pending.pop(), compact_budget=budget))
        index_alias = None

    retained, retired = observed
    assert retained[0] == retained[1] == retired[1] > 0
    assert retired[0] == 0 and retired[2] < retained[2]
    assert images[0] == images[1]
    _signature_matches(images[1], budget)


def test_owned_transfers_retire_prior_backings_and_refuse_next_before_allocation(monkeypatch):
    budget = _factory_budget()
    budget.retained_bytes = 137
    builders = (
        lambda: obj.Section(
            "__text", "__TEXT", data=b"\xc0\x03\x5f\xd6", align_log2=2,
            flags=obj.TEXT_SECTION_FLAGS, symbols=(obj.TextSymbol("_main", 0),),
        ),
        lambda: _data(4097, index=1),
        lambda: _data(8193, index=2),
    )
    source = _source(_stage(builders, budget), budget)
    store, rows = source._host_payload_store, source._host_row_store
    files = (store.stream, rows.stream)
    backings = tuple(store.backing_bytes(index) for index in range(3))
    prior_reads = store.read_bytes
    take, check, original_buffer = output._OwnedOutput.take, budget.check_peak, io.BytesIO
    states, snapshots, admissions, buffers = [], [], [], []

    class Buffer(original_buffer):
        def __init__(self, initial):
            self.initial_size = len(initial)
            super().__init__(initial)
            buffers.append(self)

    def tracked(state, current, section, zerofill):
        index = section["_pcc_source_index"]
        if not states:
            states.append(state)
        assert state is states[0]
        snapshots.append((index, state.known_bytes(), state.extra_raw))
        assert state.extra_raw == snapshots[0][2]
        assert not state.views and not state.buffers
        assert all(buffer.closed for buffer in buffers)
        if index == 2:
            budget.limit_bytes = state.known_bytes() + backings[index] + budget.retained_bytes - 1
        result = take(state, current, section, zerofill)
        assert state.extra_raw == snapshots[-1][2] + backings[index]
        return result

    def admitted(raw, *, records=0, entries=0, label="stack-map"):
        if label == "Mach-O owned source payload transfer":
            index, known, _extra = snapshots[-1]
            assert raw == known + backings[index]
            admissions.append(raw + budget.retained_bytes)
        return check(raw, records=records, entries=entries, label=label)

    monkeypatch.setattr(output._OwnedOutput, "take", tracked)
    monkeypatch.setattr(budget, "check_peak", admitted)
    monkeypatch.setattr(payloads.io, "BytesIO", Buffer)
    pending = [source]
    source = None
    with pytest.raises(macho_exec.LinkError, match="Mach-O owned source payload transfer"):
        output.link_owned_executable(pending.pop(), compact_budget=budget)
    assert [index for index, _known, _extra in snapshots] == [0, 1, 2]
    assert admissions == [known + backings[index] + 137
                          for index, known, _extra in snapshots]
    assert admissions[-1] == budget.limit_bytes + 1
    assert all(amount <= budget.limit_bytes for amount in admissions[:-1])
    sizes = [buffer.initial_size for buffer in buffers]
    assert sizes.count(4) == sizes.count(4097) == 2
    assert 8193 not in sizes
    assert store.consumed == 2 and store.read_bytes - prior_reads == 4 + 4097
    assert states[0].extra_raw == snapshots[0][2]
    assert not states[0].views and not states[0].buffers
    assert all(buffer.closed for buffer in buffers)
    assert all(file.closed for file in files)
    assert rows.stream is store.stream is None
    assert budget.retained_bytes == 137


@pytest.mark.parametrize("first_kind", ("payload", "row"))
def test_source_accessor_budget_refusal_closes_both_files_in_either_direction(first_kind):
    budget = _factory_budget()
    source = _simple_source(budget)
    store, rows = source._host_payload_store, source._host_row_store
    files = (store.stream, rows.stream)
    section = source.sections()[0]
    if first_kind == "payload":
        escaped = source.section_data(section)
        accessor = source.compact_relocation_rows
        backing, label = rows.backing_bytes(0), "public staged row copy"
        bound = source._host_row_copy_bound
    else:
        escaped = source.compact_relocation_rows(section)
        accessor = source.section_data
        backing, label = store.backing_bytes(0), "public staged payload copy"
        bound = source._host_payload_copy_bound
    public = store.public_copy_bytes + rows.public_copy_bytes
    assert public > 0
    budget.limit_bytes = bound + public + backing - 1
    with pytest.raises(maps.PreciseStackMapError, match=label):
        accessor(section)
    assert escaped
    assert all(file.closed for file in files)
    assert rows.stream is store.stream is None
    assert source._host_payload_store is source._host_row_store is None
    assert source._payloads == source._raw_relocations == []


def test_staged_malformed_stackmap_preserves_canonical_validation_error(monkeypatch):
    def text():
        return obj.Section(
            "__text", "__TEXT", data=b"\xc0\x03\x5f\xd6", align_log2=2,
            flags=obj.TEXT_SECTION_FLAGS, symbols=(obj.TextSymbol("_main", 0),),
        )

    def malformed():
        return obj.Section(
            "__pcc_stackmaps", "__DATA", data=b"bad stack-map wire data" * 4,
            align_log2=3, flags=obj.PCC_STACKMAP_SECTION_FLAGS,
        )

    with pytest.raises(native.NativeObjectError) as ordinary:
        native._validate_source_sections((text(), malformed()), ())
    assert str(ordinary.value) == "invalid __pcc_stackmaps payload: bad pcc stack-map magic"
    budget = _factory_budget()
    staged = _stage((text, malformed), budget)
    files = (staged[1].stream, staged[2].stream)
    scan, visits = obj._scan_stack_map_section, []

    def checked(data, **kwargs):
        visits.append(len(data))
        assert type(data) is bytes and data.startswith(b"bad")
        assert kwargs["compact_budget"].payload is data
        return scan(data, **kwargs)

    monkeypatch.setattr(obj, "_scan_stack_map_section", checked)
    with pytest.raises(native.NativeObjectError) as actual:
        _source(staged, budget)
    assert str(actual.value) == str(ordinary.value)
    assert visits == [len(b"bad stack-map wire data" * 4)]
    assert all(file.closed for file in files)


def test_source_validation_payload_alias_fails_closed_for_both_stores(monkeypatch):
    budget = _factory_budget()
    budget.retained_bytes = 137
    staged = _stage((lambda: _data(),), budget, (_row,))
    files = (staged[1].stream, staged[2].stream)
    validate, escaped = native._validate_section, []

    def retain(section, **kwargs):
        escaped.append(section.data)
        return validate(section, **kwargs)

    monkeypatch.setattr(native, "_validate_section", retain)
    try:
        with pytest.raises(maps.PreciseStackMapError, match="payload window has escaped aliases"):
            _source(staged, budget)
        assert escaped == [b"\x01" * 4096]
        assert all(file.closed for file in files)
        assert staged[1].stream is staged[2].stream is None
        assert budget.retained_bytes == 137
    finally:
        escaped.clear()


def test_staged_unknown_symbol_reaches_canonical_relocation_validation(monkeypatch):
    unknown = obj.Relocation(0, "_missing", spec.ARM64_RELOC_UNSIGNED, False, 3)
    with pytest.raises(native.NativeObjectError) as ordinary:
        native._validate_source_sections((replace(_data(), relocations=(unknown,)),), ())
    budget = _factory_budget()
    staged = _stage((lambda: _data(),), budget, (_row,))
    files = (staged[1].stream, staged[2].stream)
    logical, validate, visits = host._logical_staged_rows, native._validate_source_section_relocations, []

    def unknown_rows(*args):
        # The authentic compact row is valid. Inject at the logical factory
        # boundary to prove the staged path does not bypass name validation.
        for relocation in logical(*args):
            yield replace(relocation, symbol="_missing")

    def checked(section, *args):
        visits.append(section.sectname)
        return validate(section, *args)

    monkeypatch.setattr(host, "_logical_staged_rows", unknown_rows)
    monkeypatch.setattr(native, "_validate_source_section_relocations", checked)
    with pytest.raises(native.NativeObjectError) as actual:
        _source(staged, budget)
    assert str(actual.value) == str(ordinary.value) == "relocation targets unknown symbol '_missing'"
    assert visits == ["__data0"]
    assert all(file.closed for file in files)


def test_owned_image_and_signature_keep_later_payload_after_dropped_descriptor(monkeypatch):
    builders = (
        lambda: obj.Section("__text", "__TEXT", data=b"\xc0\x03\x5f\xd6", align_log2=2,
                    flags=obj.TEXT_SECTION_FLAGS, symbols=(obj.TextSymbol("_main", 0),)),
        lambda: obj.Section("__compact_unwind", "__LD", data=b"\0" * 32, align_log2=3,
                    flags=obj.COMPACT_UNWIND_SECTION_FLAGS,
                    relocations=(obj.Relocation(0, "_main", spec.ARM64_RELOC_UNSIGNED, False, 3),)),
        lambda: obj.Section("__data", "__DATA", data=b"\0" * 16, align_log2=3,
                    relocations=(obj.Relocation(8, "_main", spec.ARM64_RELOC_UNSIGNED, False, 3),)),
    )
    expected = macho_exec.link_prepared_executable(
        native.OwnedMergedSourceView(tuple(build() for build in builders)),
        compact_budget=_factory_budget(),
    )
    budget = _factory_budget()
    source = _source(_stage(builders, budget, (
        lambda: b"", _row,
        lambda: native._FINAL_LINK_RELOCATION.pack(8, 0, 0, 3, 1, spec.ARM64_RELOC_UNSIGNED),
    )), budget)
    store = source._host_payload_store
    payload_file = store.stream
    section_names = [section["sectname_str"] for section in source.sections()]
    dropped, later = section_names.index("__compact_unwind"), section_names.index("__data")
    assert dropped < later
    take, indices, phases = payloads._StagedSectionPayloads.take, [], []

    def tracked(store, index, **kwargs):
        indices.append(index)
        return take(store, index, **kwargs)

    monkeypatch.setattr(payloads._StagedSectionPayloads, "take", tracked)
    def phase(event, **_fields):
        phases.append(event)
        if event == "relocations_end":
            assert store.stream is None and payload_file.closed
            assert store.consumed == 2

    pending = [source]
    source = None
    actual = output.link_owned_executable(
        pending.pop(), compact_budget=budget, _phase_callback=phase,
    )
    assert actual == expected
    assert dropped not in indices and later in indices
    assert indices == [0, later]
    assert "relocations_begin" in phases
    assert "__compact_unwind" not in {
        section["sectname_str"] for section in spec.parse_object(actual).sections()
    }
    _signature_matches(actual, budget)


def test_section_target_normalization_starts_fresh_for_validation_copy_and_final_replay(tmp_path, monkeypatch):
    paths = _write_pcos(tmp_path, _section_targets())
    patch, calls, phase = host._patch_section_targets, [], ["validation"]

    def tracked(data, rows, addresses, order):
        fields = [(offset, 1 << length, addresses[order[number - 1]])
                  for offset, number, _pc, length, external, kind
                  in native._FINAL_LINK_RELOCATION.iter_unpack(rows)
                  if not external and kind != spec.ARM64_RELOC_ADDEND]
        before = tuple(int.from_bytes(data[offset:offset + width], "little")
                       for offset, width, _base in fields)
        patch(data, rows, addresses, order)
        after = tuple(int.from_bytes(data[offset:offset + width], "little")
                      for offset, width, _base in fields)
        assert after == tuple(value + field[2] for value, field in zip(before, fields))
        calls.append((phase[0], before, after))

    monkeypatch.setattr(host, "_patch_section_targets", tracked)
    budget = _factory_budget()
    source = host.prepare_executable_from_paths(paths, compact_budget=budget, _staged_rows=True)
    target = next(section for section in source.sections() if section["sectname_str"] == "__data")
    phase[0] = "copy"
    first, second = source.section_data(target), source.section_data(target)
    assert first == second and first is not second
    host.close_staged_source_rows(source)
    source = None
    phase[0] = "fresh validation"
    fresh_budget = _factory_budget()
    source = host.prepare_executable_from_paths(paths, compact_budget=fresh_budget, _staged_rows=True)
    target = next(section for section in source.sections() if section["sectname_str"] == "__data")
    phase[0] = "final replay"
    # This intentionally unresolved target is a preparation contract. Exercise
    # the same final owner transfer used by executable linking without asking
    # the linker to accept an unsupported unresolved section-target relocation.
    state = output._OwnedOutput(source, fresh_budget, ())
    actual = None
    try:
        actual = state.take(source, target, False)
        assert bytes(actual) == first
        assert source._host_payload_store.consumed == 1
    finally:
        actual = None
        state.close()
        host.close_staged_source_rows(source)
    assert [point for point, _, _ in calls] == [
        "validation", "copy", "copy", "fresh validation", "final replay",
    ]
    assert all(before == calls[0][1] and after == calls[0][2] for _, before, after in calls)
    assert calls[0][1] != calls[0][2]


def test_staged_source_stackmap_record_visits_are_bounded_through_final_replay(tmp_path, monkeypatch):
    # The three walks below are the v2 compact-budget contract, not v3
    # runtime-table validation accounting. Select the measured format.
    monkeypatch.setenv(maps.PRECISE_STACKMAP_FORMAT_ENV, "2")
    records, count = 32, 2
    paths = _stack_inputs(tmp_path, count=count, records=records, data_bytes=64)
    budget = _factory_budget()
    pending = [host.prepare_executable_from_paths(paths, compact_budget=budget, _staged_rows=True)]
    preparation_visits = budget.record_visits
    # Merge rewrites each record once. Source-view structural validation and
    # fresh backing replay must not introduce additional record walks.
    assert preparation_visits == records * count
    actual = output.link_owned_executable(pending.pop(), compact_budget=budget)
    # Final-image validation performs one structural and one semantic pass.
    assert budget.record_visits == 3 * records * count
    _signature_matches(actual, budget)


@pytest.mark.parametrize("count", [16, 64, 256])
def test_staged_text_rechecks_packed_fields_without_expanding_extern_rows(monkeypatch, count):
    def section():
        return obj.Section(
            "__text", "__TEXT", data=b"\x00\x00\x00\x94" * count,
            align_log2=2, flags=obj.TEXT_SECTION_FLAGS,
            symbols=(obj.TextSymbol("_main", 0),),
        )

    def rows():
        return b"".join(native._FINAL_LINK_RELOCATION.pack(
            index * 4, 0, 1, 2, 1, spec.ARM64_RELOC_BRANCH26,
        ) for index in reversed(range(count)))

    def reject_expansion(*args, **kwargs):
        pytest.fail("plain text validation should not expand extern records")

    budget = _factory_budget()
    staged = _stage([section], budget, [rows])
    monkeypatch.setattr(host, "_raw_row_dicts", reject_expansion)
    source = _source(staged, budget)
    try:
        assert source.compact_relocation_rows(source.sections()[0]) == rows()
    finally:
        host.close_staged_source_rows(source)


@pytest.mark.parametrize("field,value", [
    (0, 0), (0, 2), (0, 8), (1, 1), (2, 2), (2, 0), (3, 3), (4, 0), (5, 255),
])
def test_staged_bad_text_row_retains_reference_error(monkeypatch, field, value):
    def section():
        return obj.Section(
            "__text", "__TEXT", data=b"\x00\x00\x00\x94" * 2,
            align_log2=2, flags=obj.TEXT_SECTION_FLAGS,
            symbols=(obj.TextSymbol("_main", 0),),
        )

    def rows():
        fields = [4, 0, 1, 2, 1, spec.ARM64_RELOC_BRANCH26]
        fields[field] = value
        pack = native._FINAL_LINK_RELOCATION.pack
        return pack(0, 0, 1, 2, 1, spec.ARM64_RELOC_BRANCH26) + pack(*fields)

    def failure():
        budget = _factory_budget()
        with pytest.raises((native.NativeObjectError, host.link.LinkError)) as error:
            _source(_stage([section], budget, [rows]), budget)
        assert budget.retained_bytes == 0
        return type(error.value), str(error.value)

    with monkeypatch.context() as patch:
        patch.setattr(host, "_plain_text_rows", lambda *args: False)
        reference = failure()
    assert failure() == reference


def test_staged_index_admission_retires_row_construction_allowance(monkeypatch):
    """The old two-table check is larger than the real two-phase reservation."""
    def section():
        return replace(_data(), symbols=tuple(
            obj.TextSymbol("_owned_" + str(i), 0, external=bool(i % 2))
            for i in range(8192)
        ))

    def run(limit=None):
        budget = _factory_budget()
        staged = _stage((section,), budget)
        if limit is not None:
            budget.limit_bytes = limit
        charges = {}
        check = budget.check_peak

        def observe(raw, *, records=0, entries=0, label="stack-map"):
            charges[label] = max(charges.get(label, 0), raw + budget.retained_bytes)
            if label == "Mach-O retained preparation owners":
                # Actual production locals, not reconstructed fake symbol counts.
                frame = sys._getframe(3).f_locals
                if "symbol_table" in frame:
                    charges["previous_two_table"] = (
                        frame["metadata_bytes"] + 2 * frame["symbol_table"]
                        + budget._set_bytes(len(frame["weak_undefined"])) + budget.retained_bytes
                    )
            if label == "Mach-O staged numeric index construction":
                frame = sys._getframe(2).f_locals
                assert "symbol_index" not in frame
                assert len(frame["symbol_rows"]) == 8192
                assert frame["weak_names"] is None
            return check(raw, records=records, entries=entries, label=label)

        # The cap is set only after real staging; the original reservations
        # and read/replay/hash validation remain in force.
        monkeypatch.setattr(budget, "check_peak", observe)
        view = _source(staged, budget)
        try:
            rows = tuple(tuple(sorted(row.items())) for row in view.symbols())
            return charges, rows
        finally:
            host.close_staged_source_rows(view)

    first, expected = run()
    previous = first.pop("previous_two_table")
    peak = max(first.values())
    assert peak < previous, (peak, previous)
    second, actual = run(peak)
    assert second["previous_two_table"] == previous
    assert actual == expected
    assert len(actual) == 8192
