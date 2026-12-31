"""Indexed internal object representation for pcc-to-pcc links.

LINK-P2-NATIVE-OBJ-FASTPATH: keep standard Mach-O at external boundaries while
the owned assembler/linker path carries already-resolved symbol indices.

``macho_obj.Section`` is the authoring model and Mach-O remains the external
object-file ABI.  Between pcc's assembler and linker, however, serialising an
``MH_OBJECT`` only to parse its load commands, nlist/string table, and
relocation table again is pure overhead.  ``NativeObject`` is that internal
seam: symbols occur once, relocations carry validated integer indices, and a
small versioned codec permits cache/process transport without becoming a
platform object format.

The codec is deliberately not accepted as Mach-O.  Conversion to a standard
object is explicit through :meth:`NativeObject.to_macho`; final executable
images remain ordinary Mach-O and external ``.o``/``.a`` inputs keep using the
normal parser and validation boundary.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import cast

from pcc import i64
from pcc.extern import c_int64, c_ptr, extern, c_obj
from pcc.unsafe import (
    abi_constant,
    calloc,
    free,
    int_to_ptr,
    load_i8,
    load_i32,
    load_i64,
    malloc,
    memset,
    null,
    ptr_is_null,
    ptr_to_int,
    store_i8,
    store_i32,
    store_i64,
)

from . import macho_spec as spec
from .macho_obj import (
    COMPACT_UNWIND_SECTION_FLAGS,
    DataInCodeRegion,
    EH_FRAME_SECTION_FLAGS,
    MachOEmitError,
    MOD_INIT_SECTION_FLAGS,
    PCC_STACKMAP_SECTION_FLAGS,
    Relocation,
    Section,
    TextSymbol,
    _ADDEND_MAX,
    _DATA_IN_CODE_KINDS,
    _DATA_IN_CODE_UNITS,
    _PROVEN_RELOCATION_SHAPES,
    _claim_relocation_offset,
    _empty_text_shape,
    _relocation_offset_bitmap,
    _validate_relocation,
    _validate_section,
    _append_final_link_relocation_fields,
    emit_object,
)
from .macho_parallel import ParallelLinkError, cpu_bound_link_jobs, ordered_parallel_map
from .self_backend_value_arena import CompilerIntArena


class NativeObjectError(Exception):
    """The internal object is malformed or outside the proven object model."""


MAGIC = b"PCCNOBJ\x01"
_NONE_INDEX = 0xFFFFFFFF
_MAX_COUNT = 8_000_000  # merged pcc compiler closure exceeds 1M relocations
_FINAL_LINK_RELOCATION_COUNT_MAX = 0xFFFFFFFF  # Mach-O section nreloc is u32
_MAX_NAME_BYTES = 1_048_576

_HEADER = struct.Struct("<8sII")
_U32 = struct.Struct("<I")
_U64 = struct.Struct("<Q")
_SYMBOL = struct.Struct("<IQI")
_SECTION = struct.Struct("<IIQQII")
_RELOCATION = struct.Struct("<QIIBB2xqIIq")
_FINAL_LINK_RELOCATION = struct.Struct("<IIBBBB")
_DATA_IN_CODE = struct.Struct("<QII")

_SYMBOL_EXTERNAL = 1
_SYMBOL_PRIVATE_EXTERNAL = 2
_SYMBOL_WEAK_REFERENCE = 4
_SYMBOL_WEAK_DEFINITION = 8
_UINT64_MAX = (1 << 64) - 1
_RELOCATION_SCALAR_COUNT = 9
_FINAL_LINK_RELOCATION_SCALAR_COUNT = 6


def _validate_final_link_relocation_count(count: int) -> None:
    """Validate the private merged rows against the section's u32 count.

    Individual public objects retain the stricter _MAX_COUNT contract. A
    transient order key uses up to 31 address bits and 32 index bits, which
    together remain within the nonnegative signed-i64 arena range.
    """
    if count < 0 or count > _FINAL_LINK_RELOCATION_COUNT_MAX:
        raise NativeObjectError("final-link relocation count is outside u32 nreloc range")


def _final_link_order_index_base(count: int) -> int:
    """One power-of-two radix for every encoded/decoded index in a batch."""
    _validate_final_link_relocation_count(count)
    base = 1
    while base < count:
        base *= 2
    return base


_py_bytes_new: "extern" = extern("py_bytes_new", (c_ptr, c_int64), c_obj)


def _native_payload_reads_available() -> bool:
    # Match the owned struct provider: host Python uses the stdlib oracle;
    # pcc lowers these intrinsics to direct loads from rooted bytes objects.
    try:
        return ptr_is_null(null()) != 0
    except NotImplementedError:
        return False


_NATIVE_PAYLOAD_READS = _native_payload_reads_available()


def _relocation_offset_at(data: bytes, start: int):
    """Read only the sort key, after the whole relocation span was checked.

    Unannotated on purpose: the offset is a u64, and a value at or above
    2**63 cannot leave through pcc's raw ``-> int`` (i64) return lane.
    """
    if not _NATIVE_PAYLOAD_READS:
        return _U64.unpack_from(data, start)[0]
    if start < 0 or start > len(data) - 8:
        raise NativeObjectError("truncated pcc-native relocation offset")
    value = load_i64(data, abi_constant("object.bytes.data_offset") + start)
    if value < 0:
        return value + 0x10000000000000000
    return value


def _relocation_fields_at(data: bytes, start: int):
    """Read the fixed 44-byte little-endian wire record without a format loop.

    Keep the bytes object rooted and reload it at each intrinsic, including
    across integer boxing safepoints. Never retain an interior payload pointer
    across allocations. The two signed fields are deliberately unaligned;
    the owned load intrinsics support these byte offsets.
    """
    if not _NATIVE_PAYLOAD_READS:
        return _RELOCATION.unpack_from(data, start)
    if start < 0 or start > len(data) - 44:
        raise NativeObjectError("truncated pcc-native relocation")
    cursor = abi_constant("object.bytes.data_offset") + start
    offset = load_i64(data, cursor)
    if offset < 0:
        offset = offset + 0x10000000000000000
    return (
        offset,
        load_i32(data, cursor + 8) & 0xFFFFFFFF,
        load_i32(data, cursor + 12) & 0xFFFFFFFF,
        load_i8(data, cursor + 16) & 0xFF,
        load_i8(data, cursor + 17) & 0xFF,
        load_i64(data, cursor + 20),
        load_i32(data, cursor + 28) & 0xFFFFFFFF,
        load_i32(data, cursor + 32) & 0xFFFFFFFF,
        load_i64(data, cursor + 36),
    )


@dataclass(frozen=True)
class NativeSymbol:
    name: str
    # Zero denotes undefined; defined sections use Mach-O's one-based index.
    section_index: int
    offset: int
    external: bool
    private_external: bool = False
    weak_reference: bool = False
    weak_definition: bool = False


@dataclass(frozen=True, slots=True)
class NativeRelocation:
    offset: int
    # Indices below are zero-based indices into ``NativeObject.symbols``.
    symbol_index: int | None
    type: int
    pcrel: bool
    length: int = 2
    addend: int = 0
    # Section targets retain Mach-O's one-based section numbering.
    target_section_index: int | None = None
    minuend_index: int | None = None
    target_offset: int | None = None


@dataclass(frozen=True)
class NativeSection:
    segname: str
    sectname: str
    flags: int
    align_log2: int
    data: bytes
    relocations: tuple[NativeRelocation, ...] = ()
    zerofill_size: int = 0
    data_in_code: tuple[DataInCodeRegion, ...] = ()

    @property
    def vm_size(self) -> int:
        section_type = self.flags & spec.SECTION_TYPE
        if section_type in (spec.S_ZEROFILL, 0x12):
            return self.zerofill_size
        return len(self.data)


@dataclass(frozen=True)
class NativeObject:
    sections: tuple[NativeSection, ...]
    symbols: tuple[NativeSymbol, ...]

    def __post_init__(self) -> None:
        _validate_native_object(self)

    @classmethod
    def from_sections(
        cls,
        sections: list[Section] | tuple[Section, ...],
        *,
        undefined: list[str] | tuple[str, ...] = (),
        weak_undefined: tuple[str, ...] = (),
        _consume_relocations: bool = False,
    ) -> "NativeObject":
        """Build the indexed object; normally borrow all source containers.

        The linker may transfer its newly allocated relocation lists with
        ``_consume_relocations``. Each converted entry is then cleared so
        source and indexed record graphs do not coexist in full. This mode
        is only for buffers the caller owns exclusively; ordinary inputs
        remain untouched. Validate the entire input before consuming entries.
        """
        source_sections = tuple(sections)
        undefined_names = tuple(undefined)
        weak_names = set(weak_undefined)
        if not weak_names.issubset(undefined_names):
            raise NativeObjectError("weak references must name undefined symbols")
        _validate_source_sections(source_sections, undefined_names)
        if _consume_relocations:
            for section in source_sections:
                if not isinstance(section.relocations, list):
                    raise NativeObjectError("owned relocation buffers must be lists")

        symbols: list[NativeSymbol] = []
        # Canonical order is visibility, section number, then offset (stable
        # for ties). Stream those partitions instead of retaining a global
        # list of (symbol, section) pairs and tuple-valued sort keys. Merged
        # sections already carry offset-ordered symbols.
        external = False
        while True:
            for section_index, section in enumerate(source_sections, start=1):
                for symbol in _source_symbols_in_offset_order(section):
                    if symbol.external != external:
                        continue
                    symbols.append(NativeSymbol(
                        name=symbol.name,
                        section_index=section_index,
                        offset=symbol.offset,
                        external=symbol.external,
                        private_external=symbol.private_external,
                        weak_definition=symbol.weak_definition,
                    ))
            if external:
                break
            external = True
        for name in sorted(undefined_names):
            symbols.append(NativeSymbol(
                name=name,
                section_index=0,
                offset=0,
                external=True,
                weak_reference=name in weak_names,
            ))

        symbol_index = {symbol.name: index for index, symbol in enumerate(symbols)}
        section_index = {
            (section.segname, section.sectname): index
            for index, section in enumerate(source_sections, start=1)
        }
        native_sections: list[NativeSection] = []
        for section in source_sections:
            relocations: list[NativeRelocation] = []
            source_relocations = section.relocations
            relocation_index = 0
            relocation_count = len(source_relocations)
            while relocation_index < relocation_count:
                relocation: Relocation = source_relocations[relocation_index]
                is_section_target = relocation.section is not None
                relocations.append(NativeRelocation(
                    offset=relocation.offset,
                    symbol_index=(
                        None if is_section_target
                        else symbol_index[relocation.symbol]
                    ),
                    type=relocation.type,
                    pcrel=relocation.pcrel,
                    length=relocation.length,
                    addend=relocation.addend,
                    target_section_index=(
                        section_index[relocation.section]
                        if is_section_target else None
                    ),
                    minuend_index=(
                        symbol_index[relocation.minuend]
                        if relocation.minuend is not None else None
                    ),
                    target_offset=relocation.target_offset,
                ))
                if _consume_relocations:
                    source_relocations[relocation_index] = None
                relocation_index += 1
            native_sections.append(NativeSection(
                segname=section.segname,
                sectname=section.sectname,
                flags=section.flags,
                align_log2=section.align_log2,
                data=bytes(section.data),
                relocations=tuple(relocations),
                zerofill_size=section.zerofill_size,
                data_in_code=tuple(section.data_in_code),
            ))
        return cls(tuple(native_sections), tuple(symbols))

    def to_sections(self) -> tuple[list[Section], list[str]]:
        return self._source_sections(True)

    def _source_relocations(self, section_index: int):
        for native_relocation in self.sections[section_index].relocations:
            target_section = None
            symbol_name = ""
            if native_relocation.target_section_index is not None:
                target = self.sections[
                    native_relocation.target_section_index - 1
                ]
                target_section = (target.segname, target.sectname)
            else:
                assert native_relocation.symbol_index is not None
                symbol_name = self.symbols[
                    native_relocation.symbol_index
                ].name
            minuend = None
            if native_relocation.minuend_index is not None:
                minuend = self.symbols[
                    native_relocation.minuend_index
                ].name
            yield Relocation(
                offset=native_relocation.offset,
                symbol=symbol_name,
                type=native_relocation.type,
                pcrel=native_relocation.pcrel,
                length=native_relocation.length,
                addend=native_relocation.addend,
                section=target_section,
                minuend=minuend,
                target_offset=native_relocation.target_offset,
            )

    def _source_sections(self, include_relocations: bool):
        symbols_by_section: list[list[TextSymbol]] = [
            [] for _section in self.sections
        ]
        undefined: list[str] = []
        for symbol in self.symbols:
            if symbol.section_index == 0:
                undefined.append(symbol.name)
                continue
            symbols_by_section[symbol.section_index - 1].append(TextSymbol(
                name=symbol.name,
                offset=symbol.offset,
                external=symbol.external,
                private_external=symbol.private_external,
                weak_definition=symbol.weak_definition,
            ))

        sections: list[Section] = []
        for source_index, native_section in enumerate(self.sections):
            relocations = (
                tuple(self._source_relocations(source_index))
                if include_relocations else ()
            )
            sections.append(Section(
                sectname=native_section.sectname,
                segname=native_section.segname,
                data=native_section.data,
                align_log2=native_section.align_log2,
                flags=native_section.flags,
                symbols=tuple(symbols_by_section[source_index]),
                relocations=tuple(relocations),
                zerofill_size=native_section.zerofill_size,
                data_in_code=native_section.data_in_code,
            ))
        return sections, undefined

    def to_macho(self, *, target_triple: str = "") -> bytes:
        """Materialise a standard MH_OBJECT at an explicit external boundary."""
        sections, undefined = self.to_sections()
        return emit_object(
            sections, undefined=undefined,
            weak_undefined=tuple(s.name for s in self.symbols if s.weak_reference),
            target_triple=target_triple,
        )

    def link_view(self) -> "NativeObjectView":
        """Return the cached-table interface consumed by the Mach-O linker."""
        return NativeObjectView(self)


@dataclass(frozen=True, slots=True)
class PackedNativeSymbol:
    """One symbol descriptor retained by the read-only codec view."""

    name: str
    section_index: int
    offset: int
    flags: int

    @property
    def external(self) -> bool:
        return bool(self.flags & _SYMBOL_EXTERNAL)

    @property
    def private_external(self) -> bool:
        return bool(self.flags & _SYMBOL_PRIVATE_EXTERNAL)

    @property
    def weak_reference(self) -> bool:
        return bool(self.flags & _SYMBOL_WEAK_REFERENCE)

    @property
    def weak_definition(self) -> bool:
        return bool(self.flags & _SYMBOL_WEAK_DEFINITION)


@dataclass(frozen=True, slots=True)
class PackedNativeSection:
    """Section metadata plus spans into one immutable encoded object."""

    segname: str
    sectname: str
    flags: int
    align_log2: int
    zerofill_size: int
    data_offset: int
    data_size: int
    relocation_offset: int
    relocation_count: int
    data_in_code: tuple[tuple[int, int, int], ...]
    relocation_order: int

    @property
    def vm_size(self) -> int:
        section_type = self.flags & spec.SECTION_TYPE
        if section_type in (spec.S_ZEROFILL, 0x12):
            return self.zerofill_size
        return self.data_size


class PackedNativeObject:
    """Fully validated read-only view of exact encoded ``.pco`` bytes.

    Symbols and sections are small descriptors.  Relocations remain fixed-size
    records in ``encoded`` and are unpacked only while the linker consumes
    them; no input ``NativeRelocation`` graph or duplicate payload buffer is
    built.
    """

    is_pcc_packed_object = True

    def __init__(
        self,
        encoded: bytes,
        sections: tuple[PackedNativeSection, ...],
        symbols: tuple[PackedNativeSymbol, ...],
    ) -> None:
        self.encoded = encoded
        self.sections = sections
        self.symbols = symbols
        self.relocation_target_indices: frozenset[int] = frozenset()
        self._ordered_extern_proof = None

    def has_ordered_extern_rows(self, index: int) -> bool:
        # Only the decoder can establish this proof. A manually constructed
        # view, or a view whose backing fields were replaced, must be read.
        proof = self._ordered_extern_proof
        return (proof is not None and self.encoded is proof[0]
                and self.sections is proof[1] and self.symbols is proof[2]
                and self.relocation_target_indices is proof[3] and index in proof[4])

    def section_data(self, section_index: int) -> object:
        # Host execution returns a zero-copy memoryview.  The pcc frontend does
        # not yet model memoryview slicing faithfully, so keep the public
        # static boundary generic instead of claiming the inferred bytes type.
        section = self.sections[section_index]
        start = section.data_offset
        return memoryview(self.encoded)[start:start + section.data_size]

    def relocation_fields(self, section_index: int):
        section = self.sections[section_index]
        count = section.relocation_count
        if section.relocation_order < 0:
            indices = range(count)
        elif section.relocation_order > 0:
            indices = range(count - 1, -1, -1)
        else:
            indices = _packed_relocation_sort_indices(self, section)
        for index in indices:
            yield _relocation_fields_at(
                self.encoded,
                section.relocation_offset + index * _RELOCATION.size,
            )

    def decoded_relocations(self, section_index: int):
        for fields in self.relocation_fields(section_index):
            yield (
                fields[0],
                _decode_index(fields[1]),
                fields[2],
                bool(fields[3]),
                fields[4],
                fields[5],
                _decode_index(fields[6]),
                _decode_index(fields[7]),
                None if fields[8] == -1 else fields[8],
            )


def _validate_source_section_names(
    section: Section, seen: set[str], seen_zerofill_segments: set[str],
) -> None:
    """Validate source names and ordering without reading the payload."""
    if section.is_zerofill:
        seen_zerofill_segments.add(section.segname)
    elif section.segname in seen_zerofill_segments:
        raise MachOEmitError(
            f"content section {section.sectname} after a zerofill "
            "section"
        )
    for symbol in section.symbols:
        if "\0" in symbol.name:
            raise MachOEmitError(
                f"symbol name {symbol.name!r} contains NUL"
            )
        if symbol.name in seen:
            raise MachOEmitError(
                f"duplicate symbol {symbol.name!r}"
            )
        seen.add(symbol.name)


def _validate_source_undefined_names(undefined: tuple[str, ...], seen: set[str]) -> None:
    """Complete the source-name domain before validating relocations."""
    if not seen:
        raise MachOEmitError("at least one defined symbol is required")
    for name in undefined:
        if not isinstance(name, str) or not name or not name.isascii():
            raise MachOEmitError(f"bad undefined symbol name {name!r}")
        if "\0" in name:
            raise MachOEmitError(f"symbol name {name!r} contains NUL")
        if name in seen:
            raise MachOEmitError(
                f"symbol {name!r} both defined and undefined"
            )
        seen.add(name)


def _validate_source_section_relocations(
    section: Section, known: dict[str, int],
    section_by_name: dict[tuple[str, str], Section], relocations,
    count: int, proven: int = 0,
) -> None:
    """Validate one payload window against the complete source metadata."""
    relocation_offsets: set[int] = set()
    offset_bitmap = _relocation_offset_bitmap(len(section.data), count)
    if not 0 <= proven <= count:
        raise MachOEmitError(
            "proven relocation prefix exceeds the records of "
            f"{section.segname},{section.sectname}"
        )
    if proven:
        data_size = len(section.data)
        for index in range(count):
            relocation = relocations[index]
            if index < proven:
                if not (
                    0 <= relocation.offset
                    <= data_size - (1 << relocation.length)
                ):
                    raise MachOEmitError(
                        f"relocation offset {relocation.offset} "
                        f"outside {section.sectname}"
                    )
            else:
                _validate_relocation(
                    section, relocation, known, section_by_name,
                )
            if not _claim_relocation_offset(
                relocation.offset, offset_bitmap, relocation_offsets,
            ):
                raise MachOEmitError(
                    "multiple relocation requests at offset "
                    f"{relocation.offset} in {section.segname},"
                    f"{section.sectname}"
                )
        return
    for relocation in relocations:
        _validate_relocation(
            section, relocation, known, section_by_name,
        )
        if not _claim_relocation_offset(
            relocation.offset, offset_bitmap, relocation_offsets,
        ):
            raise MachOEmitError(
                "multiple relocation requests at offset "
                f"{relocation.offset} in {section.segname},"
                f"{section.sectname}"
            )


def _validate_source_sections(
    sections: tuple[Section, ...],
    undefined: tuple[str, ...],
    *,
    relocation_source=None,
    relocation_counts=None,
    proven_relocations=None,
    compact_budget=None,
) -> None:
    # ``proven_relocations[i]`` leading records of section i were validated
    # at packed decode against their input section, and the merge that
    # shifted them proved they stay in range and on the instruction grid
    # (see ``link_relocatable_native``).  Those records are only bounds
    # checked and claimed here; every other record is validated in full.
    try:
        if not sections:
            raise MachOEmitError("at least one section is required")
        if len({(s.segname, s.sectname) for s in sections}) != len(sections):
            raise MachOEmitError("duplicate section names")
        seen: set[str] = set()
        seen_zerofill_segments: set[str] = set()
        for section_index, section in enumerate(sections):
            if compact_budget is not None:
                if relocation_source is None:
                    _validate_section(section, compact_budget=compact_budget)
                else:
                    _validate_section(
                        section,
                        relocations=relocation_source(section_index),
                        relocation_count=relocation_counts[section_index],
                        compact_budget=compact_budget,
                    )
            elif relocation_source is None:
                _validate_section(section)
            else:
                _validate_section(
                    section,
                    relocations=relocation_source(section_index),
                    relocation_count=relocation_counts[section_index],
                )
            _validate_source_section_names(
                section, seen, seen_zerofill_segments,
            )
        _validate_source_undefined_names(undefined, seen)
        section_by_name = {
            (section.segname, section.sectname): section
            for section in sections
        }
        known = dict.fromkeys(seen, 0)
        if relocation_source is None:
            # Each section's records are checked against shared, read-only
            # source metadata only, so sections are independent work.
            items = []
            for section_index, section in enumerate(sections):
                count = (
                    len(section.relocations) if relocation_counts is None
                    else relocation_counts[section_index]
                )
                proven = 0
                if proven_relocations is not None:
                    proven = proven_relocations[section_index]
                items.append((
                    section, known, section_by_name, section.relocations,
                    count, proven,
                ))
            _ordered_section_map(
                items, _validate_source_section_item, _section_bytes(sections),
            )
            return
        for section_index, section in enumerate(sections):
            count = (
                len(section.relocations) if relocation_counts is None
                else relocation_counts[section_index]
            )
            _validate_source_section_relocations(
                section, known, section_by_name,
                relocation_source(section_index), count, 0,
            )
    except MachOEmitError as exc:
        raise NativeObjectError(str(exc)) from exc


def _section_bytes(sections) -> int:
    total = 0
    for section in sections:
        total += len(section.data)
    return total


def _ordered_section_map(items, function, total_bytes: int) -> list:
    """Run one independent step per section on the link's ordered pool.

    Results keep section order and the lowest failing section's error is
    raised after every worker joins, so the outcome and the diagnostic match a
    serial walk.  A GIL-bound host runs the steps inline.
    """
    try:
        return ordered_parallel_map(
            items, function, total_bytes=total_bytes, jobs=cpu_bound_link_jobs(),
        )
    except ParallelLinkError as exc:
        raise NativeObjectError(str(exc)) from exc


def _validate_source_section_item(item) -> None:
    section, known, section_by_name, relocations, count, proven = item
    _validate_source_section_relocations(
        section, known, section_by_name, relocations, count, proven,
    )


def _validate_native_object(obj: NativeObject) -> None:
    if not isinstance(obj, NativeObject):
        raise NativeObjectError("expected a NativeObject instance")
    if not isinstance(obj.sections, tuple):
        raise NativeObjectError("native object sections must be a tuple")
    if not obj.sections or len(obj.sections) > _MAX_COUNT:
        raise NativeObjectError("native object has an invalid section count")
    if not isinstance(obj.symbols, tuple):
        raise NativeObjectError("native object symbols must be a tuple")
    if not obj.symbols or len(obj.symbols) > _MAX_COUNT:
        raise NativeObjectError("native object has an invalid symbol count")

    seen_names: set[str] = set()
    saw_external_definition = False
    saw_undefined = False
    last_defined_key: dict[bool, tuple[int, int] | None] = {
        False: None,
        True: None,
    }
    last_undefined_name: str | None = None
    for symbol in obj.symbols:
        if not isinstance(symbol, NativeSymbol):
            raise NativeObjectError("native object has a non-symbol entry")
        _validate_name(symbol.name, "symbol")
        if symbol.name in seen_names:
            raise NativeObjectError(
                f"native object duplicates symbol {symbol.name!r}"
            )
        seen_names.add(symbol.name)
        if not isinstance(symbol.section_index, int) or isinstance(
            symbol.section_index, bool
        ):
            raise NativeObjectError("symbol section index must be an integer")
        if not isinstance(symbol.offset, int) or isinstance(symbol.offset, bool):
            raise NativeObjectError("symbol offset must be an integer")
        if not 0 <= symbol.offset <= _UINT64_MAX:
            raise NativeObjectError("symbol offset is outside uint64 range")
        if not isinstance(symbol.external, bool) or not isinstance(
            symbol.private_external, bool
        ):
            raise NativeObjectError("symbol visibility flags must be boolean")
        if not isinstance(symbol.weak_reference, bool):
            raise NativeObjectError("weak reference flag must be boolean")
        if symbol.weak_reference and symbol.section_index:
            raise NativeObjectError("weak reference must be undefined")
        if not isinstance(symbol.weak_definition, bool):
            raise NativeObjectError("weak definition flag must be boolean")
        if symbol.weak_definition and (not symbol.external or not symbol.section_index):
            raise NativeObjectError("weak definition must be externally defined")
        if symbol.section_index == 0:
            saw_undefined = True
            if not symbol.external or symbol.private_external or symbol.offset != 0:
                raise NativeObjectError(
                    f"undefined symbol {symbol.name!r} has invalid attributes"
                )
            if (
                last_undefined_name is not None
                and symbol.name < last_undefined_name
            ):
                raise NativeObjectError(
                    "undefined symbols are not in canonical name order"
                )
            last_undefined_name = symbol.name
        else:
            if saw_undefined:
                raise NativeObjectError(
                    "defined symbol appears after the undefined partition"
                )
            if not 1 <= symbol.section_index <= len(obj.sections):
                raise NativeObjectError(
                    f"symbol {symbol.name!r} names section "
                    f"{symbol.section_index}"
                )
            if symbol.private_external and not symbol.external:
                raise NativeObjectError(
                    f"private-extern symbol {symbol.name!r} is not external"
                )
            if symbol.external:
                saw_external_definition = True
            elif saw_external_definition:
                raise NativeObjectError(
                    "local symbol appears after the external partition"
                )
            defined_key = (symbol.section_index, symbol.offset)
            previous_key = last_defined_key[symbol.external]
            if previous_key is not None and defined_key < previous_key:
                visibility = "external" if symbol.external else "local"
                raise NativeObjectError(
                    f"{visibility} symbols are not in canonical section order"
                )
            last_defined_key[symbol.external] = defined_key

    section_names: set[tuple[str, str]] = set()
    vm_cursor = 0
    for section in obj.sections:
        if not isinstance(section, NativeSection):
            raise NativeObjectError("native object has a non-section entry")
        _validate_name(section.segname, "segment")
        _validate_name(section.sectname, "section")
        if len(section.segname) > 16 or len(section.sectname) > 16:
            raise NativeObjectError("segment/section name exceeds 16 bytes")
        key = (section.segname, section.sectname)
        if key in section_names:
            raise NativeObjectError(f"native object duplicates section {key!r}")
        section_names.add(key)
        _validate_uint(section.flags, 32, "section flags")
        _validate_uint(section.align_log2, 32, "section alignment")
        _validate_uint(section.zerofill_size, 64, "section zerofill size")
        if not isinstance(section.data, bytes):
            raise NativeObjectError("native section payload must be bytes")
        if not isinstance(section.relocations, tuple):
            raise NativeObjectError("native section relocations must be a tuple")
        if len(section.relocations) > _MAX_COUNT:
            raise NativeObjectError("native section has too many relocations")
        if not isinstance(section.data_in_code, tuple):
            raise NativeObjectError("native data-in-code entries must be a tuple")
        if len(section.data_in_code) > _MAX_COUNT:
            raise NativeObjectError("native section has too many data-in-code entries")
        for region in section.data_in_code:
            if not isinstance(region, DataInCodeRegion):
                raise NativeObjectError("native object has a bad data-in-code entry")

        # Mach-O's section addresses and sizes are uint64. Validate the whole
        # internal layout here so a malformed cache artifact cannot escape as
        # a late struct.pack OverflowError at the external boundary.
        if section.align_log2 > 31:
            raise NativeObjectError("native section alignment exceeds 31")
        vm_cursor = _align_up(vm_cursor, section.align_log2)
        if vm_cursor > _UINT64_MAX - section.vm_size:
            raise NativeObjectError("native object virtual layout exceeds uint64")
        vm_cursor += section.vm_size

        for relocation in section.relocations:
            if not isinstance(relocation, NativeRelocation):
                raise NativeObjectError("native object has a bad relocation entry")
            _validate_uint(relocation.offset, 64, "relocation offset")
            _validate_uint(relocation.type, 32, "relocation type")
            _validate_uint(relocation.length, 8, "relocation length")
            _validate_sint(relocation.addend, 64, "relocation addend")
            if not isinstance(relocation.pcrel, bool):
                raise NativeObjectError("relocation pcrel must be boolean")
            if relocation.target_offset is not None:
                _validate_sint(
                    relocation.target_offset,
                    64,
                    "relocation target offset",
                )
            has_symbol = relocation.symbol_index is not None
            has_section = relocation.target_section_index is not None
            if has_symbol == has_section:
                raise NativeObjectError(
                    "relocation must name exactly one symbol or section"
                )
            if has_symbol:
                _validate_index(
                    relocation.symbol_index,
                    len(obj.symbols),
                    "relocation symbol",
                )
            if has_section:
                _validate_index(
                    relocation.target_section_index,
                    len(obj.sections),
                    "relocation target section",
                    one_based=True,
                )
            if relocation.minuend_index is not None:
                _validate_index(
                    relocation.minuend_index,
                    len(obj.symbols),
                    "relocation minuend symbol",
                )

    # The source-format validators remain authoritative, but their rows are
    # generated on demand instead of retaining a second full relocation graph.
    sections, undefined = obj._source_sections(False)
    _validate_source_sections(
        tuple(sections), tuple(undefined),
        relocation_source=obj._source_relocations,
        relocation_counts=tuple(len(section.relocations) for section in obj.sections),
    )


def _validate_index(
    value: object,
    count: int,
    context: str,
    *,
    one_based: bool = False,
) -> None:
    # ``type(x) is int`` is the paired isinstance check in one test; see the
    # note in ``macho_obj._validate_relocation``.  These three run tens of
    # millions of times per stage1 link.
    if type(value) is not int:
        raise NativeObjectError(f"{context} index must be an integer")
    lower = 1 if one_based else 0
    upper = count + 1 if one_based else count
    if not lower <= value < upper:
        raise NativeObjectError(f"{context} index {value} is out of range")


def _validate_uint(value: object, bits: int, context: str) -> None:
    if type(value) is not int:
        raise NativeObjectError(f"{context} must be an integer")
    limit = (1 << bits) - 1
    if not 0 <= value <= limit:
        raise NativeObjectError(f"{context} is outside uint{bits} range")


def _validate_sint(value: object, bits: int, context: str) -> None:
    if type(value) is not int:
        raise NativeObjectError(f"{context} must be an integer")
    lower = -(1 << (bits - 1))
    upper = (1 << (bits - 1)) - 1
    if not lower <= value <= upper:
        raise NativeObjectError(f"{context} is outside int{bits} range")


def _validate_name(value: str, context: str) -> None:
    if (
        not isinstance(value, str)
        or not value
        or not value.isascii()
        or "\0" in value
    ):
        raise NativeObjectError(f"bad {context} name {value!r}")
    if len(value) > _MAX_NAME_BYTES:
        raise NativeObjectError(f"{context} name is unreasonably large")


def _align_up(value: int, align_log2: int) -> int:
    mask = (1 << align_log2) - 1
    return (value + mask) & ~mask


class NativeObjectView:
    """MachOObject-shaped view backed by indexed, already-decoded tables."""

    is_pcc_native_object = True

    def __init__(self, native: NativeObject):
        self.native = native
        addrs: list[int] = []
        vm_cursor = 0
        for section in native.sections:
            vm_cursor = _align_up(vm_cursor, section.align_log2)
            addrs.append(vm_cursor)
            vm_cursor += section.vm_size

        payloads: list[bytes | bytearray] = [section.data for section in native.sections]
        for section_index, section in enumerate(native.sections):
            for relocation in section.relocations:
                if relocation.target_section_index is None:
                    continue
                width = 1 << relocation.length
                start = relocation.offset
                stored = int.from_bytes(
                    payloads[section_index][start:start + width], "little"
                )
                target_index = relocation.target_section_index - 1
                target_addr = addrs[target_index]
                target_size = native.sections[target_index].vm_size
                if relocation.target_offset is not None:
                    if stored:
                        raise NativeObjectError(
                            "section-target relocation with target_offset "
                            "must have a zero-filled field"
                        )
                    target_value = target_addr + relocation.target_offset
                elif target_addr <= stored < target_addr + target_size:
                    target_value = stored
                elif 0 <= stored < target_size:
                    target_value = target_addr + stored
                else:
                    raise NativeObjectError(
                        f"section-target value {stored} is outside section "
                        f"{relocation.target_section_index}"
                    )
                if target_value >= 1 << (width * 8):
                    raise NativeObjectError(
                        "section-target value does not fit relocation width"
                    )
                encoded_target = target_value.to_bytes(width, "little")
                if not isinstance(payloads[section_index], bytearray):
                    payloads[section_index] = bytearray(payloads[section_index])
                encoded_index = 0
                while encoded_index < width:
                    payloads[section_index][start + encoded_index] = encoded_target[
                        encoded_index
                    ]
                    encoded_index += 1

        file_size = 0
        self._payloads = payloads
        self._data_cache: bytes | None = None
        self._sections: list[dict] = []
        for index, section in enumerate(native.sections):
            if section.vm_size == section.zerofill_size and section.zerofill_size:
                file_offset = 0
            else:
                file_offset = _align_up(file_size, section.align_log2)
                file_size = file_offset + len(payloads[index])
            self._sections.append({
                "segname_str": section.segname,
                "sectname_str": section.sectname,
                "flags": section.flags,
                "align": section.align_log2,
                "addr": addrs[index],
                "offset": file_offset,
                "size": section.vm_size,
                "nreloc": _raw_relocation_count(section),
                "_pcc_native_index": index,
            })
        self._symbols: list[dict] = []
        for symbol in native.symbols:
            if symbol.section_index:
                n_type = spec.N_SECT
                if symbol.external:
                    n_type |= spec.N_EXT
                if symbol.private_external:
                    n_type |= spec.N_PEXT
                n_value = addrs[symbol.section_index - 1] + symbol.offset
            else:
                n_type = spec.N_UNDF | spec.N_EXT
                n_value = 0
            self._symbols.append({
                "name": symbol.name,
                "n_type": n_type,
                "n_sect": symbol.section_index,
                "n_desc": ((spec.N_WEAK_REF if symbol.weak_reference else 0)
                           | (spec.N_WEAK_DEF if symbol.weak_definition else 0)),
                "n_value": n_value,
            })

        # The public Mach-O-shaped API can still materialize a section table,
        # but the executable linker only walks rows. Keep its two passes from
        # retaining millions of dictionary projections beside native records.
        self._relocations: dict[int, list[dict]] = {}
        self._data_in_code: list[dict] = []
        for index, section in enumerate(native.sections):
            for region in section.data_in_code:
                self._data_in_code.append({
                    "offset": addrs[index] + region.offset,
                    "length": region.length,
                    "kind": region.kind,
                })
        self.header = {
            "filetype": spec.MH_OBJECT,
            "cputype": spec.CPU_TYPE_ARM64,
            "cpusubtype": spec.CPU_SUBTYPE_ARM64_ALL,
        }
        self.commands: tuple = ()

    @property
    def data(self) -> bytes:
        """Materialize the legacy flat view only for callers requesting it."""
        if self._data_cache is None:
            chunks: list[bytes] = []
            cursor = 0
            for index, section in enumerate(self.native.sections):
                if section.zerofill_size:
                    continue
                offset = self._sections[index]["offset"]
                chunks.append(b"\0" * (offset - cursor))
                payload = bytes(self._payloads[index])
                chunks.append(payload)
                cursor = offset + len(payload)
            self._data_cache = b"".join(chunks)
        return self._data_cache

    @data.setter
    def data(self, value: bytes) -> None:
        self._data_cache = value

    def section_data(self, section: dict) -> bytes | bytearray:
        index = self._relocation_section_index(section)
        if self._data_cache is not None:
            start = section["offset"]
            return self._data_cache[start:start + section["size"]]
        return self._payloads[index]

    def sections(self) -> list[dict]:
        return self._sections

    def symbols(self) -> list[dict]:
        return self._symbols

    def relocations(self, section: dict) -> list[dict]:
        index = self._relocation_section_index(section)
        if index not in self._relocations:
            self._relocations[index] = _raw_relocations(self.native.sections[index])
        return self._relocations[index]

    def relocation_infos(self, section: dict) -> list[int]:
        """The packed r_info word of each ``relocations`` row (MachOObject protocol)."""
        out = []
        for row in self.relocations(section):
            out.append(
                row["r_symbolnum"]
                | (row["r_pcrel"] << spec.RELOC_PCREL_SHIFT)
                | (row["r_length"] << spec.RELOC_LENGTH_SHIFT)
                | (row["r_extern"] << spec.RELOC_EXTERN_SHIFT)
                | (row["r_type"] << spec.RELOC_TYPE_SHIFT)
            )
        return out

    def iter_relocations(self, section: dict, *, ordered: bool = True):
        index = self._relocation_section_index(section)
        if index in self._relocations:
            return iter(self._relocations[index])
        return _iter_raw_relocations(self.native.sections[index], ordered=ordered)

    def _relocation_section_index(self, section: dict) -> int:
        index = section.get("_pcc_native_index")
        if not isinstance(index, int) or not 0 <= index < len(self.native.sections):
            raise NativeObjectError("section does not belong to this native object")
        return index

    def data_in_code(self) -> list[dict]:
        return self._data_in_code


def _raw_relocation_count(section: NativeSection) -> int:
    return len(section.relocations) + sum(
        1 for relocation in section.relocations if relocation.addend
    ) + sum(
        1 for relocation in section.relocations
        if relocation.type == spec.ARM64_RELOC_SUBTRACTOR
    )


def _raw_relocations(section: NativeSection) -> list[dict]:
    return list(_iter_raw_relocations(section))


def _iter_raw_relocations(section: NativeSection, *, ordered: bool = True):
    count: int = len(section.relocations)
    _validate_count(count, "relocation", allow_zero=True)
    if count > 8388608:
        raise NativeObjectError("relocation ordering index exceeds 23 bits")
    # Signed Mach-O addresses occupy 31 bits and the object count is bounded
    # below 2**23. Pack descending address + original index into 54 bits:
    # fixed-width storage, stable ties, no per-record sort-key tuples.
    capacity: int = 0
    if ordered:
        capacity = count
    order = CompilerIntArena(capacity)
    try:
        if ordered:
            index: int = 0
            while index < count:
                offset: int = section.relocations[index].offset
                if offset < 0 or offset > 0x7FFFFFFF:
                    raise NativeObjectError("relocation offset exceeds signed r_address range")
                order.append((0x7FFFFFFF - offset) * 8388608 + index)
                index += 1
            order.sort()
        index: int = 0
        while index < count:
            source_index: int = index
            if ordered:
                source_index = order.get_unchecked(index) & 0x7FFFFF
            relocation = section.relocations[source_index]
            index += 1
            if relocation.addend:
                yield {
                    "r_address": relocation.offset,
                    "r_symbolnum": relocation.addend,
                    "r_pcrel": 0,
                    "r_length": relocation.length,
                    "r_extern": 0,
                    "r_type": spec.ARM64_RELOC_ADDEND,
                }
            if relocation.type == spec.ARM64_RELOC_SUBTRACTOR:
                assert relocation.symbol_index is not None
                assert relocation.minuend_index is not None
                yield {
                    "r_address": relocation.offset,
                    "r_symbolnum": relocation.symbol_index,
                    "r_pcrel": 0,
                    "r_length": relocation.length,
                    "r_extern": 1,
                    "r_type": spec.ARM64_RELOC_SUBTRACTOR,
                }
                yield {
                    "r_address": relocation.offset,
                    "r_symbolnum": relocation.minuend_index,
                    "r_pcrel": 0,
                    "r_length": relocation.length,
                    "r_extern": 1,
                    "r_type": spec.ARM64_RELOC_UNSIGNED,
                }
                continue
            if relocation.target_section_index is not None:
                yield {
                    "r_address": relocation.offset,
                    "r_symbolnum": relocation.target_section_index,
                    "r_pcrel": 1 if relocation.pcrel else 0,
                    "r_length": relocation.length,
                    "r_extern": 0,
                    "r_type": relocation.type,
                }
                continue
            assert relocation.symbol_index is not None
            yield {
                "r_address": relocation.offset,
                "r_symbolnum": relocation.symbol_index,
                "r_pcrel": 1 if relocation.pcrel else 0,
                "r_length": relocation.length,
                "r_extern": 1,
                "r_type": relocation.type,
            }

    finally:
        order.close()


def _pack_native_relocation_records(records: CompilerIntArena) -> bytes:
    """Pack one scalar relocation arena without per-record bytes objects.

    The pcc-compiled path owns native arena storage and writes the exact
    ``_RELOCATION`` layout into one raw allocation.  CPython remains the
    semantic/format oracle and uses ``struct.Struct.pack`` because its arena
    deliberately has no raw storage.
    """

    if len(records) % _RELOCATION_SCALAR_COUNT:
        raise NativeObjectError("packed relocation scalar count is malformed")
    record_count = len(records) // _RELOCATION_SCALAR_COUNT
    if not records.uses_native_storage:
        chunks: list[bytes] = []
        record_index = 0
        while record_index < record_count:
            offset = record_index * _RELOCATION_SCALAR_COUNT
            chunks.append(_RELOCATION.pack(
                records.get_unchecked(offset),
                records.get_unchecked(offset + 1),
                records.get_unchecked(offset + 2),
                records.get_unchecked(offset + 3),
                records.get_unchecked(offset + 4),
                records.get_unchecked(offset + 5),
                records.get_unchecked(offset + 6),
                records.get_unchecked(offset + 7),
                records.get_unchecked(offset + 8),
            ))
            record_index += 1
        return b"".join(chunks)

    total = record_count * _RELOCATION.size
    if total == 0:
        return b""
    allocation = malloc(total)
    if ptr_is_null(allocation):
        raise MemoryError("packed relocation allocation failed")
    # The codec has two explicit pad bytes after its byte-width fields.
    memset(allocation, 0, total)
    # Nothing in this loop appends, closes or allocates, so one borrowed
    # address covers it. A method call on an annotated parameter would look
    # the accessor up by name for each of the nine scalars. Machine-integer
    # counters keep the loop free of runtime integer calls.
    scalars = int_to_ptr(records._address)
    source_stride: i64 = i64(_RELOCATION_SCALAR_COUNT * 8)
    destination_stride: i64 = i64(_RELOCATION.size)
    remaining: i64 = i64(record_count)
    source: i64 = 0
    destination: i64 = 0
    while remaining > 0:
        store_i64(allocation, destination, load_i64(scalars, source))
        store_i32(allocation, destination + 8, load_i64(scalars, source + 8))
        store_i32(allocation, destination + 12, load_i64(scalars, source + 16))
        store_i8(allocation, destination + 16, load_i64(scalars, source + 24))
        store_i8(allocation, destination + 17, load_i64(scalars, source + 32))
        store_i64(allocation, destination + 20, load_i64(scalars, source + 40))
        store_i32(allocation, destination + 28, load_i64(scalars, source + 48))
        store_i32(allocation, destination + 32, load_i64(scalars, source + 56))
        store_i64(allocation, destination + 36, load_i64(scalars, source + 64))
        source += source_stride
        destination += destination_stride
        remaining -= 1
    result = _py_bytes_new(allocation, total)
    free(allocation)
    if ptr_is_null(result):
        raise MemoryError("packed relocation bytes allocation failed")
    return result


def _pack_final_link_relocation_rows(records: CompilerIntArena) -> bytes:
    """Freeze validated final-link rows as 12-byte numeric records."""
    if len(records) % _FINAL_LINK_RELOCATION_SCALAR_COUNT:
        raise NativeObjectError("final-link relocation scalar count is malformed")
    count = len(records) // _FINAL_LINK_RELOCATION_SCALAR_COUNT
    total = count * _FINAL_LINK_RELOCATION.size
    if not total:
        return b""
    if not records.uses_native_storage:
        buffer = bytearray(total)
        for index in range(count):
            source = index * _FINAL_LINK_RELOCATION_SCALAR_COUNT
            _FINAL_LINK_RELOCATION.pack_into(
                buffer, index * _FINAL_LINK_RELOCATION.size,
                records.get_unchecked(source),
                records.get_unchecked(source + 1),
                records.get_unchecked(source + 2),
                records.get_unchecked(source + 3),
                records.get_unchecked(source + 4),
                records.get_unchecked(source + 5),
            )
        return bytes(buffer)

    return _pack_final_link_relocation_rows_native(records.native_address(), int(count))


def _pack_final_link_relocation_rows_native(address: int, count: int) -> bytes:
    """Copy ``count`` six-scalar arena rows at raw ``address`` into 12-byte rows.

    ``address`` is a native ``CompilerIntArena`` storage address, which the
    caller keeps open and unchanged.  Reading its words directly replaces one
    out-of-line ``get_unchecked`` method call per scalar, which was most of a
    pcc-compiled final link's row packing.  Widths are literals (the
    ``_FINAL_LINK_RELOCATION`` row and eight-byte arena words) so every cursor
    stays an integer.  Both addresses stay integers and are converted inside
    each intrinsic argument, as in the stack-map record kernels: a raw pointer
    held in a local is not passed to ``py_bytes_new`` correctly in every
    compilation context.
    """
    total = count * 12
    output = ptr_to_int(malloc(total))
    if output == 0:
        raise MemoryError("final-link relocation allocation failed")
    try:
        index = 0
        while index < count:
            source = index * 48
            target = index * 12
            address_word = load_i64(int_to_ptr(address), source)
            symbol_word = load_i64(int_to_ptr(address), source + 8)
            pcrel_word = load_i64(int_to_ptr(address), source + 16)
            length_word = load_i64(int_to_ptr(address), source + 24)
            extern_word = load_i64(int_to_ptr(address), source + 32)
            type_word = load_i64(int_to_ptr(address), source + 40)
            store_i32(int_to_ptr(output), target, address_word)
            store_i32(int_to_ptr(output), target + 4, symbol_word)
            store_i8(int_to_ptr(output), target + 8, pcrel_word)
            store_i8(int_to_ptr(output), target + 9, length_word)
            store_i8(int_to_ptr(output), target + 10, extern_word)
            store_i8(int_to_ptr(output), target + 11, type_word)
            index += 1
        result = _py_bytes_new(int_to_ptr(output), total)
        if ptr_is_null(result):
            raise MemoryError("final-link relocation bytes allocation failed")
        return result
    finally:
        free(int_to_ptr(output))


def _final_link_order_keys_native(rows: bytes, count: int, index_base: int, address: int) -> None:
    """Write each 12-byte row's radix key (descending address, then row index).

    ``rows`` is a bytes object read through its native payload; ``address`` is
    native arena storage for ``count`` zeroed words.
    """
    data_offset = abi_constant("object.bytes.data_offset")
    index = 0
    while index < count:
        offset = load_i32(rows, data_offset + index * 12) & 0xFFFFFFFF
        if offset > 0x7FFFFFFF:
            raise NativeObjectError(
                "relocation offset exceeds signed r_address range"
            )
        key = (0x7FFFFFFF - offset) * index_base + index
        store_i64(int_to_ptr(address), index * 8, key)
        index += 1


def _final_link_order_indices_native(address: int, count: int, index_mask: int, indices: list[int]) -> None:
    """Append the row index of each sorted radix key at raw ``address``."""
    index = 0
    while index < count:
        key = load_i64(int_to_ptr(address), index * 8)
        indices.append(key & index_mask)
        index += 1


def encode_native_object(obj: NativeObject) -> bytes:
    """Encode a validated object for cache/subprocess transport."""
    _validate_native_object(obj)
    # Chunks plus one join: pcc's bytearray extend allocates a replacement
    # buffer (PY-P0-BYTEARRAY-INPLACE-IDENTITY-MUTATION), so a per-relocation
    # extend was O(n^2) in a pcc1 worker (24k relocations, multi-GiB churn).
    out: list[bytes] = [_HEADER.pack(MAGIC, len(obj.sections), len(obj.symbols))]
    for symbol in obj.symbols:
        _append_name(out, symbol.name)
        flags = (
            (_SYMBOL_EXTERNAL if symbol.external else 0)
            | (
                _SYMBOL_PRIVATE_EXTERNAL
                if symbol.private_external else 0
            )
            | (_SYMBOL_WEAK_REFERENCE if symbol.weak_reference else 0)
            | (_SYMBOL_WEAK_DEFINITION if symbol.weak_definition else 0)
        )
        out.append(_SYMBOL.pack(symbol.section_index, symbol.offset, flags))
    for section in obj.sections:
        _append_name(out, section.segname)
        _append_name(out, section.sectname)
        out.append(_SECTION.pack(
            section.flags,
            section.align_log2,
            section.zerofill_size,
            len(section.data),
            len(section.relocations),
            len(section.data_in_code),
        ))
        out.append(section.data)
        for relocation in section.relocations:
            out.append(_RELOCATION.pack(
                relocation.offset,
                _encode_index(relocation.symbol_index),
                relocation.type,
                1 if relocation.pcrel else 0,
                relocation.length,
                relocation.addend,
                _encode_index(relocation.target_section_index),
                _encode_index(relocation.minuend_index),
                (
                    -1 if relocation.target_offset is None
                    else relocation.target_offset
                ),
            ))
        for region in section.data_in_code:
            out.append(_DATA_IN_CODE.pack(
                region.offset, region.length, region.kind,
            ))
    return b"".join(out)


def _source_symbols_in_offset_order(section: Section):
    """Reuse canonical authoring order; sort only an uncommon cold input."""

    previous_offset = -1
    for symbol in section.symbols:
        if symbol.offset < previous_offset:
            return sorted(section.symbols, key=lambda item: item.offset)
        previous_offset = symbol.offset
    return section.symbols


def _final_section_rows(
    source_sections, payloads, addrs, relocation_counts=None, *, payload_sizes=None,
) -> list[dict]:
    """The common final section numbering/file layout for owned views."""
    result = []
    file_size = 0
    for index, section in enumerate(source_sections):
        if section.vm_size == section.zerofill_size and section.zerofill_size:
            file_offset = 0
        else:
            file_offset = _align_up(file_size, section.align_log2)
            payload_size = (
                len(payloads[index]) if payload_sizes is None
                else payload_sizes[index]
            )
            file_size = file_offset + payload_size
        if relocation_counts is None:
            count = len(section.relocations)
            for relocation in section.relocations:
                if relocation.addend:
                    count += 1
                if relocation.type == spec.ARM64_RELOC_SUBTRACTOR:
                    count += 1
        else:
            count = relocation_counts[index]
        result.append({
            "segname_str": section.segname,
            "sectname_str": section.sectname,
            "flags": section.flags,
            "align": section.align_log2,
            "addr": addrs[index],
            "offset": file_offset,
            "size": section.vm_size,
            "nreloc": count,
            "_pcc_source_index": index,
        })

    return result


def _final_symbol_rows(source_sections, undefined_names, weak_names, addrs, *, positional=False) -> list:
    """Canonical locals/externals/undefined numbering shared by preparation.

    A private final link can index the five fields by position. The public
    view and the budgeted host linker keep their named Mach-O rows.
    """
    result = []
    externals = []
    # Module constants cost an attribute lookup each; read them once.
    n_sect = spec.N_SECT
    n_ext = spec.N_EXT
    n_pext = spec.N_PEXT
    n_weak_def = spec.N_WEAK_DEF
    for index, section in enumerate(source_sections, start=1):
        address = addrs[index - 1]
        for symbol in _source_symbols_in_offset_order(section):
            n_type = n_sect
            target = result
            if symbol.external:
                n_type |= n_ext
                target = externals
            if symbol.private_external:
                n_type |= n_pext
            desc = n_weak_def if symbol.weak_definition else 0
            value = address + symbol.offset
            if positional:
                target.append((symbol.name, n_type, index, desc, value))
            else:
                target.append({
                    "name": symbol.name, "n_type": n_type, "n_sect": index,
                    "n_desc": desc, "n_value": value,
                })
    result.extend(externals)
    externals.clear()
    for name in sorted(undefined_names):
        kind = spec.N_UNDF | n_ext
        desc = spec.N_WEAK_REF if name in weak_names else 0
        if positional:
            result.append((name, kind, 0, desc, 0))
        else:
            result.append({
                "name": name, "n_type": kind, "n_sect": 0, "n_desc": desc, "n_value": 0,
            })
    return result


def _normalized_section_target_payload(item):
    """One merged section's payload with its section-target fields resolved.

    Only this section's payload is read or written; the layout tables are
    shared and read-only.  The payload becomes a bytearray on its first write.
    """
    payload, relocations, addrs, section_index, source_sections = item
    for relocation in relocations:
        if relocation.section is None:
            continue
        target_index = section_index[relocation.section] - 1
        width = 1 << relocation.length
        start = relocation.offset
        stored = int.from_bytes(payload[start:start + width], "little")
        target_addr = addrs[target_index]
        target_size = source_sections[target_index].vm_size
        if relocation.target_offset is not None:
            if stored:
                raise NativeObjectError(
                    "section-target relocation with target_offset "
                    "must have a zero-filled field"
                )
            target_value = target_addr + relocation.target_offset
        elif target_addr <= stored < target_addr + target_size:
            target_value = stored
        elif 0 <= stored < target_size:
            target_value = target_addr + stored
        else:
            raise NativeObjectError(
                f"section-target value {stored} is outside section "
                f"{target_index + 1}"
            )
        if target_value >= 1 << (width * 8):
            raise NativeObjectError(
                "section-target value does not fit relocation width"
            )
        if not isinstance(payload, bytearray):
            payload = bytearray(payload)
        payload[start:start + width] = target_value.to_bytes(width, "little")
    return payload


def _packed_final_link_section_rows(item) -> bytes:
    """One merged section's validated records as final-link 12-byte rows."""
    relocations, nreloc, symbol_index, section_index = item
    records = CompilerIntArena(nreloc * _FINAL_LINK_RELOCATION_SCALAR_COUNT)
    try:
        _append_final_link_relocation_fields(
            records, relocations, symbol_index, section_index,
        )
        if len(records) // _FINAL_LINK_RELOCATION_SCALAR_COUNT != nreloc:
            raise NativeObjectError("merged relocation count changed")
        return _pack_final_link_relocation_rows(records)
    finally:
        records.close()


def _project_ordered_text_rows(data: bytes, start: int, count: int,
                               bias: int, names: list[str], symbols: dict[str, int]) -> bytes:
    """Project an already validated contiguous input in descending offset order.

    Only the owned final merge calls this kernel. The original immutable
    bytes stay rooted across symbol lookups. Never retain an interior pointer
    into a managed buffer. The output allocation is private until copied.
    """
    if start < 0 or count <= 0 or count > (len(data) - start) // 44:
        raise NativeObjectError("invalid ordered text relocation span")
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        from .native_object_host_rows import project_ordered_text_rows
        rows = project_ordered_text_rows(data, start, count, bias, names, symbols)
        if rows is not None:
            return rows
    total: int = count * 12
    native = _NATIVE_PAYLOAD_READS
    output: int = 0
    cursor: int = start + (count - 1) * 44
    if native:
        cursor += abi_constant("object.bytes.data_offset")
        output = ptr_to_int(malloc(total))
        if output == 0:
            raise MemoryError("ordered text relocation allocation failed")
    else:
        buffer = bytearray(total)
    try:
        target: int = 0
        while target < total:
            if native:
                offset: int = load_i64(data, cursor) + bias
                source: int = load_i32(data, cursor + 8) & 0xFFFFFFFF
                kind: int = load_i32(data, cursor + 12)
                shape: int = load_i32(data, cursor + 16) & 0xFFFF
            else:
                fields = _RELOCATION.unpack_from(data, cursor)
                offset = int(fields[0]) + bias
                source = int(fields[1])
                kind = int(fields[2])
            symbol: int = symbols[names[source]]
            if native:
                store_i32(int_to_ptr(output), target, offset)
                store_i32(int_to_ptr(output), target + 4, symbol)
                store_i32(int_to_ptr(output), target + 8, shape | 0x10000 | (kind << 24))
            else:
                _FINAL_LINK_RELOCATION.pack_into(
                    buffer, target, offset, symbol, fields[3], fields[4], 1, kind,
                )
            cursor -= 44
            target += 12
        if not native:
            return bytes(buffer)
        result = _py_bytes_new(int_to_ptr(output), total)
        if ptr_is_null(result):
            raise MemoryError("ordered text relocation bytes allocation failed")
        return result
    finally:
        if native:
            free(int_to_ptr(output))


# The high byte of a Mach-O ``r_info`` holds pcrel, length, extern and type.
# These are the extern, four-byte instruction forms ``_validate_relocation``
# accepts without a companion row.
_ORDERED_MACHO_TEXT_SHAPES = frozenset((
    0x2D,  # BRANCH26, pcrel
    0x3D,  # PAGE21, pcrel
    0x4C,  # PAGEOFF12
    0x5D,  # GOT_LOAD_PAGE21, pcrel
    0x6C,  # GOT_LOAD_PAGEOFF12
))


def _mark_ordered_macho_rows(
    data: bytes, cursor: i64, end: i64, limit: i64, symbol_count: i64, seen: i64,
) -> i64:
    """Set the ``seen`` byte of every row's symbol; 0 at the first unproven row."""
    while cursor < end:
        offset: i64 = cast(i64, load_i32(data, cursor)) & 0xFFFFFFFF
        info: i64 = cast(i64, load_i32(data, cursor + 4)) & 0xFFFFFFFF
        shape: i64 = info >> 24
        symbol: i64 = info & 0xFFFFFF
        if offset > limit or (offset & 3) != 0 or symbol >= symbol_count:
            return 0
        if (shape != 0x2D and shape != 0x3D and shape != 0x4C
                and shape != 0x5D and shape != 0x6C):
            return 0
        store_i8(int_to_ptr(seen), symbol, 1)
        limit = offset - 4
        cursor = cursor + 8
    return 1


def ordered_macho_text_targets(data: bytes, start: int, count: int, size: int, symbol_count: int,
                               wanted=None):
    """Prove one Mach-O code section's rows and return the symbols they name.

    ``wanted`` limits the result to those symbol indices; the proof itself
    still covers every row.

    The proof is the one packed decode gives a text section: every row is an
    extern four-byte instruction fixup with no companion, on the instruction
    grid, inside the payload, and strictly descending, so no offset repeats.
    None means unproven, not malformed: the caller must read the rows through
    the ordinary path, which reports any error.
    """
    if (type(data) is not bytes or start < 0 or count <= 0 or size < 4
            or count > (len(data) - start) // 8):
        return None
    targets: set[int] = set()
    if _NATIVE_PAYLOAD_READS:
        cursor = abi_constant("object.bytes.data_offset") + start
        seen = calloc(symbol_count + 1, 1)
        if ptr_is_null(seen):
            raise MemoryError("ordered text symbol flags allocation failed")
        try:
            if _mark_ordered_macho_rows(
                    data, i64(cursor), i64(cursor + count * 8), i64(size - 4),
                    i64(symbol_count), i64(ptr_to_int(seen))) == 0:
                return None
            for symbol in range(symbol_count) if wanted is None else wanted:
                if load_i8(seen, symbol):
                    targets.add(symbol)
        finally:
            free(seen)
        return targets
    words = struct.unpack_from("<" + str(count * 2) + "I", data, start)
    offsets = words[0::2]
    infos = set(words[1::2])
    if offsets[0] > size - 4:
        return None
    previous = offsets[0] + 4
    for offset in offsets:
        if offset >= previous or offset & 3:
            return None
        previous = offset
    for info in infos:
        symbol = info & 0xFFFFFF
        if symbol >= symbol_count or info >> 24 not in _ORDERED_MACHO_TEXT_SHAPES:
            return None
        targets.add(symbol)
    return targets


def _clear_words(target: i64, count: i64) -> None:
    at: i64 = 0
    while at < count:
        store_i32(int_to_ptr(target), at * 4, 0)
        at += 1


def _project_resolved_macho_rows(
    data: bytes, cursor: i64, output: i64, target: i64, total: i64, bias: i64,
    resolved: i64, name_count: i64,
) -> i64:
    """Project rows until one names an unresolved symbol; return its position.

    ``i64`` words wrap instead of promoting; the caller bounded every offset.
    It resolves the named symbol and resumes. ``resolved`` holds the final
    index + 1 of each input symbol, or 0.
    """
    while target < total:
        info: i64 = cast(i64, load_i32(data, cursor + 4)) & 0xFFFFFFFF
        slot: i64 = info & 0xFFFFFF
        if slot >= name_count:
            return target
        symbol: i64 = cast(i64, load_i32(int_to_ptr(resolved), slot * 4))
        if symbol == 0:
            return target
        shape: i64 = info >> 24
        offset: i64 = cast(i64, load_i32(data, cursor))
        store_i32(int_to_ptr(output), target, offset + bias)
        store_i32(int_to_ptr(output), target + 4, symbol - 1)
        store_i32(int_to_ptr(output), target + 8,
                  (shape & 1) | (((shape >> 1) & 3) << 8) | 0x10000 | ((shape >> 4) << 24))
        cursor += 8
        target += 12
    return total


def _project_ordered_macho_rows(data: bytes, start: int, count: int,
                                bias: int, names: list[str], symbols: dict[str, int]) -> bytes:
    """Project proven Mach-O rows, already descending, to final-link rows."""
    if start < 0 or count <= 0 or count > (len(data) - start) // 8:
        raise NativeObjectError("invalid ordered text relocation span")
    if not _NATIVE_PAYLOAD_READS:
        words = struct.unpack_from("<" + str(count * 2) + "I", data, start)
        projected = {}
        for info in set(words[1::2]):
            shape = info >> 24
            projected[info] = (
                symbols[names[info & 0xFFFFFF]],
                (shape & 1) | (((shape >> 1) & 3) << 8) | 0x10000 | ((shape >> 4) << 24),
            )
        fields = [0] * (count * 3)
        fields[0::3] = [offset + bias for offset in words[0::2]]
        targets = [projected[info] for info in words[1::2]]
        fields[1::3] = [target[0] for target in targets]
        fields[2::3] = [target[1] for target in targets]
        return struct.pack("<" + str(count * 3) + "I", *fields)
    total = count * 12
    rows: i64 = i64(abi_constant("object.bytes.data_offset") + start)
    end: i64 = i64(total)
    shift: i64 = i64(bias)
    name_count: i64 = i64(len(names))
    # One allocation: the output rows, then one word per input symbol. Many
    # rows name one symbol, so each is looked up at its first row only.
    allocation = malloc(total + len(names) * 4)
    if ptr_is_null(allocation):
        raise MemoryError("ordered text relocation allocation failed")
    try:
        output: i64 = i64(ptr_to_int(allocation))
        resolved: i64 = output + end
        _clear_words(resolved, name_count)
        target: i64 = 0
        while True:
            target = _project_resolved_macho_rows(
                data, rows + target // 12 * 8, output, target, end, shift,
                resolved, name_count,
            )
            if target >= end:
                break
            slot: i64 = cast(i64, load_i32(data, rows + target // 12 * 8 + 4)) & 0xFFFFFF
            if slot >= name_count:
                raise NativeObjectError("ordered text relocation names no symbol")
            store_i32(allocation, end + slot * 4, symbols[names[slot]] + 1)
        result = _py_bytes_new(allocation, total)
        if ptr_is_null(result):
            raise MemoryError("ordered text relocation bytes allocation failed")
        return result
    finally:
        free(allocation)


class OwnedMergedSourceView:
    """Final-link view over one validated, privately owned section merge.

    The ordinary public ``NativeObject`` constructor still materializes and
    validates indexed relocation records. The owned final link already has
    validated authoring sections and never publishes a relocatable object, so
    it can consume those sections directly instead of building a second
    seven-million-record relocation graph before executable layout.
    """

    def __init__(
        self, sections, *, undefined=(), weak_undefined=(),
        proven_relocations=None, compact_budget=None, _compact_rows=None, _row_storage=None,
        _payload_storage=None,
    ) -> None:
        self._text_runs = {}
        self._positional_symbols = False
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if _compact_rows is not None or _row_storage is not None or _payload_storage is not None:
                from .macho_host_prepare import _initialize_checked_compact_view
                try:
                    _initialize_checked_compact_view(
                        self, sections, undefined, weak_undefined, _compact_rows,
                        compact_budget, _row_storage=_row_storage, _payload_storage=_payload_storage,
                    )
                finally:
                    sections = undefined = weak_undefined = _compact_rows = _row_storage = _payload_storage = None
                return
        if _compact_rows is not None or _row_storage is not None or _payload_storage is not None:
            raise NativeObjectError("compact source rows require the explicit host budget")
        source_sections = tuple(sections)
        undefined_names = tuple(undefined)
        weak_names = set(weak_undefined)
        if not weak_names.issubset(undefined_names):
            raise NativeObjectError("weak references must name undefined symbols")
        if compact_budget is None:
            _validate_source_sections(
                source_sections, undefined_names,
                proven_relocations=proven_relocations,
            )
        else:
            _validate_source_sections(
                source_sections, undefined_names,
                proven_relocations=proven_relocations,
                compact_budget=compact_budget,
            )
        self._source_sections = source_sections
        self._payloads = [section.data for section in source_sections]

        addrs = []
        vm_cursor = 0
        section_index = {}
        for index, section in enumerate(source_sections, start=1):
            vm_cursor = _align_up(vm_cursor, section.align_log2)
            addrs.append(vm_cursor)
            vm_cursor += section.vm_size
            section_index[(section.segname, section.sectname)] = index
        self._section_index = section_index

        # Match NativeObjectView's normalization of section-target payloads.
        # A section rewrites only its own payload from the shared layout.
        section_bytes = _section_bytes(source_sections)
        normalize_items = []
        for source_index, section in enumerate(source_sections):
            normalize_items.append((
                self._payloads[source_index], section.relocations, addrs,
                section_index, source_sections,
            ))
        self._payloads = _ordered_section_map(
            normalize_items, _normalized_section_target_payload, section_bytes,
        )
        normalize_items = None

        self._sections = _final_section_rows(source_sections, self._payloads, addrs)
        self._positional_symbols = compact_budget is None
        self._symbols = _final_symbol_rows(
            source_sections, undefined_names, weak_names, addrs,
            positional=self._positional_symbols,
        )
        name_field = 0 if self._positional_symbols else "name"
        symbol_index = {}
        index = 0
        for symbol in self._symbols:
            symbol_index[symbol[name_field]] = index
            index += 1
        self._symbol_index = symbol_index
        if len(self._symbol_index) != len(self._symbols):
            raise NativeObjectError("merged object has duplicate symbol names")

        # Final executable linking consumes Mach-O relocation fields twice:
        # once to classify imports/branches and once to apply them. Materialize
        # those six scalar fields while the already-validated source records
        # are still here, then retire their managed-object graph. The public
        # NativeObject and relocatable-link representations are unchanged.
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if compact_budget is not None:
                from .macho_host_relocations import pack_owned_final_link_rows
                self._raw_relocations = pack_owned_final_link_rows(
                    source_sections, self._payloads, self._sections,
                    self._symbols, self._symbol_index, self._section_index,
                    addrs, undefined_names, weak_names,
                    source_container=sections,
                    compact_budget=compact_budget,
                )
                self._source_sections = ()
                return
        pack_items = []
        for section_index, section in enumerate(source_sections):
            pack_items.append((
                section.relocations, self._sections[section_index]["nreloc"],
                self._symbol_index, self._section_index,
            ))
        self._raw_relocations = _ordered_section_map(
            pack_items, _packed_final_link_section_rows, section_bytes,
        )
        pack_items = None
        self._source_sections = ()

    def _install_ordered_text_rows(self, spans) -> None:
        """Finish exclusively packed text chunks after final symbol numbering."""
        for key, inputs in spans.items():
            index = self._section_index[key] - 1
            section = self._sections[index]
            if section["nreloc"] or self._raw_relocations[index]:
                raise NativeObjectError("mixed ordered and ordinary text relocations")
            end = 0
            count = 0
            chunks = []
            runs = []
            for position in range(len(inputs)):
                data, size, start, row_count, macho_rows, bias, names = inputs[position]
                if (bias < end or bias % 4 or bias + size > section["size"]
                        or bias + size > 0x80000000):
                    raise NativeObjectError("invalid ordered text relocation placement")
                end = bias + size
                runs.append((count, row_count))
                count += row_count
                _validate_final_link_relocation_count(count)
                if macho_rows:
                    chunks.append(_project_ordered_macho_rows(
                        data, start, row_count, bias, names, self._symbol_index,
                    ))
                else:
                    chunks.append(_project_ordered_text_rows(
                        data, start, row_count, bias, names, self._symbol_index,
                    ))
                inputs[position] = None
            self._raw_relocations[index] = b"".join(chunks)
            section["nreloc"] = count
            # Each chunk is descending. The intervals checked above are
            # disjoint and increasing, so reverse only the chunk order.
            self._text_runs[index] = (self._raw_relocations[index], tuple(runs))

    def _ordered_text_runs(self, section, rows):
        proof = self._text_runs.get(section["_pcc_source_index"])
        if proof is not None and proof[0] is rows:
            return proof[1]
        return None

    def _text_run_indices(self, runs) -> list[int]:
        # Keep the inner traversal on integer lanes. Escaping a range into
        # the generic iterator protocol boxes every index under pcc1.
        indices = []
        position: int = len(runs)
        while position > 0:
            position -= 1
            run = runs[position]
            index: int = int(run[0])
            stop: int = index + int(run[1])
            while index < stop:
                indices.append(index)
                index += 1
        return indices

    def link_view(self):
        return self

    def sections(self):
        return self._sections

    def symbols(self):
        # Once a caller requests named rows, keep the actual list and its
        # dictionaries. A later link must observe any edits through them.
        if self._positional_symbols:
            self._symbols = [
                {"name": row[0], "n_type": row[1], "n_sect": row[2],
                 "n_desc": row[3], "n_value": row[4]}
                for row in self._symbols
            ]
            self._positional_symbols = False
        return self._symbols

    def section_data(self, section):
        index = section.get("_pcc_source_index")
        if not isinstance(index, int) or not 0 <= index < len(self._payloads):
            raise NativeObjectError("section does not belong to this source view")
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if getattr(self, "_host_payload_store", None) is not None:
                from .macho_host_prepare import copy_staged_section_data
                return copy_staged_section_data(self, index)
        return self._payloads[index]

    def take_section_data(self, section):
        """Return a section's payload and retire it from this view.

        The owned final link copies each payload into its mutable output once
        and never reads the source again; retiring it there keeps one copy of
        the image resident instead of two. A view is single-use afterwards.
        """
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if getattr(self, "_host_payload_store", None) is not None:
                # Only the private output owner can admit its growing aggregate
                # mutable graph before consuming a file-owned backing.
                raise NativeObjectError("staged payload transfer requires owned output")
        payload = self.section_data(section)
        self._payloads[section["_pcc_source_index"]] = b""
        return payload

    def iter_relocations(self, section, *, ordered=True):
        index = section.get("_pcc_source_index")
        if not isinstance(index, int) or not 0 <= index < len(self._raw_relocations):
            raise NativeObjectError("section does not belong to this source view")
        return self._iter_section_relocations(
            self.compact_relocation_rows(section), ordered, False,
        )

    def compact_relocation_rows(self, section) -> bytes:
        """Validated private 12-byte rows for the final executable consumer."""
        index = section.get("_pcc_source_index")
        if not isinstance(index, int) or not 0 <= index < len(self._raw_relocations):
            raise NativeObjectError("section does not belong to this source view")
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if getattr(self, "_host_row_store", None) is not None:
                from .macho_host_prepare import copy_staged_relocation_rows
                return copy_staged_relocation_rows(self, index)
        rows = self._raw_relocations[index]
        if len(rows) % _FINAL_LINK_RELOCATION.size:
            raise NativeObjectError("final-link relocation rows are truncated")
        return rows

    def iter_compact_relocation_indices(self, section, *, ordered=True):
        """Final-link storage indices; the consumer reads fields in place."""
        return self._iter_section_relocation_indices(
            self.compact_relocation_rows(section), ordered,
        )

    def compact_relocation_index_list(self, section, *, ordered=True) -> list[int]:
        """``iter_compact_relocation_indices`` as one list, for hot linker loops."""
        return self._section_relocation_index_list(
            self.compact_relocation_rows(section), ordered,
        )

    def _iter_section_relocation_indices(self, rows: bytes, ordered: bool):
        for index in self._section_relocation_index_list(rows, ordered):
            yield index

    def _section_relocation_index_list(self, rows: bytes, ordered: bool) -> list[int]:
        # A list, not a generator: the final link walks every index, and under
        # pcc1 each generator resume went through py_obj_next (a fifth of a
        # prior-gate link).  The row width is the ``_FINAL_LINK_RELOCATION``
        # size as a literal so the row arithmetic stays on integers.
        row_size = 12
        if len(rows) % row_size:
            raise NativeObjectError("final-link relocation rows are truncated")
        count = len(rows) // row_size
        _validate_final_link_relocation_count(count)
        indices: list[int] = []
        if not ordered:
            for index in range(count):
                indices.append(index)
            return indices
        index_base = int(_final_link_order_index_base(count))
        index_mask = index_base - 1
        order = CompilerIntArena(count)
        try:
            if _NATIVE_PAYLOAD_READS and type(rows) is bytes and order.uses_native_storage:
                # Keys and indices move through raw arena words, not one
                # arena method call per row.
                order.append_zeros(count)
                _final_link_order_keys_native(rows, count, index_base, order.native_address())
                order.sort_nonnegative_radix()
                _final_link_order_indices_native(order.native_address(), count, index_mask, indices)
                return indices
            for index in range(count):
                start = index * row_size
                offset = int(_U32.unpack_from(rows, start)[0])
                if offset < 0 or offset > 0x7FFFFFFF:
                    raise NativeObjectError(
                        "relocation offset exceeds signed r_address range"
                    )
                # The range checks above prove a nonnegative signed-i64 key.
                # Compute it before the dynamic arena method takes its operand.
                key: int = (0x7FFFFFFF - offset) * index_base + index
                order.append(key)
            order.sort_nonnegative_radix()
            for index in range(count):
                row_index: int = int(order.get_unchecked(index)) & index_mask
                indices.append(row_index)
        finally:
            order.close()
        return indices

    def _iter_section_relocations(
        self,
        rows: bytes,
        ordered: bool,
        compact: bool,
    ):
        for source_index in self._section_relocation_index_list(rows, ordered):
            start = source_index * _FINAL_LINK_RELOCATION.size
            if _NATIVE_PAYLOAD_READS:
                cursor = abi_constant("object.bytes.data_offset") + start
                address = load_i32(rows, cursor) & 0xFFFFFFFF
                symbolnum = load_i32(rows, cursor + 4) & 0xFFFFFFFF
                pcrel = load_i8(rows, cursor + 8) & 0xFF
                length = load_i8(rows, cursor + 9) & 0xFF
                external = load_i8(rows, cursor + 10) & 0xFF
                relocation_type = load_i8(rows, cursor + 11) & 0xFF
            else:
                (
                    address, symbolnum, pcrel, length,
                    external, relocation_type,
                ) = _FINAL_LINK_RELOCATION.unpack_from(rows, start)
            if compact:
                yield (address, symbolnum, external, relocation_type)
            else:
                yield {
                    "r_address": address,
                    "r_symbolnum": symbolnum,
                    "r_pcrel": pcrel,
                    "r_length": length,
                    "r_extern": external,
                    "r_type": relocation_type,
                }


def encode_native_object_from_sections(
    sections: list[Section] | tuple[Section, ...],
    *,
    undefined: list[str] | tuple[str, ...] = (),
) -> bytes:
    """Validate and encode authoring sections without a native-record graph.

    This is not a trusted-worker validation bypass. The existing source model
    is validated first, then the final immutable codec bytes are independently
    accepted by the complete packed-object validator. What is removed is only
    the intermediate ``NativeSymbol``/``NativeSection``/``NativeRelocation``
    materialization and its two conversions back to the same source model.
    """

    source_sections = tuple(sections)
    undefined_names = tuple(undefined)
    _validate_source_sections(source_sections, undefined_names)
    _validate_count(len(source_sections), "section")
    symbol_count = len(undefined_names)
    for section in source_sections:
        symbol_count += len(section.symbols)
        _validate_count(
            len(section.relocations),
            "relocation",
            allow_zero=True,
        )
        _validate_count(
            len(section.data_in_code),
            "data-in-code",
            allow_zero=True,
        )
    _validate_count(symbol_count, "symbol")

    out: list[bytes] = [
        _HEADER.pack(MAGIC, len(source_sections), symbol_count)
    ]
    symbol_index: dict[str, int] = {}
    next_symbol_index = 0
    external = False
    while True:
        section_index = 1
        for section in source_sections:
            for symbol in _source_symbols_in_offset_order(section):
                if symbol.external != external:
                    continue
                if not isinstance(symbol.external, bool) or not isinstance(
                    symbol.private_external,
                    bool,
                ):
                    raise NativeObjectError(
                        "symbol visibility flags must be boolean"
                    )
                _append_name(out, symbol.name)
                flags = (
                    (_SYMBOL_EXTERNAL if symbol.external else 0)
                    | (
                        _SYMBOL_PRIVATE_EXTERNAL
                        if symbol.private_external else 0
                    )
                    | (_SYMBOL_WEAK_DEFINITION if symbol.weak_definition else 0)
                )
                out.append(_SYMBOL.pack(section_index, symbol.offset, flags))
                symbol_index[symbol.name] = next_symbol_index
                next_symbol_index += 1
            section_index += 1
        if external:
            break
        external = True
    for name in sorted(undefined_names):
        _append_name(out, name)
        out.append(_SYMBOL.pack(0, 0, _SYMBOL_EXTERNAL))
        symbol_index[name] = next_symbol_index
        next_symbol_index += 1
    if next_symbol_index != symbol_count:
        raise NativeObjectError("native symbol count changed during encoding")

    section_index_by_name = {
        (section.segname, section.sectname): index
        for index, section in enumerate(source_sections, start=1)
    }
    for section in source_sections:
        section_data = bytes(section.data)
        _append_name(out, section.segname)
        _append_name(out, section.sectname)
        out.append(_SECTION.pack(
            section.flags,
            section.align_log2,
            section.zerofill_size,
            len(section_data),
            len(section.relocations),
            len(section.data_in_code),
        ))
        out.append(section_data)
        relocation_records = CompilerIntArena(
            len(section.relocations) * _RELOCATION_SCALAR_COUNT
        )
        packed_relocation_path = relocation_records.uses_native_storage
        for relocation in section.relocations:
            is_section_target = relocation.section is not None
            encoded_symbol_index = _encode_index(
                None
                if is_section_target
                else symbol_index[relocation.symbol]
            )
            encoded_target_section_index = _encode_index(
                section_index_by_name[relocation.section]
                if is_section_target else None
            )
            encoded_minuend_index = _encode_index(
                symbol_index[relocation.minuend]
                if relocation.minuend is not None else None
            )
            encoded_target_offset = (
                -1
                if relocation.target_offset is None
                else relocation.target_offset
            )
            if packed_relocation_path:
                relocation_records.append4(
                    relocation.offset,
                    encoded_symbol_index,
                    relocation.type,
                    1 if relocation.pcrel else 0,
                )
                relocation_records.append4(
                    relocation.length,
                    relocation.addend,
                    encoded_target_section_index,
                    encoded_minuend_index,
                )
                relocation_records.append(encoded_target_offset)
            else:
                out.append(_RELOCATION.pack(
                    relocation.offset,
                    encoded_symbol_index,
                    relocation.type,
                    1 if relocation.pcrel else 0,
                    relocation.length,
                    relocation.addend,
                    encoded_target_section_index,
                    encoded_minuend_index,
                    encoded_target_offset,
                ))
        if packed_relocation_path and len(relocation_records):
            out.append(_pack_native_relocation_records(relocation_records))
        relocation_records.close()
        for region in section.data_in_code:
            out.append(_DATA_IN_CODE.pack(
                region.offset,
                region.length,
                region.kind,
            ))
    encoded = b"".join(out)
    # Validate the exact bytes that will cross the cache/process boundary.
    # The packed validator performs the full semantic scan without allocating
    # one NativeRelocation per record.
    decode_packed_native_object(encoded)
    return encoded


def decode_native_object(data: bytes) -> NativeObject:
    """Decode one exact, versioned pcc-native object and reject trailing data."""
    if not isinstance(data, bytes):
        raise NativeObjectError("native object payload must be bytes")
    reader = _Reader(data)
    magic, section_count, symbol_count = reader.unpack(_HEADER)
    if magic != MAGIC:
        raise NativeObjectError("bad pcc-native object magic/version")
    _validate_count(section_count, "section")
    _validate_count(symbol_count, "symbol")

    symbols: list[NativeSymbol] = []
    for _index in range(symbol_count):
        name = reader.name("symbol")
        section_index, offset, flags = reader.unpack(_SYMBOL)
        if flags & ~(_SYMBOL_EXTERNAL | _SYMBOL_PRIVATE_EXTERNAL | _SYMBOL_WEAK_REFERENCE | _SYMBOL_WEAK_DEFINITION):
            raise NativeObjectError("native symbol has unknown flag bits")
        symbols.append(NativeSymbol(
            name=name,
            section_index=section_index,
            offset=offset,
            external=bool(flags & _SYMBOL_EXTERNAL),
            private_external=bool(flags & _SYMBOL_PRIVATE_EXTERNAL),
            weak_reference=bool(flags & _SYMBOL_WEAK_REFERENCE),
            weak_definition=bool(flags & _SYMBOL_WEAK_DEFINITION),
        ))

    sections: list[NativeSection] = []
    for _index in range(section_count):
        segname = reader.name("segment")
        sectname = reader.name("section")
        (
            flags,
            align_log2,
            zerofill_size,
            data_size,
            relocation_count,
            data_in_code_count,
        ) = reader.unpack(_SECTION)
        _validate_count(relocation_count, "relocation", allow_zero=True)
        _validate_count(data_in_code_count, "data-in-code", allow_zero=True)
        section_data = reader.take(data_size)
        relocations: list[NativeRelocation] = []
        for _relocation_index in range(relocation_count):
            (
                offset,
                symbol_index,
                relocation_type,
                pcrel,
                length,
                addend,
                target_section_index,
                minuend_index,
                target_offset,
            ) = reader.unpack(_RELOCATION)
            if pcrel not in (0, 1):
                raise NativeObjectError("relocation pcrel byte is not boolean")
            relocations.append(NativeRelocation(
                offset=offset,
                symbol_index=_decode_index(symbol_index),
                type=relocation_type,
                pcrel=bool(pcrel),
                length=length,
                addend=addend,
                target_section_index=_decode_index(target_section_index),
                minuend_index=_decode_index(minuend_index),
                target_offset=None if target_offset == -1 else target_offset,
            ))
        regions: list[DataInCodeRegion] = []
        for _region_index in range(data_in_code_count):
            offset, length, kind = reader.unpack(_DATA_IN_CODE)
            regions.append(DataInCodeRegion(offset, length, kind))
        sections.append(NativeSection(
            segname=segname,
            sectname=sectname,
            flags=flags,
            align_log2=align_log2,
            data=section_data,
            relocations=tuple(relocations),
            zerofill_size=zerofill_size,
            data_in_code=tuple(regions),
        ))
    if not reader.at_end:
        raise NativeObjectError("trailing bytes after pcc-native object")
    return NativeObject(tuple(sections), tuple(symbols))


def decode_packed_native_object(data: bytes) -> PackedNativeObject:
    """Validate encoded bytes without materialising input relocations."""

    if not isinstance(data, bytes):
        raise NativeObjectError("native object payload must be bytes")
    reader = _SpanReader(data)
    magic, section_count, symbol_count = reader.unpack(_HEADER)
    if magic != MAGIC:
        raise NativeObjectError("bad pcc-native object magic/version")
    _validate_count(section_count, "section")
    _validate_count(symbol_count, "symbol")

    symbols: list[PackedNativeSymbol] = []
    for _index in range(symbol_count):
        name = reader.name("symbol")
        section_index, offset, flags = reader.unpack(_SYMBOL)
        if flags & ~(_SYMBOL_EXTERNAL | _SYMBOL_PRIVATE_EXTERNAL | _SYMBOL_WEAK_REFERENCE | _SYMBOL_WEAK_DEFINITION):
            raise NativeObjectError("native symbol has unknown flag bits")
        symbols.append(PackedNativeSymbol(name, section_index, offset, flags))

    sections: list[PackedNativeSection] = []
    for _index in range(section_count):
        segname = reader.name("segment")
        sectname = reader.name("section")
        (
            flags,
            align_log2,
            zerofill_size,
            data_size,
            relocation_count,
            data_in_code_count,
        ) = reader.unpack(_SECTION)
        _validate_count(relocation_count, "relocation", allow_zero=True)
        _validate_count(data_in_code_count, "data-in-code", allow_zero=True)
        data_offset = reader.skip(data_size)
        relocation_offset = reader.skip(relocation_count * _RELOCATION.size)
        regions: list[tuple[int, int, int]] = []
        for _region_index in range(data_in_code_count):
            regions.append(reader.unpack(_DATA_IN_CODE))
        sections.append(PackedNativeSection(
            segname=segname,
            sectname=sectname,
            flags=flags,
            align_log2=align_log2,
            zerofill_size=zerofill_size,
            data_offset=data_offset,
            data_size=data_size,
            relocation_offset=relocation_offset,
            relocation_count=relocation_count,
            data_in_code=tuple(regions),
            # Provisional until validation of the complete section table.
            relocation_order=1 if relocation_count > 1 else -1,
        ))
    if not reader.at_end:
        raise NativeObjectError("trailing bytes after pcc-native object")
    packed = PackedNativeObject(data, tuple(sections), tuple(symbols))
    packed.relocation_target_indices = _validate_packed_native_object(packed)
    return packed


def _packed_relocation_sort_indices(packed: PackedNativeObject, section: PackedNativeSection):
    """Stable descending order for the uncommon non-monotone wire table."""
    data = packed.encoded
    start = section.relocation_offset
    row_size = _RELOCATION.size
    offsets: list = []
    for index in range(section.relocation_count):
        offsets.append(_relocation_offset_at(data, start + index * row_size))
    return _descending_stable_order(offsets)


def _descending_stable_order(offsets: list) -> list:
    """Indices of ``offsets`` by descending value, ties in ascending index.

    The order ``sorted(range(n), key=offsets.__getitem__, reverse=True)``
    gives. Offsets within 31 bits go through one radix pass over an int
    arena, as the final link does: under pcc1 the keyed ``sorted`` called a
    lambda per row and drained a generator (two thirds of a prior-gate
    merge's relocation reads). Larger offsets keep ``sorted``.
    """
    count = len(offsets)
    for offset in offsets:
        if offset > 0x7FFFFFFF:
            return sorted(range(count), key=lambda index: offsets[index], reverse=True)
    index_base = _final_link_order_index_base(count)
    index_mask = index_base - 1
    order = CompilerIntArena(count)
    indices: list[int] = []
    try:
        for index in range(count):
            order.append((0x7FFFFFFF - offsets[index]) * index_base + index)
        order.sort_nonnegative_radix()
        for index in range(count):
            indices.append(order.get_unchecked(index) & index_mask)
    finally:
        order.close()
    return indices


def _packed_section_target_relocations(packed: PackedNativeObject, section_index: int):
    """Read full rows only for section targets; ordinary symbol rows need one u32."""
    section = packed.sections[section_index]
    data = packed.encoded
    targets = []
    if type(packed) is PackedNativeObject and packed.has_ordered_extern_rows(section_index):
        return targets
    count = section.relocation_count
    if count > 0 and (
        section.relocation_offset < 0
        or count > (len(data) - section.relocation_offset) // _RELOCATION.size
    ):
        raise NativeObjectError("truncated pcc-native relocation")
    for index in range(count):
        start = section.relocation_offset + index * _RELOCATION.size
        if _NATIVE_PAYLOAD_READS:
            target = load_i32(data, abi_constant("object.bytes.data_offset") + start + 28) & 0xFFFFFFFF
        else:
            target, = _U32.unpack_from(data, start + 28)
        if target != _NONE_INDEX:
            fields = _relocation_fields_at(data, start)
            targets.append((
                fields[0], _decode_index(fields[1]), fields[2], bool(fields[3]),
                fields[4], fields[5], _decode_index(fields[6]),
                _decode_index(fields[7]), None if fields[8] == -1 else fields[8],
            ))
    # Match the public iterator's order, including its tie behavior. Only
    # the selected rows need sorting for a non-monotone source table.
    if section.relocation_order < 0:
        return targets
    if section.relocation_order > 0:
        targets.reverse()
        return targets
    return sorted(targets, key=lambda row: row[0], reverse=True)


def _packed_relocation_indices(fields):
    return (
        _decode_index(fields[1]),
        _decode_index(fields[6]),
        _decode_index(fields[7]),
    )


def _packed_relocations_in_storage_order(
    packed: PackedNativeObject,
    section: PackedNativeSection,
):
    for index in range(section.relocation_count):
        yield _packed_relocation_fields_at(packed, section, index)


def _packed_relocation_fields_at(
    packed: PackedNativeObject,
    section: PackedNativeSection,
    index: int,
):
    return _relocation_fields_at(
        packed.encoded,
        section.relocation_offset + index * _RELOCATION.size,
    )


def _packed_is_zerofill(section: PackedNativeSection) -> bool:
    return (section.flags & spec.SECTION_TYPE) in (spec.S_ZEROFILL, 0x12)


def _packed_contains_inline_data(
    section: PackedNativeSection,
    offset: int,
    width: int,
) -> bool:
    return any(
        region_offset <= offset
        and offset + width <= region_offset + region_length
        for region_offset, region_length, _kind in section.data_in_code
    )


def _validate_packed_native_object(
    packed: PackedNativeObject,
) -> frozenset[int]:
    sections = packed.sections
    symbols = packed.symbols
    seen_names: set[str] = set()
    saw_external_definition = False
    saw_undefined = False
    last_defined_key: dict[bool, tuple[int, int] | None] = {
        False: None,
        True: None,
    }
    last_undefined_name: str | None = None
    defined_count = 0
    symbols_by_section: list[list[PackedNativeSymbol]] = [
        [] for _section in sections
    ]
    for symbol in symbols:
        _validate_name(symbol.name, "symbol")
        if symbol.name in seen_names:
            raise NativeObjectError(
                f"native object duplicates symbol {symbol.name!r}"
            )
        seen_names.add(symbol.name)
        if not 0 <= symbol.offset <= _UINT64_MAX:
            raise NativeObjectError("symbol offset is outside uint64 range")
        if not isinstance(symbol.weak_reference, bool):
            raise NativeObjectError("weak reference flag must be boolean")
        if symbol.weak_reference and symbol.section_index:
            raise NativeObjectError("weak reference must be undefined")
        if not isinstance(symbol.weak_definition, bool):
            raise NativeObjectError("weak definition flag must be boolean")
        if symbol.weak_definition and (not symbol.external or not symbol.section_index):
            raise NativeObjectError("weak definition must be externally defined")
        if symbol.section_index == 0:
            saw_undefined = True
            if (
                not symbol.external
                or symbol.private_external
                or symbol.offset != 0
            ):
                raise NativeObjectError(
                    f"undefined symbol {symbol.name!r} has invalid attributes"
                )
            if (
                last_undefined_name is not None
                and symbol.name < last_undefined_name
            ):
                raise NativeObjectError(
                    "undefined symbols are not in canonical name order"
                )
            last_undefined_name = symbol.name
            continue
        defined_count += 1
        if saw_undefined:
            raise NativeObjectError(
                "defined symbol appears after the undefined partition"
            )
        if not 1 <= symbol.section_index <= len(sections):
            raise NativeObjectError(
                f"symbol {symbol.name!r} names section {symbol.section_index}"
            )
        if symbol.private_external and not symbol.external:
            raise NativeObjectError(
                f"private-extern symbol {symbol.name!r} is not external"
            )
        if symbol.external:
            saw_external_definition = True
        elif saw_external_definition:
            raise NativeObjectError(
                "local symbol appears after the external partition"
            )
        defined_key = (symbol.section_index, symbol.offset)
        previous_key = last_defined_key[symbol.external]
        if previous_key is not None and defined_key < previous_key:
            visibility = "external" if symbol.external else "local"
            raise NativeObjectError(
                f"{visibility} symbols are not in canonical section order"
            )
        last_defined_key[symbol.external] = defined_key
        symbols_by_section[symbol.section_index - 1].append(symbol)
    if not defined_count:
        raise NativeObjectError("at least one defined symbol is required")

    section_names: set[tuple[str, str]] = set()
    seen_zerofill_segments: set[str] = set()
    vm_cursor = 0
    targeted_symbols: set[int] = set()
    validated_sections = []
    ordered_extern = set()
    for section_index, section in enumerate(sections):
        _validate_name(section.segname, "segment")
        _validate_name(section.sectname, "section")
        if len(section.segname) > 16 or len(section.sectname) > 16:
            raise NativeObjectError("segment/section name exceeds 16 bytes")
        key = (section.segname, section.sectname)
        if key in section_names:
            raise NativeObjectError(f"native object duplicates section {key!r}")
        section_names.add(key)
        if section.align_log2 > 31:
            raise NativeObjectError("native section alignment exceeds 31")
        vm_cursor = _align_up(vm_cursor, section.align_log2)
        if vm_cursor > _UINT64_MAX - section.vm_size:
            raise NativeObjectError("native object virtual layout exceeds uint64")
        vm_cursor += section.vm_size

        section_symbols = symbols_by_section[section_index]
        empty_text = False
        is_zerofill = _packed_is_zerofill(section)
        if is_zerofill:
            seen_zerofill_segments.add(section.segname)
            if section.data_size:
                raise NativeObjectError(
                    f"zerofill section {section.sectname} must not carry file payload"
                )
            if section.zerofill_size <= 0:
                raise NativeObjectError(
                    f"zerofill section {section.sectname} needs a positive size"
                )
            if section.relocation_count:
                raise NativeObjectError(
                    f"zerofill section {section.sectname} cannot have relocations"
                )
            if section.data_in_code:
                raise NativeObjectError(
                    f"zerofill section {section.sectname} cannot contain data-in-code"
                )
        else:
            if section.segname in seen_zerofill_segments:
                raise NativeObjectError(
                    f"content section {section.sectname} after a zerofill section"
                )
            if section.data_size == 0:
                empty_text = _empty_text_shape(
                    section.segname, section.sectname, section_symbols,
                    section.relocation_count, section.data_in_code,
                )
                if not empty_text:
                    raise NativeObjectError(
                        f"empty section {section.segname},{section.sectname}"
                    )
            if section.zerofill_size:
                raise NativeObjectError(
                    f"{section.sectname}: zerofill_size on a non-zerofill section"
                )

        section_type = section.flags & spec.SECTION_TYPE
        if section.flags & spec.S_ATTR_DEBUG:
            if section_type != spec.S_REGULAR or section_symbols:
                raise NativeObjectError(
                    "S_ATTR_DEBUG sections must be regular and contain no symbols"
                )
        _validate_packed_data_in_code(section)
        for symbol in section_symbols:
            if symbol.weak_definition and not spec.holds_weak_definitions(
                    section.segname, section.sectname, bool(section.flags & spec.S_ATTR_PURE_INSTRUCTIONS)):
                raise NativeObjectError("weak definition requires an external code or data symbol")
            if not 0 <= symbol.offset < section.vm_size and not (empty_text and symbol.offset == 0):
                raise NativeObjectError(
                    f"symbol {symbol.name!r} offset {symbol.offset} outside "
                    f"{section.sectname}"
                )
            if (
                section.flags & spec.S_ATTR_PURE_INSTRUCTIONS
                and symbol.offset % 4 != 0
                and not _packed_contains_inline_data(section, symbol.offset, 1)
            ):
                raise NativeObjectError(
                    f"symbol {symbol.name!r} offset {symbol.offset} is not "
                    "instruction-aligned"
                )
        order = _validate_packed_relocations(packed, section_index, targeted_symbols, ordered_extern)
        _validate_packed_special_section(packed, section_index)
        if order != section.relocation_order:
            section = PackedNativeSection(
                section.segname, section.sectname, section.flags, section.align_log2,
                section.zerofill_size, section.data_offset, section.data_size,
                section.relocation_offset, section.relocation_count, section.data_in_code, order,
            )
        validated_sections.append(section)
    packed.sections = tuple(validated_sections)
    result = frozenset(targeted_symbols)
    if ordered_extern and type(packed.encoded) is bytes:
        packed._ordered_extern_proof = (
            packed.encoded, packed.sections, packed.symbols, result, frozenset(ordered_extern),
        )
    return result


def _validate_packed_data_in_code(section: PackedNativeSection) -> None:
    last_region_end = 0
    is_code = bool(section.flags & spec.S_ATTR_PURE_INSTRUCTIONS)
    for offset, length, kind in section.data_in_code:
        if not is_code:
            raise NativeObjectError(
                "data-in-code regions are only valid in instruction sections"
            )
        if kind not in _DATA_IN_CODE_KINDS:
            raise NativeObjectError(f"unrecognised data-in-code kind {kind}")
        if not 0 < length <= 0xFFFF:
            raise NativeObjectError(
                f"data-in-code length {length} outside uint16 range"
            )
        unit = _DATA_IN_CODE_UNITS[kind]
        if offset % unit != 0 or length % unit != 0:
            raise NativeObjectError(
                f"data-in-code kind {kind} needs {unit}-byte units"
            )
        if offset < last_region_end:
            raise NativeObjectError(
                "data-in-code regions must be ordered and non-overlapping"
            )
        instruction_gap = offset - last_region_end
        if instruction_gap and (
            last_region_end % 4 != 0 or instruction_gap % 4 != 0
        ):
            raise NativeObjectError(
                "bytes outside data-in-code regions must be whole aligned "
                "arm64 instructions"
            )
        if not 0 <= offset <= section.data_size - length:
            raise NativeObjectError(
                f"data-in-code range at {offset} outside {section.sectname}"
            )
        last_region_end = offset + length
    if is_code:
        trailing = section.data_size - last_region_end
        if trailing and (last_region_end % 4 != 0 or trailing % 4 != 0):
            raise NativeObjectError(
                "bytes outside data-in-code regions must be whole aligned "
                "arm64 instructions"
            )


def _ascending_symbol_targets(data: bytes, start: int, count: int,
                              data_size: int, symbol_count: int):
    """Prove the emitter's common increasing, aligned extern rows in one pass.

    A strict increase proves offset uniqueness without a bitmap. Any other
    order, shape or range defers the entire section to the general validator,
    which owns diagnostics, inline data, addends and companion records.
    """
    if start < 0 or count <= 0 or count > (len(data) - start) // 44:
        return None
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        from .native_object_host_rows import ascending_symbol_targets
        return ascending_symbol_targets(data, start, count, data_size, symbol_count)
    native = _NATIVE_PAYLOAD_READS
    cursor: int = start
    if native:
        cursor += abi_constant("object.bytes.data_offset")
    targets: set[int] = set()
    previous: int = -1
    unsigned: int = int(spec.ARM64_RELOC_UNSIGNED)
    branch: int = int(spec.ARM64_RELOC_BRANCH26)
    page: int = int(spec.ARM64_RELOC_PAGE21)
    pageoff: int = int(spec.ARM64_RELOC_PAGEOFF12)
    got: int = int(spec.ARM64_RELOC_GOT_LOAD_PAGE21)
    gotoff: int = int(spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12)
    end: int = cursor + count * 44
    while cursor < end:
        if native:
            # Keep the byte owner live. Never retain an interior pointer over
            # the set insertion. Negative signed loads include high-bit u64s.
            offset: int = load_i64(data, cursor)
            symbol: int = load_i32(data, cursor + 8) & 0xFFFFFFFF
            kind: int = load_i32(data, cursor + 12) & 0xFFFFFFFF
            pcrel: int = load_i8(data, cursor + 16) & 0xFF
            length: int = load_i8(data, cursor + 17) & 0xFF
            if (load_i64(data, cursor + 20) != 0
                    or load_i64(data, cursor + 28) != -1
                    or load_i64(data, cursor + 36) != -1):
                return None
        else:
            fields = _RELOCATION.unpack_from(data, cursor)
            if fields[5] or fields[6] != _NONE_INDEX or fields[7] != _NONE_INDEX or fields[8] != -1:
                return None
            offset = int(fields[0])
            symbol = int(fields[1])
            kind = int(fields[2])
            pcrel = int(fields[3])
            length = int(fields[4])
        if (offset <= previous or offset > 0x7FFFFFFF or offset & 3
                or symbol >= symbol_count):
            return None
        if kind == unsigned:
            if pcrel != 0 or length != 3 or offset > data_size - 8:
                return None
        else:
            if length != 2 or offset > data_size - 4:
                return None
            if kind == branch or kind == page or kind == got:
                if pcrel != 1:
                    return None
            elif kind == pageoff or kind == gotoff:
                if pcrel != 0:
                    return None
            else:
                return None
        targets.add(symbol)
        previous = offset
        cursor += 44
    return targets


def _validate_packed_relocations(
    packed: PackedNativeObject,
    section_index: int,
    targeted_symbols: set[int],
    ordered_extern: set[int],
) -> int:
    section = packed.sections[section_index]
    if section.relocation_count == 0:
        return -1
    targets = _ascending_symbol_targets(
        packed.encoded, section.relocation_offset, section.relocation_count,
        section.data_size, len(packed.symbols),
    )
    if targets is not None:
        targeted_symbols.update(targets)
        ordered_extern.add(section_index)
        return 1 if section.relocation_count > 1 else -1
    seen_offsets: set[int] = set()
    offset_bitmap = _relocation_offset_bitmap(section.data_size, section.relocation_count)
    previous_offset = -1
    ascending = True
    descending = True
    for relocation_index in range(section.relocation_count):
        fields = _packed_relocation_fields_at(packed, section, relocation_index)
        (
            offset,
            _symbol_raw,
            relocation_type,
            pcrel,
            length,
            addend,
            _target_section_raw,
            _minuend_raw,
            target_offset_raw,
        ) = fields
        symbol_index = _decode_index(_symbol_raw)
        target_section_index = _decode_index(_target_section_raw)
        minuend_index = _decode_index(_minuend_raw)
        if pcrel not in (0, 1):
            raise NativeObjectError("relocation pcrel byte is not boolean")
        has_symbol = symbol_index is not None
        has_section = target_section_index is not None
        if has_symbol == has_section:
            raise NativeObjectError(
                "relocation must name exactly one symbol or section"
            )
        if symbol_index is not None and not 0 <= symbol_index < len(packed.symbols):
            raise NativeObjectError(
                f"relocation symbol index {symbol_index} is out of range"
            )
        if symbol_index is not None:
            targeted_symbols.add(symbol_index)
        if target_section_index is not None and not (
            1 <= target_section_index <= len(packed.sections)
        ):
            raise NativeObjectError(
                f"relocation target section index {target_section_index} is out of range"
            )
        if minuend_index is not None and not 0 <= minuend_index < len(packed.symbols):
            raise NativeObjectError(
                f"relocation minuend symbol index {minuend_index} is out of range"
            )
        if minuend_index is not None:
            targeted_symbols.add(minuend_index)
        shape = _PROVEN_RELOCATION_SHAPES.get(relocation_type)
        if shape is None:
            raise NativeObjectError(
                f"relocation type {relocation_type} not differentially proven yet"
            )
        if (bool(pcrel), length) not in shape["forms"]:
            raise NativeObjectError(
                f"relocation at {offset}: type {relocation_type} has an "
                "invalid pcrel/length shape"
            )
        if addend:
            if not shape["addend"] or not 0 < addend <= _ADDEND_MAX:
                raise NativeObjectError(
                    f"relocation at {offset}: invalid addend {addend}"
                )
        if relocation_type == spec.ARM64_RELOC_SUBTRACTOR:
            if target_section_index is not None or minuend_index is None:
                raise NativeObjectError(
                    "SUBTRACTOR requires extern subtrahend and minuend symbols"
                )
            assert symbol_index is not None
            if packed.symbols[symbol_index].name == packed.symbols[minuend_index].name:
                raise NativeObjectError(
                    "SUBTRACTOR minuend and subtrahend must be distinct"
                )
        elif minuend_index is not None:
            raise NativeObjectError(
                "minuend is only valid on an ARM64_RELOC_SUBTRACTOR pair"
            )
        target_offset = None if target_offset_raw == -1 else target_offset_raw
        if target_section_index is not None:
            if relocation_type != spec.ARM64_RELOC_UNSIGNED:
                raise NativeObjectError(
                    "only UNSIGNED section-target relocations are proven"
                )
            target = packed.sections[target_section_index - 1]
            if target_offset is not None and not 0 <= target_offset < target.vm_size:
                raise NativeObjectError(
                    f"section-target offset {target_offset} outside "
                    f"{target.segname},{target.sectname}"
                )
            target_type = target.flags & spec.SECTION_TYPE
            if target_type == spec.S_CSTRING_LITERALS or (
                target.segname == "__DATA"
                and target.sectname in ("__cfstring", "__objc_classrefs")
            ):
                raise NativeObjectError(
                    "section-target relocation to linker-special section "
                    f"{target.segname},{target.sectname} is not proven"
                )
        elif target_offset is not None:
            raise NativeObjectError(
                "target_offset is only valid on a section-target relocation"
            )
        width = 1 << length
        if not 0 <= offset <= section.data_size - width:
            raise NativeObjectError(
                f"relocation offset {offset} outside {section.sectname}"
            )
        if offset > 0x7FFFFFFF:
            raise NativeObjectError(
                f"relocation offset {offset} exceeds signed r_address range"
            )
        if (
            section.flags & spec.S_ATTR_PURE_INSTRUCTIONS
            and offset % 4 != 0
            and not _packed_contains_inline_data(section, offset, width)
        ):
            raise NativeObjectError(
                f"relocation offset {offset} is not instruction-aligned in "
                f"{section.sectname}"
            )
        if not _claim_relocation_offset(offset, offset_bitmap, seen_offsets):
            raise NativeObjectError(
                f"multiple relocation requests at offset {offset} in "
                f"{section.segname},{section.sectname}"
            )
        if relocation_index:
            ascending = ascending and previous_offset < offset
            descending = descending and previous_offset > offset
        previous_offset = offset
    if descending:
        return -1
    return 1 if ascending else 0


def _validate_packed_special_section(
    packed: PackedNativeObject,
    section_index: int,
) -> None:
    from .precise_stackmap import PreciseStackMapError, _scan_stack_map_payload

    section = packed.sections[section_index]
    key = (section.segname, section.sectname)
    section_type = section.flags & spec.SECTION_TYPE
    special = (
        section_type == spec.S_MOD_INIT_FUNC_POINTERS
        or key == ("__DATA", "__mod_init_func")
        or key == ("__LD", "__compact_unwind")
        or key == ("__TEXT", "__eh_frame")
        or section.sectname == "__pcc_stackmaps"
    )
    if not special:
        return
    if section_type == spec.S_MOD_INIT_FUNC_POINTERS:
        if key != ("__DATA", "__mod_init_func"):
            raise NativeObjectError(
                "mod-init pointer section must be __DATA,__mod_init_func"
            )
        if section.flags != MOD_INIT_SECTION_FLAGS:
            raise NativeObjectError(
                "__mod_init_func must use S_MOD_INIT_FUNC_POINTERS only"
            )
        if section.align_log2 < 3 or section.data_size % 8 != 0:
            raise NativeObjectError(
                "__mod_init_func must be pointer-aligned whole 64-bit slots"
            )
        pointer_offsets: set[int] = set()
        relocation_index = 0
        while relocation_index < section.relocation_count:
            entry = _packed_relocation_fields_at(
                packed,
                section,
                relocation_index,
            )
            if (
                entry[2] == spec.ARM64_RELOC_UNSIGNED
                and not entry[3]
                and entry[4] == 3
            ):
                pointer_offsets.add(entry[0])
            relocation_index += 1
        expected = set(range(0, section.data_size, 8))
        if (
            pointer_offsets != expected
            or section.relocation_count != len(expected)
        ):
            raise NativeObjectError(
                "every __mod_init_func slot needs exactly one 64-bit "
                "UNSIGNED relocation"
            )
    elif key == ("__DATA", "__mod_init_func"):
        raise NativeObjectError(
            "__DATA,__mod_init_func needs S_MOD_INIT_FUNC_POINTERS"
        )

    if key == ("__LD", "__compact_unwind"):
        if section.flags != COMPACT_UNWIND_SECTION_FLAGS:
            raise NativeObjectError(
                "__compact_unwind must be S_REGULAR|S_ATTR_DEBUG"
            )
        if section.align_log2 < 3 or section.data_size % 32 != 0:
            raise NativeObjectError(
                "arm64 __compact_unwind must contain aligned 32-byte rows"
            )
        function_offsets: set[int] = set()
        relocation_index = 0
        while relocation_index < section.relocation_count:
            entry = _packed_relocation_fields_at(
                packed,
                section,
                relocation_index,
            )
            if (
                entry[2] == spec.ARM64_RELOC_UNSIGNED
                and not entry[3]
                and entry[4] == 3
            ):
                function_offsets.add(entry[0])
            relocation_index += 1
        if not set(range(0, section.data_size, 32)).issubset(function_offsets):
            raise NativeObjectError(
                "every __compact_unwind row needs a function-address "
                "UNSIGNED relocation"
            )
    elif key == ("__TEXT", "__eh_frame"):
        if section.flags != EH_FRAME_SECTION_FLAGS:
            raise NativeObjectError(
                "__eh_frame has the wrong coalesced/live-support flags"
            )
        if section.align_log2 < 3:
            raise NativeObjectError("__eh_frame must be at least 8-byte aligned")

    if key == ("__DATA", "__pcc_stackmaps"):
        if section.flags != PCC_STACKMAP_SECTION_FLAGS:
            raise NativeObjectError("__pcc_stackmaps must be a regular section")
        if section.align_log2 < 3:
            raise NativeObjectError("__pcc_stackmaps must be 8-byte aligned")
        if any(
            symbol.section_index == section_index + 1
            for symbol in packed.symbols
        ):
            raise NativeObjectError(
                "__pcc_stackmaps cannot define data symbols"
            )
        try:
            _count, scanned, _table_start, _table_count = _scan_stack_map_payload(
                packed.section_data(section_index)
            )
        except PreciseStackMapError as exc:
            raise NativeObjectError(
                f"invalid __pcc_stackmaps payload: {exc}"
            ) from exc
        relocation_by_offset: dict[int, int] = {}
        relocation_index = 0
        while relocation_index < section.relocation_count:
            entry = _packed_relocation_fields_at(
                packed,
                section,
                relocation_index,
            )
            relocation_by_offset[entry[0]] = relocation_index
            relocation_index += 1
        address_offsets = [start + 8 for _fid, start, _end in scanned]
        missing_address_offset = False
        for offset in address_offsets:
            if offset not in relocation_by_offset:
                missing_address_offset = True
                break
        if (
            len(relocation_by_offset) != section.relocation_count
            or len(relocation_by_offset) != len(address_offsets)
            or missing_address_offset
        ):
            raise NativeObjectError(
                "every stack-map function address needs exactly one relocation"
            )
        payload = packed.section_data(section_index)
        for offset in address_offsets:
            entry = _packed_relocation_fields_at(
                packed,
                section,
                relocation_by_offset[offset],
            )
            symbol_index, target_section_index, minuend_index = (
                _packed_relocation_indices(entry)
            )
            if (
                entry[2] != spec.ARM64_RELOC_UNSIGNED
                or entry[3]
                or entry[4] != 3
                or target_section_index is not None
                or minuend_index is not None
                or entry[5]
                or symbol_index is None
            ):
                raise NativeObjectError(
                    "stack-map function address needs a plain 64-bit "
                    "UNSIGNED symbol relocation"
                )
            if bytes(payload[offset:offset + 8]) != b"\0" * 8:
                raise NativeObjectError(
                    "relocatable stack-map function address must be zero"
                )
    elif section.sectname == "__pcc_stackmaps":
        raise NativeObjectError("__pcc_stackmaps must live in __DATA")


def is_native_object_bytes(data: object) -> bool:
    return isinstance(data, bytes) and data.startswith(MAGIC)


def _append_name(out: list[bytes], value: str) -> None:
    _validate_name(value, "object")
    raw = value.encode()
    out.append(_U32.pack(len(raw)))
    out.append(raw)


def _encode_index(value: int | None) -> int:
    if value is None:
        return _NONE_INDEX
    if not isinstance(value, int) or isinstance(value, bool):
        raise NativeObjectError("native object index must be an integer")
    if not 0 <= value < _NONE_INDEX:
        raise NativeObjectError("native object index exceeds uint32")
    return value


def _decode_index(value: int) -> int | None:
    return None if value == _NONE_INDEX else value


def _validate_count(value: int, context: str, *, allow_zero: bool = False) -> None:
    lower = 0 if allow_zero else 1
    if not lower <= value <= _MAX_COUNT:
        raise NativeObjectError(f"native object has invalid {context} count")


def _decode_ascii_name(raw: bytes, context: str) -> str:
    """Decode the wire's ASCII subset through pcc's UTF-8 codec.

    pcc-native ``bytes.decode`` deliberately owns UTF-8 today. ASCII is a
    strict subset, so reject every high byte before using the supported codec;
    this preserves the wire's exact non-ASCII diagnostic without requiring a
    second runtime codec in every compiled worker.
    """

    for byte in raw:
        if byte >= 0x80:
            raise NativeObjectError(f"non-ASCII {context} name")
    try:
        return raw.decode()
    except UnicodeDecodeError as exc:
        # The precheck makes this unreachable for a conforming UTF-8 decoder,
        # but keep the public decoder fail-closed if its implementation drifts.
        raise NativeObjectError(f"non-ASCII {context} name") from exc


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def take(self, size: int) -> bytes:
        if not isinstance(size, int) or size < 0:
            raise NativeObjectError("native object field has invalid size")
        end = self.offset + size
        if end < self.offset or end > len(self.data):
            raise NativeObjectError("truncated pcc-native object")
        value = self.data[self.offset:end]
        self.offset = end
        return value

    def unpack(self, layout: struct.Struct):
        raw = self.take(layout.size)
        return layout.unpack(raw)

    def name(self, context: str) -> str:
        length, = self.unpack(_U32)
        if not 0 < length <= _MAX_NAME_BYTES:
            raise NativeObjectError(f"invalid {context} name length")
        raw = self.take(length)
        value = _decode_ascii_name(raw, context)
        _validate_name(value, context)
        return value

    @property
    def at_end(self) -> bool:
        return self.offset == len(self.data)


class _SpanReader:
    """Bounds-checked reader that records payload spans instead of copying."""

    def __init__(self, data: bytes):
        self.data = data
        self.offset = 0

    def skip(self, size: int) -> int:
        if not isinstance(size, int) or size < 0:
            raise NativeObjectError("native object field has invalid size")
        start = self.offset
        end = start + size
        if end < start or end > len(self.data):
            raise NativeObjectError("truncated pcc-native object")
        self.offset = end
        return start

    def unpack(self, layout: struct.Struct):
        start = self.skip(layout.size)
        return layout.unpack_from(self.data, start)

    def name(self, context: str) -> str:
        length, = self.unpack(_U32)
        if not 0 < length <= _MAX_NAME_BYTES:
            raise NativeObjectError(f"invalid {context} name length")
        start = self.skip(length)
        value = _decode_ascii_name(
            self.data[start:start + length],
            context,
        )
        _validate_name(value, context)
        return value

    @property
    def at_end(self) -> bool:
        return self.offset == len(self.data)


__all__ = [
    "MAGIC",
    "NativeObject",
    "NativeObjectError",
    "NativeObjectView",
    "PackedNativeObject",
    "PackedNativeSection",
    "PackedNativeSymbol",
    "NativeRelocation",
    "NativeSection",
    "NativeSymbol",
    "decode_native_object",
    "decode_packed_native_object",
    "encode_native_object",
    "encode_native_object_from_sections",
    "is_native_object_bytes",
]
