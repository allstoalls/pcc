"""Static-link core: merge pcc's objects, resolve symbols, fix relocations.

LINK-P1-MACHO-LINK-STATIC, first slice. The row's engine is symbol
resolution + section merging + layout + relocation application; the
*executable container* (dyld surface, stubs, GOT, entry point) is
LINK-P1-MACHO-LINK-DYLD. This module implements the engine and proves it in
the shape where it can be proven on its own: relocatable linking, the job
`ld -r` does.

What it does, per `ld -r` semantics verified against the real thing:

- sections merge by (segname, sectname), each input's payload appended at its
  own alignment; segment ordering follows the same __TEXT-before-__DATA rule
  the assembler driver uses, since it decides every symbol's address
- defined symbols keep their identity and get their merged address; a symbol
  undefined in one input and defined in another is *resolved* — it leaves the
  undefined list and the relocation now targets the defined symbol
- relocations keep their type and extern bit, shift `r_address` by the
  input's offset within the merged section, and re-point at the merged symbol
  table; ARM64_RELOC_ADDEND companions are folded on read and re-emitted on
  write, so the addend travels with the relocation it modifies
- LC_DATA_IN_CODE ranges move with their owning instruction section instead
  of disappearing or retaining stale pre-merge addresses

Fail closed: a duplicate definition, an unsupported section, or a relocation
against a symbol no input defines or declares raises `LinkError`. A linker
that guesses produces a binary that crashes far from the mistake.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from pcc.unsafe import abi_constant, load_i8, load_i32, load_i64

from . import macho_spec as spec
from .indexed_phase_timing import (
    CoarsePhaseTiming,
    native_macho_merge_timing_enabled,
)
from .macho_obj import (
    DataInCodeRegion,
    MachOEmitError,
    Relocation,
    Section,
    TextSymbol,
    new_relocation,
    new_text_symbol,
)
from .macho_parallel import (
    OrderedSymbolDefinitions,
    ParallelLinkError,
    SymbolDefinition,
    cpu_bound_link_jobs,
    ordered_parallel_map,
)
from .native_object import (
    NativeObject,
    NativeObjectError,
    OwnedMergedSourceView,
    NativeSection,
    NativeSymbol,
    NativeObjectView,
    PackedNativeObject,
    PackedNativeSection,
    PackedNativeSymbol,
    is_native_object_bytes,
    ordered_macho_text_targets,
    _NATIVE_PAYLOAD_READS,
    _decode_index,
    _packed_relocation_fields_at,
    _packed_relocation_sort_indices,
    _packed_section_target_relocations,
    _relocation_fields_at,
)
from .precise_stackmap import (
    RUNTIME_TABLE_VERSION,
    PreciseStackMapError,
    _scan_stack_map_payload,
    function_id as stack_map_function_id,
    merge_stack_map_payloads,
    precise_stackmap_runtime_format,
    rescope_stack_map_function,
    transcode_runtime_table,
)


_U64_MASK = (1 << 64) - 1  # computed, NOT a literal: see M5-SELFHOST-BIG-INT-LITERAL


class LinkError(Exception):
    """The link job is outside what this linker proves."""


# A real PEP 604 union.  This was once a *string*, to dodge a self-host gap:
# pcc1 could not evaluate `|` between class objects, so the module-level alias
# made the owned linker unimportable.  Both halves of that gap are now
# implemented -- the runtime evaluates the union, and `type_infer` records a
# module-level union alias instead of leaving a phantom `ClassType(alias)`.
# The string form was actively harmful: `isinstance(value, bytes)` inside
# `_coerce_link_object` compiled against that phantom class and answered False
# for real bytes, so a self-hosted link rejected its own archive members.
LinkInput = (
    bytes | NativeObject | NativeObjectView | PackedNativeObject
    | spec.MachOObject
)


def _coerce_link_object(value: LinkInput, input_index: int):
    """Normalize one explicitly typed input exactly once.

    Raw bytes are the external Mach-O boundary.  The pcc-native codec is a
    cache/process transport, not another platform object encoding, so callers
    must decode it to ``NativeObject`` before entering this API.  Keeping that
    distinction explicit prevents a mislabeled ``--object`` input from being
    accepted merely because its bytes happen to carry pcc's private magic.
    """
    try:
        if isinstance(value, NativeObjectView):
            return value
        if isinstance(value, PackedNativeObject):
            return value
        if isinstance(value, NativeObject):
            # Keep pcc's already-validated indexed representation intact.
            # Expanding it to NativeObjectView eagerly copied every payload
            # and materialised Mach-O-shaped dicts for every symbol and raw
            # relocation before the linker converted them back to indexed
            # NativeObject records at the output boundary.
            return value
        if isinstance(value, spec.MachOObject):
            obj = value
        elif not isinstance(value, bytes):
            raise LinkError(
                f"input {input_index} is neither Mach-O nor a pcc-native object"
            )
        elif is_native_object_bytes(value):
            raise LinkError(
                f"input {input_index} contains encoded pcc-native bytes; "
                "decode it explicitly before linking"
            )
        else:
            obj = spec.parse_object(value)
        return obj
    except (NativeObjectError, spec.MachOFormatError) as exc:
        raise LinkError(f"input {input_index} is not a valid object: {exc}") from exc


@dataclass
class _MergedSection:
    segname: str
    sectname: str
    flags: int
    align_log2: int = 0
    data: bytes | bytearray = field(default_factory=bytearray)
    data_parts: list[bytes | bytearray] = field(default_factory=list)
    data_size: int = 0
    symbols: list[TextSymbol] = field(default_factory=list)
    relocations: list[Relocation] = field(default_factory=list)
    data_in_code: list[DataInCodeRegion] = field(default_factory=list)
    zerofill_size: int = 0
    # The leading ``proven_relocations`` records came from packed inputs whose
    # decode already validated every record against the input section, and
    # the merge kept each record in range and on its instruction grid.  The
    # prefix closes at the first input that is not such a source.
    proven_relocations: int = 0
    proven_prefix_open: bool = True
    proven_includes_data: bool = False
    ordered_text_only: bool = True


@dataclass(frozen=True)
class _InspectedLinkInput:
    obj: object
    symbols: object
    # Relocated symbols. The merge asks only about assembler-local
    # temporaries, so a Mach-O input lists no other symbol here.
    relocation_target_indices: frozenset[int]
    section_addrs: tuple[int, ...] = ()
    # One-based Mach-O code sections proven by ``ordered_macho_text_targets``.
    ordered_text_sections: frozenset[int] = frozenset()
    # (name, provenance) of each external definition, in symbol order.
    definitions: tuple = ()


# Each accessor tests the concrete classes one at a time.  A tuple isinstance
# narrows to a union, and pcc1 cannot pick a field offset for a union: every
# ``symbol.section_index`` became a dynamic getattr -- 9% of a Stage2 link
# (_symbol_type alone 2%).  Packed inputs come first: they are what the owned
# link consumes. A parsed Mach-O row is a plain dict, which one exact type
# test settles before either class is tried.


_N_WEAK_REF = spec.N_WEAK_REF
_N_WEAK_DEF = spec.N_WEAK_DEF
# Mach-O assembler-local temporaries are spelled with one of these.
_TEMPORARY_PREFIXES = ("l", "L")


def _symbol_is_weak_reference(symbol) -> bool:
    if type(symbol) is dict:
        return bool(symbol["n_desc"] & _N_WEAK_REF)
    if isinstance(symbol, PackedNativeSymbol):
        return symbol.weak_reference
    if isinstance(symbol, NativeSymbol):
        return symbol.weak_reference
    return bool(symbol["n_desc"] & spec.N_WEAK_REF)


def _symbol_is_weak_definition(symbol) -> bool:
    if type(symbol) is dict:
        return bool(symbol["n_desc"] & _N_WEAK_DEF)
    if isinstance(symbol, PackedNativeSymbol):
        return symbol.weak_definition
    if isinstance(symbol, NativeSymbol):
        return symbol.weak_definition
    return bool(symbol["n_desc"] & spec.N_WEAK_DEF)


def _symbol_name(symbol) -> str:
    if type(symbol) is dict:
        return symbol["name"]
    if isinstance(symbol, PackedNativeSymbol):
        return symbol.name
    if isinstance(symbol, NativeSymbol):
        return symbol.name
    return symbol["name"]


def _native_symbol_type(section_index: int, external: bool, private_external: bool) -> int:
    if section_index == 0:
        return spec.N_UNDF | spec.N_EXT
    value = spec.N_SECT
    if external:
        value |= spec.N_EXT
    if private_external:
        value |= spec.N_PEXT
    return value


def _symbol_type(symbol) -> int:
    if type(symbol) is dict:
        return symbol["n_type"]
    if isinstance(symbol, PackedNativeSymbol):
        return _native_symbol_type(
            symbol.section_index, symbol.external, symbol.private_external
        )
    if isinstance(symbol, NativeSymbol):
        return _native_symbol_type(
            symbol.section_index, symbol.external, symbol.private_external
        )
    return symbol["n_type"]


def _symbol_section_index(symbol) -> int:
    if type(symbol) is dict:
        return symbol["n_sect"]
    if isinstance(symbol, PackedNativeSymbol):
        return symbol.section_index
    if isinstance(symbol, NativeSymbol):
        return symbol.section_index
    return symbol["n_sect"]


def _section_key(section) -> tuple[str, str]:
    if isinstance(section, PackedNativeSection):
        return section.segname, section.sectname
    if isinstance(section, NativeSection):
        return section.segname, section.sectname
    return section["segname_str"], section["sectname_str"]


def _section_flags(section) -> int:
    if isinstance(section, PackedNativeSection):
        return section.flags
    if isinstance(section, NativeSection):
        return section.flags
    return section["flags"]


def _section_align(section) -> int:
    if isinstance(section, PackedNativeSection):
        return section.align_log2
    if isinstance(section, NativeSection):
        return section.align_log2
    return section["align"]


def _section_size(section) -> int:
    if isinstance(section, PackedNativeSection):
        return section.vm_size
    if isinstance(section, NativeSection):
        return section.vm_size
    return section["size"]


def _native_section_addrs(
    native: NativeObject | PackedNativeObject,
) -> tuple[int, ...]:
    addrs: list[int] = []
    cursor = 0
    for section in native.sections:
        cursor = _align_up(cursor, section.align_log2)
        addrs.append(cursor)
        cursor += section.vm_size
    return tuple(addrs)


def _section_addr(section, section_index: int, addrs: tuple[int, ...]) -> int:
    if isinstance(section, (NativeSection, PackedNativeSection)):
        return addrs[section_index - 1]
    return section["addr"]


def _normalized_section_target_value(
    stored, target_offset, target_addr, target_size, width, target_section_index,
):
    """Shared absolute-first interpretation of a native section target."""
    if target_offset is not None:
        if stored:
            raise NativeObjectError(
                "section-target relocation with target_offset must have "
                "a zero-filled field"
            )
        target_value = target_addr + target_offset
    elif target_addr <= stored < target_addr + target_size:
        target_value = stored
    elif 0 <= stored < target_size:
        target_value = target_addr + stored
    else:
        raise NativeObjectError(
            f"section-target value {stored} is outside section "
            f"{target_section_index}"
        )
    if target_value >= 1 << (width * 8):
        raise NativeObjectError("section-target value does not fit relocation width")
    return target_value


def _native_section_payload(
    native: NativeObject | PackedNativeObject,
    section_index: int,
    addrs: tuple[int, ...],
) -> bytes | bytearray:
    """Return one payload, patching only section-target fields that need it.

    NativeObjectView used to copy *all* input payloads up front.  A section
    target needs the same object-address normalization, but ordinary sections
    can be consumed directly from their immutable bytes.
    """

    section = native.sections[section_index - 1]
    if isinstance(native, PackedNativeObject):
        section_targets = _packed_section_target_relocations(native, section_index - 1)
        source_payload = native.section_data(section_index - 1)
    else:
        section_targets = tuple(
            relocation
            for relocation in section.relocations
            if relocation.target_section_index is not None
        )
        source_payload = section.data
    if not section_targets:
        return source_payload
    payload = bytearray(source_payload)
    for relocation in section_targets:
        if isinstance(native, PackedNativeObject):
            (
                start, _symbol_index, _type, _pcrel, length, _addend,
                target_section_index, _minuend_index, target_offset,
            ) = relocation
        else:
            start = relocation.offset
            length = relocation.length
            target_section_index = relocation.target_section_index
            target_offset = relocation.target_offset
        width = 1 << length
        stored = int.from_bytes(payload[start:start + width], "little")
        assert target_section_index is not None
        target_index = target_section_index - 1
        target_addr = addrs[target_index]
        target_size = native.sections[target_index].vm_size
        target_value = _normalized_section_target_value(
            stored, target_offset, target_addr, target_size, width, target_section_index,
        )
        # pcc's Layer 1 frontend does not lower ``bytearray`` slice assignment
        # yet, and this module must compile under pcc so an installed native
        # pcc1 can link without a host Python. Store the fixed-width field one
        # byte at a time instead.
        field = target_value.to_bytes(width, "little")
        byte_index = 0
        while byte_index < width:
            payload[start + byte_index] = field[byte_index]
            byte_index += 1
    return payload


def _section_payload(
    obj,
    section,
    section_index: int,
    section_addrs: tuple[int, ...],
):
    if isinstance(obj, (NativeObject, PackedNativeObject)):
        return _native_section_payload(obj, section_index, section_addrs)
    return obj.data[section["offset"]:section["offset"] + section["size"]]


def _is_zerofill(section) -> bool:
    return (_section_flags(section) & spec.SECTION_TYPE) in (
        spec.S_ZEROFILL, _S_THREAD_LOCAL_ZEROFILL
    )


# Thread-local zerofill has its own section type; it behaves the same way
# here (vm space, no file payload).
_S_THREAD_LOCAL_ZEROFILL = 0x12

# Merged __TEXT,__text is split into sections of at most this many bytes, at
# input boundaries. One input's code is whole functions, so a boundary never
# falls inside fallthrough code. The executable linker can place a branch
# thunk island only between output sections, and AArch64 b/bl reach +-128
# MiB, so a single merged __text larger than that left call sites in its
# middle out of reach of every island. Keep this below the executable
# linker's island span.
_TEXT_KEY = ("__TEXT", "__text")


def _is_text_chunk_key(key: tuple[str, str]) -> bool:
    """__TEXT,__text and the numbered chunks it is split into."""
    return key[0] == "__TEXT" and key[1].startswith("__text")
_TEXT_CHUNK_BYTES = 32 * 1024 * 1024


def _align_up(value: int, align_log2: int) -> int:
    mask = (1 << align_log2) - 1
    return (value + mask) & ~mask


def _place_merged_section(
    merged: dict[tuple[str, str], _MergedSection],
    order: list[tuple[str, str]],
    key: tuple[str, str],
    flags: int,
    align_log2: int,
    size: int,
    text_chunk_index: int,
    text_chunk_key: tuple[str, str],
) -> tuple[tuple[str, str], _MergedSection, int, int, int, tuple[str, str]]:
    """Place one input section using metadata, without retaining its payload.

    The text-chunk decision precedes alignment, exactly as in the merge.
    Zerofill commits its VM size here. For ordinary data, the caller commits
    ``data_size`` after reading the actual payload; a failed or short read
    must not be replaced by a declared-size advance.
    """
    zerofill = (flags & spec.SECTION_TYPE) in (
        spec.S_ZEROFILL, _S_THREAD_LOCAL_ZEROFILL,
    )
    merged_key = key
    if key == _TEXT_KEY and not zerofill:
        current = merged.get(text_chunk_key)
        if (
            current is not None
            and current.data_size > 0
            and current.data_size + size > _TEXT_CHUNK_BYTES
        ):
            text_chunk_index += 1
            text_chunk_key = ("__TEXT", "__text" + str(text_chunk_index))
        merged_key = text_chunk_key
    if merged_key not in merged:
        merged[merged_key] = _MergedSection(merged_key[0], merged_key[1], flags)
        order.append(merged_key)
    target = merged[merged_key]
    if (target.flags & spec.SECTION_TYPE) != (flags & spec.SECTION_TYPE):
        raise LinkError(
            f"{key} has conflicting section TYPES across inputs "
            f"({target.flags:#x} vs {flags:#x})"
        )
    # Attributes are a union, not an identity: an input whose __text
    # happens to contain no branch targets omits SOME_INSTRUCTIONS.
    target.flags |= flags & spec.SECTION_ATTRIBUTES
    target.align_log2 = max(target.align_log2, align_log2)
    padding = 0
    if zerofill:
        base = _align_up(target.zerofill_size, align_log2)
        target.zerofill_size = base + size
    else:
        base = _align_up(target.data_size, align_log2)
        padding = base - target.data_size
        if padding and target.data_size % 4 != 0 and (
            target.flags & spec.S_ATTR_PURE_INSTRUCTIONS
        ):
            # An odd-sized inline-data tail needs data padding, not a
            # partial AArch64 instruction, before the next text atom.
            target.data_in_code.append(DataInCodeRegion(
                offset=target.data_size, length=padding, kind=spec.DICE_KIND_DATA,
            ))
    return merged_key, target, base, padding, text_chunk_index, text_chunk_key


def _macho_relocation_names(symbols, local_rename: dict[str, str]) -> list[str]:
    """``_relocation_symbol_name`` of every row of one parsed Mach-O table."""
    if not local_rename:
        return [symbol["name"] for symbol in symbols]
    names = []
    linkage_mask = spec.N_TYPE | spec.N_EXT
    local_definition = spec.N_SECT
    for symbol in symbols:
        name = symbol["name"]
        if (symbol["n_type"] & linkage_mask) == local_definition:
            name = local_rename.get(name, name)
        names.append(name)
    return names


def _relocation_symbol_name(
    symbols,
    symbol_index: int,
    local_rename: dict[str, str],
    *,
    context: str,
) -> str:
    if not 0 <= symbol_index < len(symbols):
        raise LinkError(
            f"{context} names symbol index {symbol_index}, but the input has "
            f"{len(symbols)} symbols"
        )
    symbol = symbols[symbol_index]
    if (type(symbol) is PackedNativeSymbol
            and type(symbol.section_index) is int
            and type(symbol.flags) is int
            and type(symbol.name) is str):
        # Packed symbols derive N_UNDF/N_SECT solely from section_index.
        # N_PEXT is outside N_TYPE/N_EXT; other public n_type kinds retain
        # the ordinary resolver below, as do opaque fields and subclasses.
        name = symbol.name
        if symbol.section_index != 0 and not symbol.external:
            return local_rename.get(name, name)
        return name
    name = _symbol_name(symbol)
    if (
        (_symbol_type(symbol) & spec.N_TYPE) == spec.N_SECT
        and not (_symbol_type(symbol) & spec.N_EXT)
    ):
        return local_rename.get(name, name)
    return name


def _local_symbol_renames(symbol_tables, admit_collision=None) -> list[dict[str, str]]:
    """Give colliding locals output-only names without changing externs.

    Mach-O relocations carry a symbol-table index, so a local symbol and an
    external symbol may legitimately have the same spelling.  ``emit_object``
    intentionally uses a name-keyed API; rename only the local side before
    entering that API.  Reserve every external spelling up front so the
    result is independent of input order.
    """
    # The external spellings are already the initial used-name set.
    # Do not keep a second full set alive throughout local renaming.
    used_names: set[str] = set()
    reserved_names: set[str] = set()
    local_tables: list[list[str]] = []
    type_mask = spec.N_TYPE
    section_type = spec.N_SECT
    external_bit = spec.N_EXT
    for symbols in symbol_tables:
        local_table: list[str] = []
        for symbol in symbols:
            # A parsed Mach-O row needs no accessor call per field.
            if type(symbol) is dict:
                name = symbol["name"]
                symbol_type: int = symbol["n_type"]
            else:
                name = _symbol_name(symbol)
                symbol_type = _symbol_type(symbol)
            reserved_names.add(name)
            if symbol_type & external_bit:
                used_names.add(name)
            elif (symbol_type & type_mask) == section_type:
                local_table.append(name)
        local_tables.append(local_table)
    renames: list[dict[str, str]] = []

    for input_index, local_table in enumerate(local_tables):
        mapping: dict[str, str] = {}
        local_names: set[str] = set()
        for name in local_table:
            if name in local_names:
                raise LinkError(
                    f"input {input_index} defines local symbol {name!r} twice"
                )
            local_names.add(name)
            if name not in used_names:
                used_names.add(name)
                continue

            # Host preparation may admit the exact collision owner before
            # any candidate string or mapping entry is constructed.
            if admit_collision is not None:
                admit_collision(name)
            suffix = f"$link{input_index}"
            candidate = name + suffix
            collision = 1
            while candidate in reserved_names or candidate in used_names:
                candidate = name + suffix + f"${collision}"
                collision += 1
            mapping[name] = candidate
            used_names.add(candidate)
            reserved_names.add(candidate)
        renames.append(mapping)
        del local_names
    del used_names, reserved_names
    return renames



def _packed_relocation_records(
    data: bytes,
    base: int,
    count: int,
    order: int,
    sorted_indices: list[int],
    symbol_names: list[str],
    section_keys: tuple,
    offset_bias: int,
):
    """One packed section's records in link order, or None to defer.

    Each 44-byte wire record (``native_object._RELOCATION``) is read in
    place, so a row allocates only its ``Relocation``: no field tuple, no
    per-row attribute lookups and one shared key per target section. Every
    tracked allocation advances the young-collection trigger, and each
    collection stops all link workers. The caller checked the span; a row
    this loop does not prove (a missing symbol, an index outside the name or
    section table) returns None before its record is built, and
    ``_read_relocations`` replays the section through its reference loop.
    """
    out: list[Relocation] = []
    names_count = len(symbol_names)
    keys_count = len(section_keys)
    native = _NATIVE_PAYLOAD_READS
    data_offset = 0
    if native:
        data_offset = abi_constant("object.bytes.data_offset")
    ordinal = 0
    while ordinal < count:
        storage_index = ordinal
        if order > 0:
            storage_index = count - 1 - ordinal
        elif order == 0:
            storage_index = sorted_indices[ordinal]
        start = base + storage_index * 44
        if native:
            cursor = data_offset + start
            offset = load_i64(data, cursor)
            if offset < 0:
                offset = offset + 0x10000000000000000
            symbol_raw = load_i32(data, cursor + 8) & 0xFFFFFFFF
            relocation_type = load_i32(data, cursor + 12) & 0xFFFFFFFF
            pcrel_raw = load_i8(data, cursor + 16) & 0xFF
            length = load_i8(data, cursor + 17) & 0xFF
            addend = load_i64(data, cursor + 20)
            target_raw = load_i32(data, cursor + 28) & 0xFFFFFFFF
            minuend_raw = load_i32(data, cursor + 32) & 0xFFFFFFFF
            target_offset_raw = load_i64(data, cursor + 36)
        else:
            fields = _relocation_fields_at(data, start)
            offset = int(fields[0])
            symbol_raw = int(fields[1])
            relocation_type = int(fields[2])
            pcrel_raw = int(fields[3])
            length = int(fields[4])
            addend = int(fields[5])
            target_raw = int(fields[6])
            minuend_raw = int(fields[7])
            target_offset_raw = int(fields[8])
        target_section = None
        symbol_name = ""
        if target_raw != 0xFFFFFFFF:
            if target_raw < 1 or target_raw > keys_count:
                return None
            target_section = section_keys[target_raw - 1]
        else:
            if symbol_raw >= names_count:
                return None
            symbol_name = symbol_names[symbol_raw]
        minuend = None
        if minuend_raw != 0xFFFFFFFF:
            if minuend_raw >= names_count:
                return None
            minuend = symbol_names[minuend_raw]
        target_offset = None
        if target_offset_raw != -1:
            target_offset = target_offset_raw
        relocated = offset + offset_bias
        out.append(new_relocation(
            relocated,
            symbol_name,
            relocation_type,
            pcrel_raw != 0,
            length,
            addend,
            target_section,
            minuend,
            target_offset,
        ))
        ordinal += 1
    return out


def _read_relocations(
    obj,
    section,
    symbols,
    local_rename: dict[str, str],
    offset_bias: int = 0,
    symbol_names=None,
    object_sections=None,
) -> list[Relocation]:
    """Relocations with ADDEND/SUBTRACTOR companions folded atomically.

    A non-extern entry targets a SECTION: `r_symbolnum` is that section's
    1-based index and the value being relocated is stored in the payload as
    an address in this object's own address space. It is carried through as a
    (segname, sectname) target so the merge can rewrite that stored address
    once the section's new home is known. Apply the destination section's
    offset while constructing the record, avoiding a second immutable copy.
    """
    if isinstance(obj, PackedNativeObject):
        out: list[Relocation] = []
        section_index = obj.sections.index(section)
        count = section.relocation_count
        if symbol_names is None:
            symbol_names = [
                _relocation_symbol_name(symbols, index, local_rename, context="packed native relocation")
                for index in range(len(symbols))
            ]
        order = section.relocation_order
        sorted_indices = []
        if order == 0:
            sorted_indices = _packed_relocation_sort_indices(obj, section)
        data = obj.encoded
        base = section.relocation_offset
        if (type(data) is bytes and type(symbol_names) is list
                and type(offset_bias) is int and type(count) is int
                and type(base) is int and type(order) is int
                and base >= 0 and 0 <= count <= (len(data) - base) // 44):
            section_keys = tuple([_section_key(item) for item in obj.sections])
            records = _packed_relocation_records(
                data, base, count, order, sorted_indices, symbol_names,
                section_keys, offset_bias,
            )
            if records is not None:
                return records
        for ordinal in range(count):
            storage_index = ordinal
            if order > 0:
                storage_index = count - 1 - ordinal
            elif order == 0:
                storage_index = sorted_indices[ordinal]
            (
                offset,
                symbol_raw,
                relocation_type,
                pcrel_raw,
                length,
                addend,
                target_section_raw,
                minuend_raw,
                target_offset_raw,
            ) = _packed_relocation_fields_at(obj, section, storage_index)
            symbol_index = _decode_index(symbol_raw)
            target_section_index = _decode_index(target_section_raw)
            minuend_index = _decode_index(minuend_raw)
            pcrel = bool(pcrel_raw)
            target_offset = None if target_offset_raw == -1 else target_offset_raw
            target_section = None
            symbol_name = ""
            if target_section_index is not None:
                target_section = _section_key(
                    obj.sections[target_section_index - 1]
                )
            else:
                assert symbol_index is not None
                if 0 <= symbol_index < len(symbol_names):
                    symbol_name = symbol_names[symbol_index]
                else:
                    symbol_name = _relocation_symbol_name(
                        symbols, symbol_index, local_rename, context="packed native relocation",
                    )
            minuend = None
            if minuend_index is not None:
                if 0 <= minuend_index < len(symbol_names):
                    minuend = symbol_names[minuend_index]
                else:
                    minuend = _relocation_symbol_name(
                        symbols, minuend_index, local_rename, context="packed native SUBTRACTOR minuend relocation",
                    )
            out.append(new_relocation(
                offset + offset_bias,
                symbol_name,
                relocation_type,
                pcrel,
                length,
                addend,
                target_section,
                minuend,
                target_offset,
            ))
        return out

    if isinstance(obj, NativeObject):
        out: list[Relocation] = []
        for entry in sorted(
            section.relocations,
            key=lambda relocation: relocation.offset,
            reverse=True,
        ):
            target_section = None
            symbol_name = ""
            if entry.target_section_index is not None:
                target_section = _section_key(
                    obj.sections[entry.target_section_index - 1]
                )
            else:
                assert entry.symbol_index is not None
                symbol_name = _relocation_symbol_name(
                    symbols,
                    entry.symbol_index,
                    local_rename,
                    context="native relocation",
                )
            minuend = None
            if entry.minuend_index is not None:
                minuend = _relocation_symbol_name(
                    symbols,
                    entry.minuend_index,
                    local_rename,
                    context="native SUBTRACTOR minuend relocation",
                )
            out.append(Relocation(
                offset=entry.offset + offset_bias,
                symbol=symbol_name,
                type=entry.type,
                pcrel=entry.pcrel,
                length=entry.length,
                addend=entry.addend,
                section=target_section,
                minuend=minuend,
                target_offset=entry.target_offset,
            ))
        return out

    if object_sections is None:
        object_sections = obj.sections()
    return _folded_relocation_rows(
        obj.relocations(section), object_sections, symbols, local_rename,
        offset_bias=offset_bias, symbol_names=symbol_names,
    )


def _iter_folded_relocation_rows(
    raw, sections, symbols, local_rename, *, offset_bias=0, symbol_names=None,
):
    """Fold the existing raw companion contract for one section's rows."""
    for relocation in _folded_relocation_rows(
        raw, sections, symbols, local_rename,
        offset_bias=offset_bias, symbol_names=symbol_names,
    ):
        yield relocation


def _folded_relocation_rows(
    raw, sections, symbols, local_rename, *, offset_bias=0, symbol_names=None,
) -> list:
    """Fold one section's raw rows and their ADDEND/SUBTRACTOR companions.

    ``symbol_names`` optionally holds every symbol's resolved relocation name
    (same ``local_rename``); in-range extern rows read it instead of resolving
    the symbol again. A list, not a generator, with relocation constants read
    once and records built through ``new_relocation``: under pcc1 the resumed
    generator, the keyword dataclass calls and the per-row ``spec`` lookups
    were most of a prior-gate link's relocation reads.
    """
    out: list = []
    _fold_relocation_rows_into(
        raw, sections, symbols, local_rename, out,
        offset_bias=offset_bias, symbol_names=symbol_names,
    )
    return out


def _count_folded_relocation_rows(
    raw, sections, symbols, local_rename, *, offset_bias=0, symbol_names=None,
) -> int:
    """Count canonical logical rows without allocating Relocation records."""
    return _fold_relocation_rows_into(
        raw, sections, symbols, local_rename, None,
        offset_bias=offset_bias, symbol_names=symbol_names,
    )


def _fold_relocation_rows_into(
    raw, sections, symbols, local_rename, out: list | None, *,
    offset_bias=0, symbol_names=None,
) -> int:
    """Share companion/name validation between eager materialization and count.

    A None output counts only. Keep resolving every constructor argument in
    canonical order: counting must reject the same malformed raw stream before
    the caller opens a payload window or starts semantic validation.
    """
    reloc_unsigned = spec.ARM64_RELOC_UNSIGNED
    reloc_addend = spec.ARM64_RELOC_ADDEND
    reloc_subtractor = spec.ARM64_RELOC_SUBTRACTOR
    count = 0
    pending_addend = None
    pending_subtractor = None
    for entry in raw:
        if pending_subtractor is not None:
            if (
                entry["r_type"] != reloc_unsigned
                or not entry["r_extern"]
                or entry["r_address"] != pending_subtractor["r_address"]
                or entry["r_pcrel"]
                or entry["r_length"] != pending_subtractor["r_length"]
            ):
                raise LinkError(
                    "SUBTRACTOR must be followed by a same-address, "
                    "same-width extern UNSIGNED entry"
                )
            offset = pending_subtractor["r_address"] + offset_bias
            symbol_name = _relocation_symbol_name(
                symbols, pending_subtractor["r_symbolnum"], local_rename,
                context="SUBTRACTOR relocation",
            )
            length = pending_subtractor["r_length"]
            minuend = _relocation_symbol_name(
                symbols, entry["r_symbolnum"], local_rename,
                context="SUBTRACTOR minuend relocation",
            )
            if out is None:
                count += 1
            else:
                out.append(new_relocation(
                    offset, symbol_name, reloc_subtractor, False, length,
                    0, None, minuend, None,
                ))
            pending_subtractor = None
            continue
        if entry["r_type"] == reloc_addend:
            if pending_addend is not None:
                raise LinkError("consecutive ADDEND relocation entries")
            if entry["r_extern"] or entry["r_pcrel"]:
                raise LinkError(
                    "ADDEND relocation must be non-extern and non-pcrel"
                )
            pending_addend = entry
            continue
        if pending_addend is not None and (
            not entry["r_extern"]
            or entry["r_address"] != pending_addend["r_address"]
            or entry["r_length"] != pending_addend["r_length"]
        ):
            raise LinkError(
                "ADDEND must be followed by a same-address, same-width "
                "extern relocation"
            )
        if entry["r_type"] == reloc_subtractor and entry["r_extern"]:
            if pending_addend is not None:
                raise LinkError("ADDEND before SUBTRACTOR is not supported")
            pending_subtractor = entry
            continue
        if not entry["r_extern"]:
            if entry["r_type"] != reloc_unsigned:
                raise LinkError(
                    f"non-extern relocation type {entry['r_type']} at "
                    f"{entry['r_address']} is outside the proven subset"
                )
            if entry["r_pcrel"] or entry["r_length"] != 3:
                raise LinkError(
                    "non-extern UNSIGNED relocation must be a non-pcrel "
                    "eight-byte section target"
                )
            index = entry["r_symbolnum"]
            if not 1 <= index <= len(sections):
                raise LinkError(
                    f"section-target relocation names section {index}"
                )
            target = sections[index - 1]
            offset = entry["r_address"] + offset_bias
            relocation_type = entry["r_type"]
            pcrel = bool(entry["r_pcrel"])
            length = entry["r_length"]
            target_segment = target["segname_str"]
            target_section = target["sectname_str"]
            if out is None:
                count += 1
            else:
                out.append(new_relocation(
                    offset, "", relocation_type, pcrel, length, 0,
                    (target_segment, target_section), None, None,
                ))
            pending_addend = None
            continue
        addend = (
            pending_addend["r_symbolnum"]
            if pending_addend is not None
            else 0
        )
        pending_addend = None
        symbol_index = entry["r_symbolnum"]
        if symbol_names is not None and 0 <= symbol_index < len(symbol_names):
            symbol_name = symbol_names[symbol_index]
        else:
            symbol_name = _relocation_symbol_name(
                symbols,
                symbol_index,
                local_rename,
                context="extern relocation",
            )
        offset = entry["r_address"] + offset_bias
        relocation_type = entry["r_type"]
        pcrel = bool(entry["r_pcrel"])
        length = entry["r_length"]
        if out is None:
            count += 1
        else:
            out.append(new_relocation(
                offset, symbol_name, relocation_type, pcrel, length,
                addend, None, None, None,
            ))
    if pending_addend is not None:
        raise LinkError("trailing ADDEND entry with nothing to modify")
    if pending_subtractor is not None:
        raise LinkError("trailing SUBTRACTOR entry without UNSIGNED pair")
    return count


def _validate_weak_definition_object(obj):
    """Bound weak ODR support to external code, constant data and physical metadata anchors.

    Runtime/DWARF metadata belongs to an emitted body, not its coalesced public
    name. Section targets and ordinary local anchors retain that distinction;
    symbolic weak targets must not silently switch to another input's body.
    Return the inspected symbol table so the merge can use the same snapshot.
    """
    is_native = isinstance(obj, (NativeObject, PackedNativeObject))
    symbols = obj.symbols if is_native else obj.symbols()
    sections = obj.sections if is_native else obj.sections()
    weak_indices = set()
    for index in range(len(symbols)):
        symbol = symbols[index]
        if not _symbol_is_weak_definition(symbol):
            continue
        section_index = _symbol_section_index(symbol)
        allowed = False
        if 1 <= section_index <= len(sections):
            section = sections[section_index - 1]
            segname, sectname = _section_key(section)
            allowed = spec.holds_weak_definitions(
                segname, sectname, bool(_section_flags(section) & spec.S_ATTR_PURE_INSTRUCTIONS))
        if (not allowed or not _symbol_type(symbol) & spec.N_EXT
                or _symbol_is_weak_reference(symbol)):
            raise LinkError("weak definition requires an external code or data symbol")
        weak_indices.add(index)
    if not weak_indices:
        return symbols
    for section_index, section in enumerate(sections):
        key = _section_key(section)
        if key[0] != "__DWARF" and key not in (
            ("__LD", "__compact_unwind"), ("__TEXT", "__eh_frame"),
            ("__DATA", "__pcc_stackmaps"),
        ):
            continue
        if isinstance(obj, PackedNativeObject):
            for fields in obj.relocation_fields(section_index):
                if fields[1] in weak_indices or fields[7] in weak_indices:
                    raise LinkError("weak definition metadata requires a physical local or section target")
        elif isinstance(obj, NativeObject):
            for relocation in section.relocations:
                if (relocation.symbol_index in weak_indices
                        or relocation.minuend_index in weak_indices):
                    raise LinkError("weak definition metadata requires a physical local or section target")
        else:
            for info in obj.relocation_infos(section):
                if (((info >> spec.RELOC_EXTERN_SHIFT) & 1)
                        and ((info >> spec.RELOC_TYPE_SHIFT) & 15) != spec.ARM64_RELOC_ADDEND
                        and (info & spec.RELOC_SYMBOLNUM_MASK) in weak_indices):
                    raise LinkError("weak definition metadata requires a physical local or section target")
    return symbols


def _owns_definition(owner, index: int, symbol_index: int) -> bool:
    return (owner is not None and owner.input_index == index
            and owner.symbol_index == symbol_index)


def _replaced_function_ids(index, symbols, external_definitions) -> set[int]:
    """Stack-map ids of the weak functions whose name binds to another body.

    Such a body stays in the output without its name. Its table entry would
    claim the id of the prevailing body, which has an entry of its own.
    """
    replaced = set()
    for symbol_index in range(len(symbols)):
        symbol = symbols[symbol_index]
        if not _symbol_is_weak_definition(symbol):
            continue
        name = _symbol_name(symbol)
        if not _owns_definition(external_definitions.owner(name), index, symbol_index):
            replaced.add(stack_map_function_id(name))
    return replaced


def _inspect_link_input(
    item: tuple[int, LinkInput],
) -> _InspectedLinkInput:
    """Parse and validate one input without mutating global link state."""

    index, data = item
    definitions = []
    obj = _coerce_link_object(data, index)
    symbols = _validate_weak_definition_object(obj)
    if isinstance(obj, PackedNativeObject):
        targeted = obj.relocation_target_indices
        for symbol_index, symbol in enumerate(symbols):
            if symbol.section_index and symbol.external:
                definitions.append((
                    symbol.name,
                    SymbolDefinition(index, symbol_index, symbol.weak_definition),
                ))
        return _InspectedLinkInput(
            obj,
            symbols,
            targeted,
            _native_section_addrs(obj),
            definitions=tuple(definitions),
        )

    if isinstance(obj, NativeObject):
        targeted: set[int] = set()
        for section in obj.sections:
            for entry in section.relocations:
                if entry.symbol_index is not None:
                    targeted.add(entry.symbol_index)
                if entry.minuend_index is not None:
                    targeted.add(entry.minuend_index)
        for symbol_index, symbol in enumerate(symbols):
            if symbol.section_index and symbol.external:
                definitions.append((
                    symbol.name,
                    SymbolDefinition(index, symbol_index, symbol.weak_definition),
                ))
        return _InspectedLinkInput(
            obj,
            symbols,
            frozenset(targeted),
            _native_section_addrs(obj),
            definitions=tuple(definitions),
        )

    if obj.header["filetype"] != spec.MH_OBJECT:
        raise LinkError(f"input {index} is not an MH_OBJECT")
    if (
        obj.header["cputype"] != spec.CPU_TYPE_ARM64
        or obj.header["cpusubtype"] != spec.CPU_SUBTYPE_ARM64_ALL
    ):
        raise LinkError(
            f"input {index} is not an arm64-all object "
            f"(cputype={obj.header['cputype']}, "
            f"cpusubtype={obj.header['cpusubtype']})"
        )

    type_mask = spec.N_TYPE
    undefined_type = spec.N_UNDF
    section_type = spec.N_SECT
    external_bit = spec.N_EXT
    # Tracking every relocated symbol costs a set insertion per symbol, taken
    # under one lock by all the workers. Only temporaries are ever dropped.
    temporaries: set[int] = set()
    for symbol_index in range(len(symbols)):
        symbol = symbols[symbol_index]
        symbol_type = symbol["n_type"]
        kind = symbol_type & type_mask
        if kind == section_type:
            if not symbol_type & external_bit:
                if symbol["name"].startswith(_TEMPORARY_PREFIXES):
                    temporaries.add(symbol_index)
            else:
                definitions.append((
                    symbol["name"],
                    SymbolDefinition(index, symbol_index, _symbol_is_weak_definition(symbol)),
                ))
            continue
        if kind != undefined_type:
            continue
        if (
            not (symbol_type & external_bit)
            or symbol["n_sect"] != spec.NO_SECT
            or symbol["n_value"] != 0
        ):
            raise LinkError(
                f"input {index} symbol {symbol['name']!r} uses an "
                "unsupported local/common undefined shape"
            )

    targeted: set[int] = set()
    symbol_count = len(symbols)
    ordered_text: set[int] = set()
    extern_shift = spec.RELOC_EXTERN_SHIFT
    type_shift = spec.RELOC_TYPE_SHIFT
    addend_type = spec.ARM64_RELOC_ADDEND
    symbol_mask = spec.RELOC_SYMBOLNUM_MASK
    for section_index, section in enumerate(obj.sections(), start=1):
        if (section["nreloc"] and _section_key(section) == _TEXT_KEY
                and section["flags"] & spec.S_ATTR_PURE_INSTRUCTIONS
                and (section["flags"] & spec.SECTION_TYPE) == spec.S_REGULAR):
            targets = ordered_macho_text_targets(
                obj.data, section["reloff"], section["nreloc"], section["size"], symbol_count,
                temporaries,
            )
            if targets is not None:
                targeted.update(targets)
                ordered_text.add(section_index)
                continue
        # Only extern/type/symbolnum are needed here; skip per-row dicts.
        for info in obj.relocation_infos(section):
            if (
                (info >> extern_shift) & 0x1
                and ((info >> type_shift) & 0xF) != addend_type
            ):
                symbol_index = info & symbol_mask
                # Only the index check matters here; resolving the name for
                # every relocation was discarded work.
                if not 0 <= symbol_index < symbol_count:
                    _relocation_symbol_name(
                        symbols,
                        symbol_index,
                        {},
                        context=f"input {index} relocation",
                    )
                if symbol_index in temporaries:
                    targeted.add(symbol_index)
    return _InspectedLinkInput(
        obj, symbols, frozenset(targeted), (), frozenset(ordered_text),
        tuple(definitions),
    )


def _link_input_size_hint(value: LinkInput) -> int:
    """Cheap byte-volume hint used only for bounded worker selection."""

    if isinstance(value, bytes):
        return len(value)
    if isinstance(value, NativeObject):
        return sum(len(section.data) for section in value.sections)
    if isinstance(value, PackedNativeObject):
        return len(value.encoded)
    if isinstance(value, NativeObjectView):
        return len(value.data)
    if isinstance(value, spec.MachOObject):
        return len(value.data)
    return 0


def _coerce_indexed_link_object(item: tuple[int, LinkInput]):
    input_index, value = item
    return _coerce_link_object(value, input_index)


def _coerce_link_objects(
    values: list[LinkInput],
    *,
    start_index: int = 0,
) -> list:
    """Parse independent external objects with deterministic result order."""

    indexed = [
        (start_index + offset, value)
        for offset, value in enumerate(values)
    ]
    try:
        return ordered_parallel_map(
            indexed,
            _coerce_indexed_link_object,
            total_bytes=sum(_link_input_size_hint(value) for value in values),
        )
    except ParallelLinkError as exc:
        raise LinkError(f"parallel input parsing failed: {exc}") from exc


def _merge_input_symbols(
    index, symbols, targeted_indices, sections, section_addrs, local_rename,
    bases, input_merged_key, external_definitions, merged, defined, referenced,
    weak_references, strong_references,
) -> None:
    """Shared symbol provenance/order step after one input's sections."""
    # A final link walks tens of thousands of symbols. Module constants cost
    # an attribute lookup each, and a section's key, address and merged
    # target are the same for all of its symbols: resolve both once.
    type_mask = spec.N_TYPE
    undefined_type = spec.N_UNDF
    section_type = spec.N_SECT
    external_bit = spec.N_EXT
    private_bit = spec.N_PEXT
    placements: dict = {}
    for symbol_index in range(len(symbols)):
        sym = symbols[symbol_index]
        # A parsed Mach-O row needs no accessor call per field.
        parsed_row = type(sym) is dict
        if parsed_row:
            name = sym["name"]
            sym_type = sym["n_type"]
        else:
            name = _symbol_name(sym)
            sym_type = _symbol_type(sym)
        kind = sym_type & type_mask
        if kind == undefined_type:
            referenced.add(name)
            if _symbol_is_weak_reference(sym):
                weak_references.add(name)
            else:
                strong_references.add(name)
            continue
        if kind != section_type:
            raise LinkError(f"symbol {name!r} has an unsupported type")
        external = bool(sym_type & external_bit)
        if (
            not external
            and symbol_index not in targeted_indices
            and name.startswith(_TEMPORARY_PREFIXES)
        ):
            # Mach-O assembler-local temporaries that nothing references:
            # they delimit atoms inside one input and mean nothing after
            # the merge. `ld -r` drops them, and so does this — keeping
            # them would make every multi-object link collide on `ltmp0`.
            # Referenced L-labels (pcc emits cstring labels this way) are
            # real targets and are kept. External definitions are never
            # assembler-local temporaries, regardless of their spelling.
            continue
        name = local_rename.get(name, name)
        if parsed_row:
            weak_definition = bool(sym["n_desc"] & _N_WEAK_DEF)
            sec_index = sym["n_sect"]
        else:
            weak_definition = _symbol_is_weak_definition(sym)
            sec_index = _symbol_section_index(sym)
        if external:
            if not _owns_definition(external_definitions.owner(name), index, symbol_index):
                if weak_definition:
                    # Retain the physical input body; ordinary symbolic
                    # references bind only the prevailing definition.
                    continue
                raise LinkError(f"duplicate definition of {name!r}")
        if name in defined:
            raise LinkError(f"duplicate definition of {name!r}")
        placement = placements.get(sec_index)
        if placement is None:
            if sec_index not in bases:
                raise LinkError(f"symbol {name!r} names section {sec_index}")
            sec = sections[sec_index - 1]
            key = _section_key(sec)
            merged_key = input_merged_key.get(key, key)
            # n_value is the section-relative address in an object file;
            # subtract the section's own addr to get the payload offset.
            base = bases[sec_index]
            placement = (
                merged[merged_key].symbols, base,
                base - _section_addr(sec, sec_index, section_addrs),
            )
            placements[sec_index] = placement
        target_symbols, base, shift = placement
        if not parsed_row and isinstance(sym, (NativeSymbol, PackedNativeSymbol)):
            offset = sym.offset + base
        else:
            offset = sym["n_value"] + shift
        target_symbols.append(new_text_symbol(
            name, offset, external, bool(sym_type & private_bit), weak_definition,
        ))
        defined.add(name)


def _read_placed_section_relocations(item) -> list:
    """One placed input section's records, shifted to its merged base."""
    obj, sec, symbols, local_rename, base, symbol_names, sections = item
    return _read_relocations(
        obj, sec, symbols, local_rename, offset_bias=base,
        symbol_names=symbol_names, object_sections=sections,
    )


def _check_input_platform(obj, index: int, target_triple: str) -> None:
    """Check the external object's platform before merging drops its load commands."""
    if not isinstance(obj, spec.MachOObject):
        return
    from .macho_obj import _build_version

    platform, minimum = _build_version(target_triple, (12, 0))
    found = False
    for command in obj.commands:
        if command.cmd != spec.LC_BUILD_VERSION:
            continue
        if command.body["platform"] != platform:
            raise LinkError(f"input {index} targets a different Mach-O platform")
        if platform in (spec.PLATFORM_IOS, spec.PLATFORM_IOSSIMULATOR) and command.body["minos"] > minimum:
            raise LinkError(f"input {index} needs a newer iOS deployment version")
        found = True
    if not found and platform != spec.PLATFORM_MACOS:
        raise LinkError(f"input {index} has no Mach-O platform")


def link_relocatable_native(
    objects: list[LinkInput], *, _consume_inputs: bool = False,
    _source_view: bool = False,
    compact_budget=None,
    _final_executable: bool = False,
    _target_triple: str = "",
):
    """Merge inputs into pcc's indexed object without a Mach-O round trip.

    ``_final_executable`` marks a merge whose result becomes an executable
    image with no further merge, so its stack-map table takes the selected
    runtime format; a relocatable result keeps version 2.
    """
    if not _consume_inputs:
        objects = list(objects)
    if not objects:
        raise LinkError("nothing to link")

    merge_timing = None
    merge_started = 0
    if _consume_inputs and _source_view and _final_executable:
        try:
            if native_macho_merge_timing_enabled():
                merge_timing = CoarsePhaseTiming()
                # Time-only children: disable every GC read before begin,
                # including its first snapshot. The constructor reads none.
                merge_timing.gc_unavailable = True
                merge_started = merge_timing.begin("macho_merge_inputs")
        except BaseException:
            merge_timing = None

    merged: dict[tuple[str, str], _MergedSection] = {}
    order: list[tuple[str, str]] = []
    defined: set[str] = set()
    referenced: set[str] = set()
    weak_references: set[str] = set()
    strong_references: set[str] = set()
    # Dedicated stack-map sections are semantic tables, not byte streams:
    # concatenating two versioned headers would produce an apparently valid
    # first table followed by trailing garbage.  Decode each input and rebuild
    # one deterministic table after all native symbols have been inspected.
    stack_map_payloads: list[bytes] = []
    stack_map_snapshot_bytes = 0
    input_raw_bytes = 0
    # Merged bytes that do not share an input buffer: alignment padding and
    # patched or sliced copies. A payload view of an input is already inside
    # input_raw_bytes, so charging it again would count the inputs twice.
    merged_private_bytes = 0
    if compact_budget is not None:
        input_raw_bytes = sum(_link_input_size_hint(value) for value in objects)
    stack_map_symbol_by_function_id: dict[int, str] = {}
    # (merged section, relocation, this input's section addresses). Defer
    # section targets so rewriting never searches or removes from the large
    # symbol-relocation prefix. Appending rewrites later preserves the old
    # remove-and-append order exactly.
    rebases: list = []

    # Parse/scan inputs through stable worker partitions and retain
    # symbol-index provenance.  Each input returns its external definitions
    # and they are collected here in input order, so ownership is the minimum
    # (input index, symbol index), never a scheduling accident.  The merge
    # below remains in exact command-line order.  Assembler-local temporaries are dropped only when
    # THIS input has no relocation to their table entry; comparing names
    # across objects conflates distinct local symbols.
    external_definitions = OrderedSymbolDefinitions()
    indexed_objects = [
        (index, value)
        for index, value in enumerate(objects)
    ]
    try:
        inspected_inputs = ordered_parallel_map(
            indexed_objects,
            _inspect_link_input,
            total_bytes=sum(_link_input_size_hint(value) for value in objects),
        )
        for index, item in enumerate(inspected_inputs):
            _check_input_platform(item.obj, index, _target_triple)
            for name, definition in item.definitions:
                external_definitions.add(name, definition)
        # The last input must not outlive its merge through this local.
        item = None
    except ParallelLinkError as exc:
        raise LinkError(f"parallel input inspection failed: {exc}") from exc
    parsed_objects = [item.obj for item in inspected_inputs]
    symbol_tables = [item.symbols for item in inspected_inputs]
    relocation_target_indices = [
        item.relocation_target_indices for item in inspected_inputs
    ]

    local_renames = _local_symbol_renames(symbol_tables)
    text_chunk_index = 0
    text_chunk_key = _TEXT_KEY
    # Each placed input section's relocation read, and the merged section and
    # rebase context its records join, in merge order.  The reads depend only
    # on their own input and placement, so they run on the ordered pool once
    # every input is placed; their records are then appended in this order.
    relocation_reads: list = []
    relocation_owners: list = []
    relocation_read_bytes = 0
    # Keep compact spans only for private final links. The host budgeted
    # route has a separate lifetime contract for each input buffer.
    direct_text = _consume_inputs and _source_view and _final_executable and compact_budget is None
    text_spans = {}

    for index, obj in enumerate(parsed_objects):

        is_native = isinstance(obj, (NativeObject, PackedNativeObject))
        sections = obj.sections if is_native else obj.sections()
        symbols = symbol_tables[index]
        local_rename = local_renames[index]
        relocation_symbol_names = None
        # Packed and Mach-O inputs resolve each symbol once, not per relocation.
        if type(obj) is spec.MachOObject:
            relocation_symbol_names = _macho_relocation_names(symbols, local_rename)
        elif not isinstance(obj, NativeObject):
            relocation_symbol_names = [
                _relocation_symbol_name(symbols, symbol_index, local_rename, context="packed native relocation")
                for symbol_index in range(len(symbols))
            ]
        section_addrs = inspected_inputs[index].section_addrs
        debug_bases, debug_sizes = {}, {}
        debug_abbreviations = None
        for debug_index, debug_section in enumerate(sections, start=1):
            debug_key = _section_key(debug_section)
            if debug_key[0] != "__DWARF":
                continue
            debug_sizes[debug_key[1]] = _section_size(debug_section)
            existing = merged.get(debug_key)
            debug_bases[debug_key[1]] = _align_up(
                0 if existing is None else existing.data_size, _section_align(debug_section),
            )
            if debug_key[1] == "__debug_abbrev":
                debug_abbreviations = _section_payload(obj, debug_section, debug_index, section_addrs)

        # LC_DATA_IN_CODE uses object-address offsets, not file offsets.
        # Assign every range to exactly one input section now so its start can
        # be rebased alongside that section's payload during the merge.
        data_regions_by_section: dict[int, list[DataInCodeRegion]] = {}
        if is_native:
            for sec_index, section in enumerate(sections, start=1):
                if section.data_in_code:
                    if isinstance(section, PackedNativeSection):
                        data_regions_by_section[sec_index] = [
                            DataInCodeRegion(*region)
                            for region in section.data_in_code
                        ]
                    else:
                        data_regions_by_section[sec_index] = list(
                            section.data_in_code
                        )
        else:
            for entry in obj.data_in_code():
                start = entry["offset"]
                end = start + entry["length"]
                owners = [
                    (sec_index, sec)
                    for sec_index, sec in enumerate(sections, start=1)
                    if (
                        _section_addr(sec, sec_index, section_addrs) <= start
                        and end <= (
                            _section_addr(sec, sec_index, section_addrs)
                            + _section_size(sec)
                        )
                    )
                ]
                if len(owners) != 1:
                    raise LinkError(
                        "data-in-code range does not belong to exactly one "
                        f"section: {start}..{end}"
                    )
                sec_index, sec = owners[0]
                data_regions_by_section.setdefault(sec_index, []).append(
                    DataInCodeRegion(
                        offset=start - _section_addr(
                            sec, sec_index, section_addrs,
                        ),
                        length=entry["length"],
                        kind=entry["kind"],
                    )
                )

        # Where each of this input's sections lands in the merged output.
        bases: dict[int, int] = {}
        # This input's own section addresses and their merged bases, keyed by
        # (segname, sectname): a stored address is rebased through them.
        input_section_addr: dict[tuple[str, str], tuple[int, int]] = {}
        # This input's section keys mapped to the merged sections they joined;
        # only __TEXT,__text can land in a later chunk.
        input_merged_key: dict[tuple[str, str], tuple[str, str]] = {}
        for sec_index, sec in enumerate(sections, start=1):
            key = _section_key(sec)
            sec_flags = _section_flags(sec)
            sec_align = _section_align(sec)
            sec_size = _section_size(sec)
            sec_addr = _section_addr(sec, sec_index, section_addrs)
            if key == ("__DATA", "__pcc_stackmaps"):
                if sec_flags != spec.S_REGULAR or sec_align < 3:
                    raise LinkError("input stack-map section has invalid flags/alignment")
                try:
                    if compact_budget is not None:
                        # Keep the source, any temporary payload and the new
                        # immutable snapshot in the known-buffer estimate.
                        compact_budget.check_peak(
                            input_raw_bytes + merged_private_bytes
                            + stack_map_snapshot_bytes + 2 * sec_size,
                            entries=len(stack_map_symbol_by_function_id),
                            label="Mach-O input stack-map snapshot",
                        )
                    payload = bytes(_section_payload(
                        obj, sec, sec_index, section_addrs,
                    ))
                    if compact_budget is None:
                        _function_count, scanned, _tstart, _tcount = (
                            _scan_stack_map_payload(payload)
                        )
                    else:
                        _function_count, scanned, _tstart, _tcount = (
                            _scan_stack_map_payload(
                                payload, compact_budget=compact_budget,
                            )
                        )
                except PreciseStackMapError as exc:
                    sizes = getattr(compact_budget, "last_rejection", "")
                    raise LinkError(
                        f"input stack-map section is malformed: {exc}"
                        + ("; " + sizes if sizes else "")
                    ) from exc
                stack_relocations = _read_relocations(
                    obj, sec, symbols, local_rename,
                    symbol_names=relocation_symbol_names,
                    object_sections=sections,
                )
                relocation_by_offset = {
                    relocation.offset: relocation
                    for relocation in stack_relocations
                }
                address_offsets = [
                    fn_start + 8 for _fid, fn_start, _fn_end in scanned
                ]
                if (
                    len(relocation_by_offset) != len(stack_relocations)
                    or set(relocation_by_offset) != set(address_offsets)
                ):
                    raise LinkError(
                        "input stack-map function addresses and relocations disagree"
                    )
                if any(
                    payload[offset:offset + 8] != b"\0" * 8
                    for offset in address_offsets
                ):
                    raise LinkError(
                        "relocatable stack-map function address must be zero"
                    )
                if any(
                    (_symbol_type(sym) & spec.N_TYPE) == spec.N_SECT
                    and _symbol_section_index(sym) == sec_index
                    for sym in symbols
                ):
                    raise LinkError("stack-map section must not define symbols")
                replaced = _replaced_function_ids(index, symbols, external_definitions)
                if replaced:
                    payload = bytearray(payload)
                for span, address_offset in zip(scanned, address_offsets):
                    function_id = span[0]
                    relocation = relocation_by_offset[address_offset]
                    if function_id in replaced:
                        # The local anchor is unique in the output.
                        function_id = rescope_stack_map_function(
                            payload, span, relocation.symbol,
                        )
                    if (
                        relocation.type != spec.ARM64_RELOC_UNSIGNED
                        or relocation.pcrel
                        or relocation.length != 3
                        or relocation.section is not None
                        or relocation.minuend is not None
                        or relocation.addend
                    ):
                        raise LinkError(
                            "stack-map address relocation is not plain UNSIGNED64"
                        )
                    previous_symbol = stack_map_symbol_by_function_id.get(
                        function_id,
                    )
                    if previous_symbol is not None:
                        raise LinkError(
                            "duplicate stable function id in stack-map inputs"
                        )
                    stack_map_symbol_by_function_id[function_id] = (
                        relocation.symbol
                    )
                    referenced.add(relocation.symbol)
                if replaced:
                    payload = bytes(payload)
                stack_map_payloads.append(payload)
                if compact_budget is not None:
                    stack_map_snapshot_bytes += len(payload)
                continue
            (
                merged_key, target, base, padding,
                text_chunk_index, text_chunk_key,
            ) = _place_merged_section(
                merged, order, key, sec_flags, sec_align, sec_size,
                text_chunk_index, text_chunk_key,
            )
            input_merged_key[key] = merged_key
            input_is_code = bool(sec_flags & spec.S_ATTR_PURE_INSTRUCTIONS)
            relocations_proven = isinstance(obj, PackedNativeObject)
            if not _is_zerofill(sec):
                if padding:
                    target.data_parts.append(b"\0" * padding)
                    merged_private_bytes += padding
                payload = _section_payload(
                    obj, sec, sec_index, section_addrs,
                )
                if key == ("__DWARF", "__debug_info"):
                    from .macho_dwarf import DwarfLinkError, patch_dwarf_info
                    if debug_abbreviations is None:
                        raise LinkError("DWARF info has no input abbreviation section")
                    if compact_budget is not None:
                        compact_budget.check_peak(
                            input_raw_bytes + merged_private_bytes + stack_map_snapshot_bytes
                            + len(payload) + len(debug_abbreviations) * 1024 + 8192,
                            label="Mach-O DWARF offset repair",
                        )
                    payload = bytearray(payload)
                    try:
                        patch_dwarf_info(payload, debug_abbreviations, debug_bases, debug_sizes)
                    except DwarfLinkError as error:
                        raise LinkError("DWARF merge rejected: " + str(error)) from error
                target.data_parts.append(payload)
                # A memoryview, or a native section's own bytes, shares the
                # input buffer; a bytearray or a bytes slice is a copy.
                if not (isinstance(payload, memoryview)
                        or (is_native and not isinstance(payload, bytearray))):
                    merged_private_bytes += len(payload)
                target.data_size = base + len(payload)
                # Decode checked each record against this payload: shifted by
                # base it stays inside the merged payload, inside the signed
                # r_address range while the payload ends by 2 GiB, and on the
                # instruction grid while a code base is 4-aligned.
                relocations_proven = relocations_proven and (
                    base + len(payload) <= 0x80000000
                    and (not input_is_code or base % 4 == 0)
                )
            if not input_is_code:
                target.proven_includes_data = True
            ordered_text = False
            if (direct_text and key == _TEXT_KEY and input_is_code
                    and (sec_flags & spec.SECTION_TYPE) == spec.S_REGULAR
                    and len(payload) == sec_size):
                if type(obj) is PackedNativeObject:
                    ordered_text = relocations_proven and (
                        not sec.relocation_count or obj.has_ordered_extern_rows(sec_index - 1)
                    )
                elif not is_native:
                    # Inspection held these rows to the same contract as the
                    # packed decoder. Placement keeps them in range and aligned.
                    ordered_text = (
                        base % 4 == 0 and base + sec_size <= 0x80000000
                        and (not sec["nreloc"]
                             or sec_index in inspected_inputs[index].ordered_text_sections)
                    )
            if not ordered_text:
                target.ordered_text_only = False
            bases[sec_index] = base
            input_section_addr[key] = (sec_addr, base)
            target.data_in_code.extend(
                DataInCodeRegion(
                    offset=base + region.offset,
                    length=region.length,
                    kind=region.kind,
                )
                for region in data_regions_by_section.get(sec_index, ())
            )

            relocation_reads.append((
                obj, sec, symbols, local_rename, base,
                relocation_symbol_names, sections,
            ))
            relocation_owners.append((
                target, relocations_proven, input_section_addr, input_merged_key,
            ))
            relocation_read_bytes += sec_size

        _merge_input_symbols(
            index, symbols, relocation_target_indices[index], sections,
            section_addrs, local_rename, bases, input_merged_key,
            external_definitions, merged, defined, referenced,
            weak_references, strong_references,
        )

    if direct_text:
        # Each source owns a disjoint interval, with strictly ordered,
        # aligned extern rows proven at packed decode or Mach-O inspection. All of its
        # undefined symbols were recorded by _merge_input_symbols, including
        # weak references. No section target or companion can be present.
        # Decide for the entire merged chunk before omitting any read.
        ordinary_reads = []
        ordinary_owners = []
        for position in range(len(relocation_reads)):
            owner = relocation_owners[position]
            target = owner[0]
            item = relocation_reads[position]
            if target.ordered_text_only:
                obj, sec, symbols, local_rename, base, names, sections = item
                text_key = (target.segname, target.sectname)
                span = None
                if type(obj) is PackedNativeObject:
                    if sec.relocation_count:
                        span = (obj.encoded, sec.data_size, sec.relocation_offset,
                                sec.relocation_count, False, base, names)
                elif sec["nreloc"]:
                    # Copy only the row table, so the span does not keep the
                    # whole input alive until the final view is built.
                    count = sec["nreloc"]
                    rows = obj.data[sec["reloff"]:sec["reloff"] + count * 8]
                    span = (rows, sec["size"], 0, count, True, base, names)
                if span is not None:
                    if text_key not in text_spans:
                        text_spans[text_key] = []
                    text_spans[text_key].append(span)
            else:
                ordinary_reads.append(item)
                ordinary_owners.append(owner)
        relocation_reads = ordinary_reads
        relocation_owners = ordinary_owners
        ordinary_owners = None
        item = None

    # A read error is reported after the placement loop's own errors and,
    # among reads, for the earliest input section, as the pool re-raises it.
    try:
        relocation_lists = ordered_parallel_map(
            relocation_reads, _read_placed_section_relocations,
            total_bytes=relocation_read_bytes, jobs=cpu_bound_link_jobs(),
        )
    except ParallelLinkError as exc:
        raise LinkError(f"parallel relocation reading failed: {exc}") from exc
    relocation_reads.clear()
    for position in range(len(relocation_owners)):
        target, relocations_proven, input_addrs, input_keys = relocation_owners[position]
        for reloc in relocation_lists[position]:
            if reloc.section is None:
                target.relocations.append(reloc)
                referenced.add(reloc.symbol)
                if reloc.minuend is not None:
                    referenced.add(reloc.minuend)
            else:
                # The stored value is an address in THIS input's space;
                # record what it has to be rebased by once the merged
                # layout is known.
                rebases.append((target, reloc, input_addrs, input_keys))
        relocation_lists[position] = None
        if relocations_proven and target.proven_prefix_open:
            target.proven_relocations = len(target.relocations)
        else:
            target.proven_prefix_open = False
    relocation_owners = None
    relocation_lists = None

    if _consume_inputs:
        # The merge loop was the inputs' last use; only the payload views in
        # data_parts still hold their buffers. Retire every other reference
        # now, so each input's buffer is freed by the join that copies its
        # last view instead of surviving until the merged object is built.
        # Borrowed API inputs keep their existing lifetime and contents.
        objects.clear()
        indexed_objects.clear()
        inspected_inputs.clear()
        parsed_objects.clear()
        symbol_tables.clear()
        relocation_target_indices.clear()
        obj = None
        sections = None
        symbols = None
        sec = None
        # The last ordinary section may still be a memoryview into its PCO.
        # Drop this local too: data_parts must own every remaining view so
        # the joins below really release the inputs before their budget credit.
        payload = None
        external_definitions = None
        local_renames = None

    # Keep each input payload once while calculating offsets. Growing the
    # merged bytearray for every object copies an ever-larger prefix in the
    # native runtime. Keep the joined bytes immutable until an actual section
    # rebase needs a write, so unchanged text is not copied into a bytearray
    # here and back into bytes at the output boundary. Every input spreads its
    # payloads over the data sections but over at most a few consecutive text
    # chunks, so joining the data sections first lets each text chunk's join
    # free the inputs whose text ends in it: the peak is about one copy of the
    # inputs plus one chunk, not two copies.
    for key in sorted(merged, key=_is_text_chunk_key):
        section = merged[key]
        section.data = b"".join(section.data_parts)
        section.data_parts.clear()
    if _consume_inputs:
        input_raw_bytes = 0

    if merge_timing is not None:
        try:
            merge_timing.complete("macho_merge_inputs", merge_started)
            merge_started = merge_timing.begin("macho_merge_stackmaps")
        except BaseException:
            merge_timing = None

    if stack_map_payloads:
        try:
            if direct_text and _NATIVE_PAYLOAD_READS:
                # Each snapshot is a detached byte string. Release it once
                # its validated records have been copied into the merge.
                stack_payload, stack_address_offsets = merge_stack_map_payloads(
                    stack_map_payloads, _consume_payloads=True,
                )
            elif compact_budget is None:
                stack_payload, stack_address_offsets = merge_stack_map_payloads(
                    tuple(stack_map_payloads)
                )
            else:
                compact_budget.check_peak(
                    input_raw_bytes
                    + sum(len(section.data) for section in merged.values())
                    + 3 * stack_map_snapshot_bytes,
                    entries=len(stack_map_symbol_by_function_id),
                    label="Mach-O merged stack-map buffers",
                )
                previous_retained_bytes = compact_budget.retained_bytes
                compact_budget.retained_bytes = (
                    previous_retained_bytes + input_raw_bytes
                    + sum(len(section.data) for section in merged.values())
                )
                try:
                    stack_payload, stack_address_offsets = merge_stack_map_payloads(
                        tuple(stack_map_payloads), compact_budget=compact_budget,
                    )
                finally:
                    compact_budget.retained_bytes = previous_retained_bytes
            # The merged table owns its bytes, including during transcoding.
            stack_map_payloads = None
            if _final_executable and precise_stackmap_runtime_format() == RUNTIME_TABLE_VERSION:
                if compact_budget is not None:
                    compact_budget.check_peak(
                        input_raw_bytes
                        + sum(len(section.data) for section in merged.values())
                        + 4 * len(stack_payload),
                        entries=len(stack_address_offsets),
                        label="Mach-O runtime stack-map table",
                    )
                stack_payload, stack_address_offsets = transcode_runtime_table(
                    stack_payload, stack_address_offsets,
                )
        except PreciseStackMapError as exc:
            raise LinkError(f"merged stack-map table is invalid: {exc}") from exc
        stack_key = ("__DATA", "__pcc_stackmaps")
        stack_section = _MergedSection(
            stack_key[0], stack_key[1], spec.S_REGULAR,
            align_log2=3,
            data=stack_payload,
        )
        for function_id, address_offset in stack_address_offsets:
            symbol = stack_map_symbol_by_function_id[function_id]
            stack_section.relocations.append(Relocation(
                offset=address_offset,
                symbol=symbol,
                type=spec.ARM64_RELOC_UNSIGNED,
                pcrel=False,
                length=3,
            ))
        merged[stack_key] = stack_section
        order.append(stack_key)

    if merge_timing is not None:
        try:
            merge_timing.complete("macho_merge_stackmaps", merge_started)
            merge_started = merge_timing.begin("macho_merge_final_view")
        except BaseException:
            merge_timing = None

    # An unresolved symbol is valid in an MH_OBJECT: preserve it for the
    # eventual final link rather than guessing a definition.
    unresolved = sorted(referenced - defined)
    weak_unresolved = tuple(sorted(set(unresolved) & (weak_references - strong_references)))

    # Segment order decides every symbol's address; within a segment,
    # zerofill sections must come last (ld rejects content after zerofill).
    seg_rank = {"__TEXT": 0, "__DATA_CONST": 1, "__DATA": 2}
    appearance = {key: i for i, key in enumerate(order)}
    order.sort(key=lambda key: (
        seg_rank.get(key[0], 3),
        1 if (merged[key].zerofill_size and not merged[key].data) else 0,
        appearance[key],
    ))

    # A section-target relocation stores an address in its input's address
    # space. The input's target section moved to `base` inside the merged
    # section, so the stored value is rebased by (base - old section addr).
    # The merged section's own final address is added by the consumer (the
    # executable linker) or left at the object's section addr (relocatable
    # output), exactly as ld -r leaves it.
    import struct as _struct
    # Where each defined symbol landed, so a rebased address can be named.
    symbol_at: dict[tuple[tuple[str, str], int], str] = {}
    if rebases:
        for key, section in merged.items():
            for sym in section.symbols:
                if not sym.weak_definition:
                    symbol_at.setdefault((key, sym.offset), sym.name)

    for target, entry, input_addrs, input_keys in rebases:
        offset = entry.offset
        target_key = entry.section
        assert target_key is not None
        if target_key not in input_addrs:
            raise LinkError(
                f"section-target relocation names {target_key}, which the "
                "same input does not contain"
            )
        old_addr, new_base = input_addrs[target_key]
        merged_target_key = input_keys.get(target_key, target_key)
        if not isinstance(target.data, bytearray):
            target.data = bytearray(target.data)
        stored, = _struct.unpack_from("<Q", target.data, offset)
        rebased = (stored - old_addr + new_base) & _U64_MASK
        # The read above proved the field lies inside the payload. It takes a
        # negative offset from the end, as this store then does.
        start = offset if offset >= 0 else offset + len(target.data)
        target.data[start:start + 8] = b"\0" * 8

        # `ld -r` re-points these at the SYMBOL that owns the address and
        # zeroes the field, rather than keeping a section target with the
        # address baked in — which survives any later reordering, so pcc
        # does the same whenever a defined symbol sits exactly there.
        # Debug consumers inspect MH_OBJECT addresses directly. Keep their
        # section targets instead of replacing the address with a zero-valued
        # external-symbol addend, which would overlap all function ranges.
        owner = None if target.segname == "__DWARF" else symbol_at.get((merged_target_key, rebased))
        if owner is not None:
            target.relocations.append(new_relocation(
                offset, owner, entry.type, entry.pcrel, entry.length, 0,
                None, None, None,
            ))
            referenced.add(owner)
        else:
            target.relocations.append(new_relocation(
                offset, "", entry.type, entry.pcrel, entry.length, 0,
                merged_target_key, None, rebased,
            ))

    # These private tables have finished their last semantic use. In
    # particular, rebases still owns the source records that were replaced.
    rebases = None
    symbol_at = None
    defined = None
    referenced = None
    local_renames = None

    out_sections = []
    proven_relocations = []
    for key in order:
        m = merged[key]
        # A data input's records were not held to the instruction grid at
        # decode; once attributes make the merged section code, they are.
        if m.proven_includes_data and m.flags & spec.S_ATTR_PURE_INSTRUCTIONS:
            proven_relocations.append(0)
        else:
            proven_relocations.append(m.proven_relocations)
        zero = m.zerofill_size if not m.data else 0
        payload = bytes(m.data)
        # A rebased section was a bytearray; bytes() copied it, so drop the
        # bytearray now instead of keeping both until every section is built.
        m.data = b""
        out_sections.append(Section(
            sectname=m.sectname, segname=m.segname,
            data=payload,
            align_log2=m.align_log2, flags=m.flags,
            symbols=tuple(sorted(m.symbols, key=lambda s: s.offset)),
            # This is a fresh merge buffer, independent of every caller input.
            # Transfer it so indexing can retire source records incrementally.
            relocations=m.relocations,
            data_in_code=tuple(sorted(
                m.data_in_code, key=lambda region: region.offset,
            )),
            zerofill_size=zero,
        ))
    try:
        if _source_view:
            if compact_budget is not None:
                result = OwnedMergedSourceView(
                    out_sections, undefined=unresolved, weak_undefined=weak_unresolved,
                    proven_relocations=tuple(proven_relocations),
                    compact_budget=compact_budget,
                )
            else:
                result = OwnedMergedSourceView(
                    out_sections, undefined=unresolved, weak_undefined=weak_unresolved,
                    proven_relocations=tuple(proven_relocations),
                )
            if text_spans:
                result._install_ordered_text_rows(text_spans)
            # Keep the managed owner live across diagnostic allocation/GC.
            # An exception above deliberately leaves this phase incomplete.
            if merge_timing is not None:
                try:
                    merge_timing.complete("macho_merge_final_view", merge_started)
                except BaseException:
                    pass
            return result
        return NativeObject.from_sections(
            out_sections, undefined=unresolved, weak_undefined=weak_unresolved,
            _consume_relocations=True,
        )
    except (MachOEmitError, NativeObjectError) as exc:
        raise LinkError(f"merged object is outside the proven subset: {exc}") from exc


def link_relocatable(objects: list[LinkInput]) -> bytes:
    """Merge objects into a standard relocatable object, as ``ld -r`` does.

    Standard Mach-O materialisation is kept at this public/external boundary;
    final pcc-to-pcc links call :func:`link_relocatable_native` directly.
    """
    try:
        return link_relocatable_native(list(objects)).to_macho()
    except (MachOEmitError, NativeObjectError) as exc:
        raise LinkError(f"merged object is outside the proven subset: {exc}") from exc
