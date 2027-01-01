"""Link a pcc-produced executable: dyld surface, stubs, GOT, entry point.

LINK-P1-MACHO-LINK-DYLD. `macho_link` merges objects and resolves symbols;
this module turns the merged object into an `MH_EXECUTE` that dyld loads:
addresses assigned, relocations *applied* (not just recorded), libSystem
imports bound through `__stubs` + `__got` with chained fixups, and the whole
thing ad-hoc signed by `macho_codesign` — no ld, no as, no codesign.

Binding mechanism, chosen and pinned: `LC_DYLD_CHAINED_FIXUPS` with
`DYLD_CHAINED_PTR_64_OFFSET`, which needs macOS 12+. That minimum is recorded
in `LC_BUILD_VERSION` (the row asks for the choice and its OS floor to be
explicit, since chained fixups do not exist on older loaders); classic
`LC_DYLD_INFO_ONLY` is deliberately not implemented rather than half-built.

Scope is pcc's own link job: one `__TEXT` (text/stubs/cstring/const), one
`__DATA` for mutable data, `__DATA_CONST` for the GOT. Anything else — a
section the layout does not know, a relocation type outside the proven set,
a missing entry symbol — raises `LinkError` instead of producing a binary
that fails inside dyld.

LINK-P3-PARALLEL keeps every semantic/layout pass above ordered.  Only after
all file offsets are frozen does it materialise disjoint output regions through
bounded workers; signing still consumes the one complete deterministic prefix.
"""

from __future__ import annotations

import hashlib
import os
import struct
import sys
from dataclasses import dataclass
from typing import cast

from pcc import i64
from pcc.extern import c_int64, c_obj, c_ptr, extern
from pcc.unsafe import (
    abi_constant, calloc, darwin_libsystem_symbol, free, int_to_ptr, load_i8, load_i32,
    load_i64, load_ptr, malloc, null, ptr_is_null, ptr_to_int, store_i8,
    store_i32, store_i64,
)

from . import macho_spec as spec
from .macho_codesign import _CD_HEADER_SIZE as _CD_FIXED
from .macho_codesign import _align8, build_signature
from .macho_exports import build_exports_trie
from .macho_archive import ArchiveError, RUNTIME_MAIN_ENTRY, read_archive, select_members, with_library_copies
from .macho_obj import _build_string_table
from .macho_spec import is_user_data_section
from .macho_link import (
    LinkInput,
    LinkError,
    _coerce_link_object,
    _coerce_link_objects,
    _symbol_is_weak_reference,
    link_relocatable_native,
)
from .macho_parallel import (
    OutputRegion,
    ParallelLinkError,
    materialize_output,
    materialize_output_buffer,
)
from .native_object import (
    NativeObject,
    NativeObjectView,
    NativeSymbol,
    OwnedMergedSourceView,
    PackedNativeObject,
    PackedNativeSymbol,
    _validate_final_link_relocation_count,
)
from .precise_stackmap import (
    ARCH_AARCH64,
    PRECISE_STACKMAP_TABLE_SYMBOL,
    RUNTIME_TABLE_VERSION,
    PreciseStackMapError,
    precise_stackmap_runtime_format,
    validate_stack_map_payload,
)

PAGE = 0x4000
TEXT_BASE = 0x100000000
PAGEZERO_SIZE = 0x100000000
_DROPPED_UNWIND_SECTIONS = {
    ("__LD", "__compact_unwind"),
    ("__TEXT", "__eh_frame"),
}
# An arm64 compact-unwind row is {function, length, encoding, personality,
# lsda}; the last two pointers sit at these row offsets.
_COMPACT_UNWIND_ROW_SIZE = 32
_COMPACT_UNWIND_HANDLER_OFFSETS = (16, 24)
# A __text span is reported on every link only once its margin to the
# +-128 MiB branch reach falls under a quarter of that reach.
_TEXT_SPAN_REPORT_MARGIN = 32 * 1024 * 1024

DYLD_CHAINED_PTR_64_OFFSET = 6
# dyld enforces this on __DATA_CONST: the segment is made read-only
# after fixups are applied, and a missing flag is a hard load failure.
SG_READ_ONLY = 0x10
CHAINED_IMPORT = 1

LIBSYSTEM = b"/usr/lib/libSystem.B.dylib"
# The system frameworks that a shared library can request. Each is at version A.
FRAMEWORKS = ("Accelerate", "CoreFoundation", "CoreServices", "IOKit", "Security", "SystemConfiguration")
DARWIN_ZLIB = "/usr/lib/libz.1.dylib"
_IMAGE_LIBRARIES = {
    "libfreetype.6.dylib": "_FT_",
    "libraqm.0.dylib": "_raqm_",
    "libjpeg.8.dylib": "_jpeg_",
}
DYLINKER = b"/usr/lib/dyld"

_S_THREAD_LOCAL_REGULAR = 0x11
_S_THREAD_LOCAL_ZEROFILL = 0x12
_S_THREAD_LOCAL_VARIABLES = 0x13

# adrp x16, <page> ; ldr x16, [x16, #<off>] ; br x16
_STUB_SIZE = 12
_VENEER_SIZE = 12  # adrp x16, page ; add x16, x16, pageoff ; br x16
# Distance between thunk islands.  Any point in __text is within this of
# the nearest island, so it must stay under the +-128 MiB branch reach
# with room for the island tables themselves.
_VENEER_ISLAND_SPAN = 96 * 1024 * 1024
_BRANCH_REACH = 1 << 27
_MIN_CHAINED_FIXUPS_VERSION = (12, 0)
_COMPACT_RELOCATION = struct.Struct("<IIBBBB")
_PROVEN_INPUT_LOAD_COMMANDS = frozenset({
    spec.LC_SEGMENT_64,
    spec.LC_BUILD_VERSION,
    spec.LC_DATA_IN_CODE,
    spec.LC_LINKER_OPTIMIZATION_HINT,
    spec.LC_SYMTAB,
    spec.LC_DYSYMTAB,
})


def _native_patch_words_available() -> bool:
    try:
        return ptr_is_null(null()) != 0
    except NotImplementedError:
        return False


_NATIVE_PATCH_WORDS = _native_patch_words_available()
_py_bytes_new: "extern" = extern("py_bytes_new", (c_ptr, c_int64), c_obj)


def _libsystem_exports_symbol(symbol: str) -> bool:
    """Resolve only against the dylib ordinal this image actually loads.

    Native compilers use the owned loader intrinsic; CPython uses its standard
    library FFI. No compiler, assembler, linker or symbol-list subprocess is used.
    A different host cannot establish the target library's exported symbols.
    """
    from .darwin_platform_abi import DARWIN_SYSTEM_ABI
    if symbol not in DARWIN_SYSTEM_ABI:
        return False
    name = symbol[1:]
    if _NATIVE_PATCH_WORDS:
        encoded = name.encode("ascii")
        buffer = malloc(len(encoded) + 1)
        if ptr_is_null(buffer):
            raise MemoryError("libSystem symbol name allocation failed")
        try:
            for index in range(len(encoded)):
                store_i8(buffer, index, encoded[index])
            store_i8(buffer, len(encoded), 0)
            return not ptr_is_null(darwin_libsystem_symbol(buffer))
        finally:
            free(buffer)
    if sys.platform != "darwin":
        raise LinkError(
            "cannot resolve undefined Mach-O symbol " + repr(symbol)
            + ": target libSystem is unavailable on this host"
        )
    import ctypes
    try:
        library = ctypes.CDLL(LIBSYSTEM.decode("ascii"))
        lookup = library.dlsym
        lookup.argtypes = (ctypes.c_void_p, ctypes.c_char_p)
        lookup.restype = ctypes.c_void_p
        return bool(lookup(library._handle, name.encode("ascii")))
    except OSError as exc:
        raise LinkError("cannot load target libSystem to resolve " + repr(symbol)) from exc


def _validated_symbol_inventory(symbols, label):
    """Keep explicit provider/export inventories exact and deterministic."""
    if not isinstance(symbols, (list, tuple)):
        raise LinkError(label + " must be a list or tuple of symbol names")
    if not symbols:
        return ()
    names = set()
    for name in symbols:
        if not isinstance(name, str) or not name or not name.isascii() or "\0" in name:
            raise LinkError(label + " contains an invalid dyld symbol name")
        if name in names:
            raise LinkError(label + " contains duplicate symbol " + repr(name))
        names.add(name)
    return tuple(sorted(names))


def _validate_import_names(imports, weak_imports, host_import_symbols=()) -> None:
    from .darwin_platform_abi import DARWIN_SYSTEM_ABI
    denied = [name for name in imports
              if name not in host_import_symbols and name not in DARWIN_SYSTEM_ABI]
    if denied:
        raise LinkError(
            "undefined Mach-O symbol(s): " + ", ".join(repr(name) for name in denied)
            + " (outside the Darwin libSystem ABI)"
        )
    missing = [name for name in imports
               if name not in weak_imports and name not in host_import_symbols
               and not _libsystem_exports_symbol(name)]
    if missing:
        raise LinkError(
            "undefined Mach-O symbol(s): " + ", ".join(repr(name) for name in missing)
            + " (not exported by " + LIBSYSTEM.decode("ascii") + ")"
        )


def validate_executable_imports(image: bytes) -> None:
    """Recheck target providers before publishing a cached executable."""
    symbols = spec.parse_object(image).symbols()
    imports = sorted(s["name"] for s in symbols
                     if (s["n_type"] & spec.N_TYPE) == spec.N_UNDF)
    weak_imports = {s["name"] for s in symbols
                    if (s["n_type"] & spec.N_TYPE) == spec.N_UNDF
                    and s["n_desc"] & spec.N_WEAK_REF}
    _validate_import_names(imports, weak_imports)


def _read_patch_word(data: bytearray, offset: int) -> int:
    if (not _NATIVE_PATCH_WORDS or offset < 0 or offset > len(data) - 4
            or type(data) is not bytearray
            or not ptr_is_null(load_ptr(data, abi_constant("object.bytearray.block_offset")))):
        return struct.unpack_from("<I", data, offset)[0]
    return load_i32(data, abi_constant("object.bytearray.data_offset") + offset) & 0xFFFFFFFF


def _write_patch_word(data: bytearray, offset: int, value: int) -> None:
    if (
        not _NATIVE_PATCH_WORDS or offset < 0 or offset > len(data) - 4
        or value < 0 or value > 0xFFFFFFFF
        or type(data) is not bytearray
        or not ptr_is_null(load_ptr(data, abi_constant("object.bytearray.block_offset")))
    ):
        struct.pack_into("<I", data, offset, value)
        return
    store_i32(data, abi_constant("object.bytearray.data_offset") + offset, value)


def _read_patch_signed64(data: bytearray, offset: int) -> int:
    """Read a little-endian pointer addend without a temporary struct tuple."""
    if (
        not _NATIVE_PATCH_WORDS or sys.byteorder != "little"
        or type(data) is not bytearray or type(offset) is not int
        or offset < 0 or offset > len(data) - 8
        or not ptr_is_null(load_ptr(data, abi_constant("object.bytearray.block_offset")))
    ):
        return struct.unpack_from("<q", data, offset)[0]
    return load_i64(data, abi_constant("object.bytearray.data_offset") + offset)


def _write_patch_u64(data: bytearray, offset: int, value: int) -> None:
    """Patch an exact eight-byte field without allocating a packed payload.

    Keep struct's coercion, negative-offset and error behavior for everything
    outside the already-valid native scalar case. The rooted bytearray is
    passed directly to the intrinsic; no derived payload pointer survives a
    managed operation. Raw i64 stores use the signed two's-complement value.
    """
    if (
        not _NATIVE_PATCH_WORDS or sys.byteorder != "little"
        or type(data) is not bytearray or type(offset) is not int
        or type(value) is not int or offset < 0 or offset > len(data) - 8
        or value < 0 or value >= (1 << 64)
        or not ptr_is_null(load_ptr(data, abi_constant("object.bytearray.block_offset")))
    ):
        struct.pack_into("<Q", data, offset, value)
        return
    if value >= (1 << 63):
        value -= 1 << 64
    store_i64(data, abi_constant("object.bytearray.data_offset") + offset, value)


def _text_span_report_wanted(setting, margin: int) -> bool:
    """PCC_LINK_REPORT_TEXT_SPAN: "0", "off" or "" never reports, any other
    value always does, and unset reports only a margin under a quarter of
    the branch reach."""
    if setting is None:
        return margin < _TEXT_SPAN_REPORT_MARGIN
    return setting not in ("0", "off", "")


def _unwind_rows_name_handlers(
    obj, sec, source_view: bool, _owned_output=None,
) -> bool:
    """True when a compact-unwind row points at a personality routine or LSDA.

    Every row pcc's backend emits describes a frame-pointer frame, which the
    frame chain already describes, and relocates only its function address.
    """
    rows = relocations = row_window = row_error = None
    try:
        if source_view:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if _owned_output is not None:
                    row_window = _owned_output.row_window(obj, sec)
                    if row_window is not None:
                        try:
                            rows = row_window.__enter__()
                        except BaseException:
                            row_window = None
                            raise
                        relocations = OwnedMergedSourceView._section_relocation_index_list(
                            obj, rows, ordered=False,
                        )
            if relocations is None:
                rows = OwnedMergedSourceView.compact_relocation_rows(obj, sec)
                relocations = OwnedMergedSourceView.compact_relocation_index_list(
                    obj, sec, ordered=False,
                )
        else:
            relocations = obj.iter_relocations(sec, ordered=False)
        for r in relocations:
            if source_view:
                start = r * 12  # _COMPACT_RELOCATION: <IIBBBB
                if _NATIVE_PATCH_WORDS:
                    address = load_i32(rows, abi_constant("object.bytes.data_offset") + start) & 0xFFFFFFFF
                else:
                    address = _COMPACT_RELOCATION.unpack_from(rows, start)[0]
            else:
                address = r["r_address"]
            if address % _COMPACT_UNWIND_ROW_SIZE in _COMPACT_UNWIND_HANDLER_OFFSETS:
                return True
        return False
    except BaseException:
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if row_window is not None:
                row_error = execution_runtime.exc_info()
        raise
    finally:
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if row_window is not None:
                try:
                    if relocations is not None:
                        relocations = None  # an index list holds nothing to release
                except BaseException:
                    if row_error is None:
                        row_error = execution_runtime.exc_info()
                        raise
                finally:
                    rows = relocations = None
                    try:
                        if row_error is None:
                            row_window.__exit__(None, None, None)
                        else:
                            row_window.__exit__(*row_error)
                    finally:
                        row_window = row_error = None


def _align(value: int, alignment: int) -> int:
    return (value + alignment - 1) & ~(alignment - 1)


def _image_uuid(*parts) -> bytes:
    """LC_UUID from the image's own metadata, as ld64 derives it from output.

    A constant UUID made every executable claim one build, so macOS
    symbolication (sample, Instruments, crash reports) matched any indexed
    dSYM with that UUID (#17). The parts are the load commands with a zero
    UUID, chained fixups, symbol and string tables and the export trie: they
    fix every symbol's name and address without a second pass over the
    code, which the signature already hashes. Equal inputs keep equal bytes.
    """
    digest = hashlib.sha256()
    for part in parts:
        digest.update(struct.pack("<Q", len(part)))
        digest.update(part)
    uuid = bytearray(digest.digest()[:16])
    uuid[6] = (uuid[6] & 0x0F) | 0x50  # RFC 4122 version 5 (name-based, SHA)
    uuid[8] = (uuid[8] & 0x3F) | 0x80  # RFC 4122 variant
    return bytes(uuid)


def _build_seg_info(fixups, seg_vmaddr, seg_size, seg_file_off, _owned_output=None):
    """Encode only the file-backed page prefix that contains chained sites."""
    if not fixups:
        raise LinkError("chained-fixup segment has no sites")
    page_size: int = PAGE
    segment: int = seg_vmaddr
    last_start: int = segment + seg_size - 8
    sites = sorted(fixups, key=lambda item: item[0])
    # Validate the complete order before patching any pointer. Sorting makes
    # duplicates adjacent.
    previous: int = -1
    last_page: int = -1
    payload_owner = None
    payload_size: int = 0
    page_numbers = []
    page_offsets = []
    for vmaddr, out, off, _base_word in sites:
        place: int = vmaddr
        if place == previous:
            raise LinkError(f"duplicate chained-fixup site at {vmaddr:#x}")
        previous = place
        if place < segment or place > last_start:
            raise LinkError(
                f"chained-fixup site {vmaddr:#x} is outside its segment"
            )
        if out is not payload_owner:
            payload_owner = out
            payload_size = len(out.data)
        if place % 4 or off < 0 or off + 8 > payload_size:
            raise LinkError(
                f"chained-fixup site {vmaddr:#x} is not a complete, "
                "four-byte-aligned pointer"
            )
        segment_offset: int = place - segment
        page: int = segment_offset // page_size
        page_offset: int = segment_offset - page * page_size
        if page_offset > page_size - 8:
            raise LinkError(
                f"chained-fixup pointer at {vmaddr:#x} crosses a "
                f"{PAGE:#x}-byte page boundary"
            )
        if page != last_page:
            page_numbers.append(page)
            page_offsets.append(page_offset)
            last_page = page
    # ld64/dyld allow file-backed trailing pages without fixups to be absent
    # from this table. Keep every hole before the last site, and reject an
    # unrepresentable actual site before allocating starts or patching words.
    page_count = last_page + 1
    if page_count > 0xFFFF:
        raise LinkError(
            f"chained-fixup page count {page_count} exceeds uint16; "
            f"last fixup page {last_page} needs a different segment layout"
        )
    page_starts = [0xFFFF] * page_count  # DYLD_CHAINED_PTR_START_NONE
    for index in range(len(page_numbers)):
        page_starts[page_numbers[index]] = page_offsets[index]
    # `next` is the 4-byte stride to the next fixup in this page, 0 for the
    # last. Walk from the end, where the following site is already known. A
    # page holds 4096 four-byte units, so its strides always fit 12 bits.
    following: int = -1
    following_page: int = -1
    strides = []
    position: int = len(sites)
    while position > 0:
        position -= 1
        place = sites[position][0]
        page = (place - segment) // page_size
        stride: int = 0
        if page == following_page:
            stride = (following - place) // 4
        strides.append(stride)
        following = place
        following_page = page
    position = len(sites)
    for _vmaddr, out, off, base_word in sites:
        position -= 1
        word = base_word | (strides[position] << 51)
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if _owned_output is not None:
                _owned_output.patch_word(out, off, word)
                continue
        _write_patch_u64(out.data, off, word)
    info = struct.pack("<IHHQIH", 22 + page_count * 2, PAGE,
                       DYLD_CHAINED_PTR_64_OFFSET, seg_file_off, 0,
                       page_count)
    return info + struct.pack("<" + str(page_count) + "H", *page_starts)


def _adrp_imm(word: int, delta_page: int) -> int:
    lo = delta_page & 3
    hi = (delta_page >> 2) & 0x7FFFF
    return (word & ~((3 << 29) | (0x7FFFF << 5))) | (lo << 29) | (hi << 5)


def _addimm12(word: int, value: int) -> int:
    if not 0 <= value <= 0xFFF:
        raise LinkError(f"page offset {value} does not fit imm12")
    return (word & ~(0xFFF << 10)) | (value << 10)


def _pageoff12(word: int, byte_off: int) -> int:
    """Apply an ARM64_RELOC_PAGEOFF12 byte offset to the right instruction.

    For `add (immediate)` the imm12 field is the byte offset directly. For a
    load/store with unsigned offset (`ldr`/`str`), the imm12 field is the
    byte offset divided by the access size — so the same PAGEOFF12 relocation
    encodes differently depending on the instruction. Writing the raw byte
    offset into a scaled load (the old behavior) put the global at 8x its
    address, which is why the runtime read its GC-index base from the wrong
    global and got zero.
    """
    # Load/store register, unsigned immediate: bits 29:27 == 0b111 and
    # bits 25:24 == 0b01. Bit 26 is the integer/FP-vector V bit and is
    # intentionally excluded, so the same mask recognizes both families.
    is_ldst = (word & 0x3B000000) == 0x39000000
    if is_ldst:
        size = word >> 30  # 0=byte,1=half,2=word,3=doubleword
        # SIMD/FP Q-register transfers encode 16-byte width as size=0 with
        # opc[1]=1, rather than putting 4 in the two-bit size field.  Treating
        # `ldr q` as a byte load writes the raw byte offset into imm12 and the
        # CPU scales it by 16, redirecting literal-pool loads far beyond their
        # target section.
        is_simd_fp = (word & (1 << 26)) != 0
        opc = (word >> 22) & 0x3
        if is_simd_fp and (opc & 0x2):
            size = 4
        scale = 1 << size
        if byte_off % scale != 0:
            raise LinkError(
                f"PAGEOFF12 byte offset {byte_off} not aligned for a "
                f"{scale}-byte load/store"
            )
        imm = byte_off // scale
        if not 0 <= imm <= 0xFFF:
            raise LinkError(f"scaled PAGEOFF12 imm {imm} out of range")
        return (word & ~(0xFFF << 10)) | (imm << 10)
    return _addimm12(word, byte_off)


def _patch_native_text_run(
    rows: bytes, cursor: i64, stop: i64, data: bytearray, base: i64, limit: i64,
    address: i64, targets: bytes, stubs: bytes, table: i64, symbol_count: i64,
) -> i64:
    """Patch rows until one belongs to the general loop; return its cursor.

    ``i64`` words wrap instead of promoting, and carry no overflow check or
    object slot. Every offset is checked here against the section's ``limit``.
    ``targets`` and ``stubs`` hold one address per symbol, or -1, from byte
    ``table`` of their objects.
    """
    while cursor < stop:
        offset: i64 = cast(i64, load_i32(rows, cursor)) & 0xFFFFFFFF
        symbol: i64 = cast(i64, load_i32(rows, cursor + 4)) & 0xFFFFFFFF
        kind: i64 = cast(i64, load_i8(rows, cursor + 11)) & 0xFF
        if symbol >= symbol_count or offset > limit:
            return cursor
        target: i64 = cast(i64, load_i64(targets, table + symbol * 8))
        if target < 0:
            # A call to an import goes through its stub; its GOT loads need a slot.
            if kind != 2:
                return cursor
            target = cast(i64, load_i64(stubs, table + symbol * 8))
            if target < 0:
                return cursor
        word: i64 = cast(i64, load_i32(data, base + offset)) & 0xFFFFFFFF
        if kind == 2:  # BRANCH26
            delta: i64 = target - address - offset
            if delta < -0x8000000 or delta >= 0x8000000 or (delta & 3) != 0:
                return cursor
            word = (word & 0xFC000000) | ((delta >> 2) & 0x03FFFFFF)
        elif kind == 3 or kind == 5:  # PAGE21, or a GOT page relaxed to it
            place: i64 = address + offset
            pages: i64 = (target >> 12) - (place >> 12)
            word = (word & 0x9F00001F) | ((pages & 3) << 29) | (((pages >> 2) & 0x7FFFF) << 5)
        elif kind == 4:  # PAGEOFF12, scaled by a load or store's width
            low: i64 = target & 0xFFF
            scale: i64 = 0
            if (word & 0x3B000000) == 0x39000000:
                scale = word >> 30
                if (word & 0x04800000) == 0x04800000:
                    scale = 4
            scaled: i64 = low >> scale
            if (scaled << scale) != low:
                return cursor
            word = (word & 0xFFC003FF) | (scaled << 10)
        elif kind == 6:  # GOT load relaxed to add xt, xn, #offset
            word = 0x91000000 | ((target & 0xFFF) << 10) | (word & 0x3FF)
        else:
            return cursor
        store_i32(data, base + offset, word)
        cursor = cursor + 12
    return stop


def _native_address_table(names, addresses) -> bytes:
    """One little-endian i64 address per name, or -1 when it has none."""
    size: int = len(names) * 8
    table = malloc(size + 1)
    if ptr_is_null(table):
        raise MemoryError("relocation target allocation failed")
    try:
        at: int = 0
        for name in names:
            store_i64(table, at, addresses.get(name, -1))
            at += 8
        result = _py_bytes_new(table, size)
        if ptr_is_null(result):
            raise MemoryError("relocation target bytes allocation failed")
        return result
    finally:
        free(table)


def _native_patch_target(rows, data) -> bool:
    return (_NATIVE_PATCH_WORDS and sys.byteorder == "little"
            and type(rows) is bytes and type(data) is bytearray
            and ptr_is_null(load_ptr(data, abi_constant("object.bytearray.block_offset"))) != 0)


def _apply_native_text_rows(rows: bytes, runs, data: bytearray, address: int,
                            targets: bytes, stubs: bytes):
    """Patch proven text rows with raw word stores; return the rows left over.

    The native counterpart of ``macho_host_text.apply_defined_text_rows``. The
    ordered-text proof makes every row name its own aligned word, so patches
    commute. The rows returned keep the general loop's order: it still owns
    GOT slots, thunks and every diagnostic. ``targets`` and ``stubs`` come from
    ``_native_address_table``. The caller checked ``_native_patch_target``.
    """
    if len(targets) != len(stubs):
        raise LinkError("text relocation target tables disagree")
    row_count: int = len(rows) // 12
    remaining = []
    limit: i64 = -1
    if len(data) >= 4:
        limit = i64(len(data) - 4)
    rows_base: int = abi_constant("object.bytes.data_offset")
    first: i64 = i64(rows_base)
    data_base: i64 = i64(abi_constant("object.bytearray.data_offset"))
    section_address: i64 = i64(address)
    symbols: i64 = i64(len(targets) // 8)
    position: int = len(runs)
    while position > 0:
        position -= 1
        run = runs[position]
        index: int = int(run[0])
        finish: int = index + int(run[1])
        if index < 0 or finish > row_count:
            raise LinkError("text relocation run is outside its rows")
        end: i64 = i64(rows_base + finish * 12)
        cursor: i64 = i64(rows_base + index * 12)
        while cursor < end:
            cursor = _patch_native_text_run(
                rows, cursor, end, data, data_base, limit, section_address,
                targets, stubs, first, symbols,
            )
            if cursor < end:
                row: i64 = (cursor - first) // 12
                remaining.append(row)
                cursor = cursor + 12
    return remaining


def _apply_native_data_pointers(rows: bytes, order, out, targets: bytes, sites) -> bool:
    """Resolve one data section made only of plain pointers to definitions.

    Each field takes its target's image offset plus its own addend and joins
    ``sites`` for a chained rebase. False means nothing was changed: the
    general loop must read the section.
    """
    data = out.data
    if not _native_patch_target(rows, data):
        return False
    rows_base: int = abi_constant("object.bytes.data_offset")
    data_base: int = abi_constant("object.bytearray.data_offset")
    symbol_count: int = len(targets) // 8
    limit: int = len(data) - 8
    cursor: int = rows_base
    end: int = rows_base + len(rows)
    while cursor < end:
        # Not pc-relative, eight bytes, extern, UNSIGNED.
        if load_i32(rows, cursor + 8) != 0x00010300:
            return False
        symbol: int = load_i32(rows, cursor + 4) & 0xFFFFFFFF
        if symbol >= symbol_count or (load_i32(rows, cursor) & 0xFFFFFFFF) > limit:
            return False
        if load_i64(targets, rows_base + symbol * 8) < 0:
            return False
        cursor += 12
    for index in order:
        cursor = rows_base + index * 12
        offset: int = load_i32(rows, cursor) & 0xFFFFFFFF
        symbol = load_i32(rows, cursor + 4) & 0xFFFFFFFF
        image_offset = (load_i64(targets, rows_base + symbol * 8)
                        + load_i64(data, data_base + offset) - TEXT_BASE)
        sites.append((out, offset, image_offset))
        _write_patch_u64(data, offset, image_offset)
    return True


def _ldr_uimm12(word: int, value: int, scale: int) -> int:
    if value % scale:
        raise LinkError(f"offset {value} not aligned for the load size")
    imm = value // scale
    if not 0 <= imm <= 0xFFF:
        raise LinkError(f"offset {value} does not fit a scaled imm12")
    return (word & ~(0xFFF << 10)) | (imm << 10)


def _branch26(word: int, delta: int) -> int:
    if delta % 4:
        raise LinkError("misaligned branch target")
    words = delta >> 2
    if not -(1 << 25) <= words < (1 << 25):
        # AArch64 b/bl reach +-128 MiB.  Report by how much, so the next
        # reader knows whether the image merely crossed the line or needs
        # range-extension thunks in bulk.
        raise LinkError(
            "branch target out of range: delta "
            + str(delta)
            + " bytes exceeds +-"
            + str(1 << 27)
        )
    return (word & ~0x03FFFFFF) | (words & 0x03FFFFFF)


def _validate_minos(minos) -> tuple[int, int]:
    if (
        not isinstance(minos, tuple)
        or len(minos) != 2
        or any(not isinstance(item, int) or isinstance(item, bool) for item in minos)
    ):
        raise LinkError("minos must be a (major, minor) integer tuple")
    major, minor = minos
    if not (0 <= major <= 0xFFFF and 0 <= minor <= 0xFF):
        raise LinkError(f"minos {minos!r} does not fit LC_BUILD_VERSION")
    if minos < _MIN_CHAINED_FIXUPS_VERSION:
        raise LinkError(
            "LC_DYLD_CHAINED_FIXUPS with DYLD_CHAINED_PTR_64_OFFSET "
            "requires minos >= (12, 0)"
        )
    return major, minor


def _validate_input_load_commands(objects: list[LinkInput]) -> None:
    for index, data in enumerate(objects):
        obj = _coerce_link_object(data, index)
        if isinstance(obj, (NativeObject, NativeObjectView, PackedNativeObject)):
            # NativeObject validation is the internal equivalent of the
            # finite input-command allowlist. It has no Mach-O commands.
            continue
        unsupported = sorted(
            {command.cmd for command in obj.commands}
            - _PROVEN_INPUT_LOAD_COMMANDS
        )
        if unsupported:
            rendered = ", ".join(hex(command) for command in unsupported)
            raise LinkError(
                f"input {index} has unsupported load command(s): {rendered}"
            )
        try:
            # LLVM emits this optional link-quality payload in ordinary
            # production objects.  It has no semantic effect, so the owned
            # linker deliberately ignores its contents after proving the
            # linkedit range is structurally valid.
            obj.linker_optimization_hints()
        except spec.MachOFormatError as exc:
            raise LinkError(f"input {index} has invalid linker hints: {exc}") from exc


@dataclass
class _Out:
    segname: str
    sectname: str
    flags: int
    align_log2: int
    data: bytearray
    addr: int = 0
    fileoff: int = 0
    reserved1: int = 0
    reserved2: int = 0
    zerofill_size: int = 0

    @property
    def vm_size(self) -> int:
        return self.zerofill_size if self.zerofill_size else len(self.data)


def _compact_source_raw_bytes(merged) -> int:
    """Known retained source buffers, without projecting any payloads."""
    if isinstance(merged, OwnedMergedSourceView):
        size = (sum(len(payload) for payload in merged._payloads)
                + sum(len(rows) for rows in merged._raw_relocations))
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            storage = getattr(merged, "_host_row_store", None)
            if storage is not None:
                size += storage.active_bytes + storage.public_copy_bytes
        return size
    if isinstance(merged, NativeObject):
        # The ordinary link view can normalize section-target pointers into
        # independent mutable payloads while retaining the source object.
        return 2 * sum(len(section.data) for section in merged.sections)
    return 0


def _check_compact_copy_peak(compact_budget, raw_bytes: int, label: str) -> None:
    # A conservative sum of known buffers supplements the factory's sampled
    # baseline. It is not a census or proof of all Python allocations/RSS.
    try:
        compact_budget.check_peak(raw_bytes, label=label)
    except PreciseStackMapError as exc:
        sizes = getattr(compact_budget, "last_rejection", "")
        raise LinkError(
            f"Mach-O compact stack-map budget rejected: {exc}" + ("; " + sizes if sizes else "")
        ) from exc


def _check_compact_export_peak(budget, names, live_bytes, label):
    """Charge the verified export roots and transient radix trie to the host budget."""
    from .precise_stackmap import CompactStackMapBudget

    if not isinstance(budget, CompactStackMapBudget):
        raise LinkError("explicit Mach-O exports require a valid compact budget")
    # The compressed trie has at most two nodes per distinct name plus
    # its root. Count pending suffixes, edge labels, encoded records, the
    # join and both offset tables before creating the per-symbol rows.
    size = sum(len(name) for name in names)
    try:
        budget.check_peak(live_bytes + 8 * (size + 32 * len(names)),
                          entries=8 * len(names) + 1, label=label)
    except PreciseStackMapError as exc:
        raise LinkError("Mach-O compact export budget rejected: " + str(exc)) from exc


def _accumulate_external_symbol_state(
    symbols, defined: set[str], undefined: set[str],
) -> None:
    """Borrow one validated table and retain only its external symbol names.

    ``undefined`` accumulates strong references, including already satisfied
    ones. The caller subtracts ``defined`` when asking for pending archive
    references, so a definition in a later input cancels an earlier request.
    Neither the table nor its object/payload owner escapes this call.
    """
    for symbol in symbols:
        if isinstance(symbol, PackedNativeSymbol):
            if symbol.section_index and symbol.external:
                defined.add(symbol.name)
            elif not symbol.section_index and symbol.external and not symbol.weak_reference:
                undefined.add(symbol.name)
            continue
        if isinstance(symbol, NativeSymbol):
            if symbol.section_index and symbol.external:
                defined.add(symbol.name)
            elif not symbol.section_index and symbol.external and not symbol.weak_reference:
                undefined.add(symbol.name)
            continue
        kind = symbol["n_type"] & spec.N_TYPE
        if kind == spec.N_SECT and (symbol["n_type"] & spec.N_EXT):
            defined.add(symbol["name"])
        elif kind == spec.N_UNDF and (symbol["n_type"] & spec.N_EXT) and not _symbol_is_weak_reference(symbol):
            undefined.add(symbol["name"])


def _external_symbol_state(
    objects: list[LinkInput],
) -> tuple[set[str], set[str]]:
    defined, undefined = set(), set()
    for index, data in enumerate(objects):
        obj = _coerce_link_object(data, index)
        if isinstance(obj, PackedNativeObject):
            _accumulate_external_symbol_state(obj.symbols, defined, undefined)
        elif isinstance(obj, NativeObject):
            _accumulate_external_symbol_state(obj.symbols, defined, undefined)
        else:
            _accumulate_external_symbol_state(obj.symbols(), defined, undefined)
    return defined, undefined - defined


def prepare_executable_object(
    objects: list[LinkInput],
    *,
    archives: list[bytes] | tuple[bytes, ...] = (),
    semantic_manifest=None,
    _consume_inputs: bool = False,
    _source_view: bool = False,
    archive_selections=None,
    compact_budget=None,
    coordinator_timing=None,
    required_symbols=(),
    runtime_main=False,
    _relinked: bool = False,
    _python_extension: bool = False,
    _target_triple: str = "",
):
    """Resolve a final link job into its reusable relocatable state.

    Archive selection belongs here: an incremental state must represent the
    exact set of members selected by the unresolved-symbol closure, not merely
    the command-line objects.  The returned object is still pre-layout and
    pre-relocation, so compatible input payloads can patch it before final
    executable layout without re-reading and re-merging every input module.

    ``_relinked`` says that the result is an input of another link, as it is
    when a shared library is published. Only the last link may encode the
    runtime stack-map table, which no later merge reads.

    ``_python_extension`` resolves the C errno accessor through the host.
    Standalone shared libraries use the same OS slot as executables.

    ``_consume_inputs`` transfers the caller's mutable input list. The owned
    CLI uses it to retire decoded inputs after the merge; ordinary API calls
    borrow the list and preserve its contents.

    Optional coarse phases separate original-input validation, the complete
    archive census/selection boundary, and relocatable merging. They are
    nested within ``macho_prepare_inputs``; do not add them to that parent's
    inclusive duration. Semantic layout, if requested, follows the merge.
    """

    required_symbols = _validated_symbol_inventory(required_symbols, "required symbols")
    if required_symbols and semantic_manifest is not None:
        raise LinkError("explicit required symbols do not support semantic layout")
    if required_symbols and compact_budget is not None:
        _check_compact_export_peak(compact_budget, required_symbols, 0, "Mach-O required symbols")
    validate_started = 0
    if coordinator_timing is not None:
        validate_started = coordinator_timing.begin("macho_prepare_validate")
    if _source_view and (not _consume_inputs or semantic_manifest is not None):
        raise LinkError("source view requires an owned final link without semantic layout")
    # Semantic layout decodes and re-encodes a version 2 table after the merge,
    # so only a link without it can emit the version 3 runtime table.
    try:
        runtime_stack_map_format = precise_stackmap_runtime_format()
    except PreciseStackMapError as exc:
        raise LinkError(str(exc)) from exc
    if semantic_manifest is not None and runtime_stack_map_format == RUNTIME_TABLE_VERSION:
        raise LinkError("semantic layout cannot emit a version 3 runtime stack-map table")

    # Archives are pools, not inputs: pull only the members that satisfy
    # something still undefined, repeatedly (see macho_archive).
    resolved_objects = _coerce_link_objects(list(objects))
    if _consume_inputs:
        objects.clear()
    # Validate before archive selection reads the main inputs' symbol tables;
    # otherwise a malformed/foreign input can escape this final-link boundary
    # as a low-level parser exception instead of a deterministic LinkError.
    _validate_input_load_commands(resolved_objects)
    archives_started = 0
    if coordinator_timing is not None:
        coordinator_timing.complete("macho_prepare_validate", validate_started)
        archives_started = coordinator_timing.begin("macho_prepare_archives")
    already_defined, pending = _external_symbol_state(resolved_objects)
    if archives:
        for name in required_symbols:
            if name not in already_defined:
                pending.add(name)
    # A program without an archive can still call div().
    from .darwin_c_library import library_name_objects
    named = library_name_objects(pending)
    if named:
        resolved_objects.extend(_coerce_link_objects(named, start_index=len(resolved_objects)))
        already_defined, pending = _external_symbol_state(resolved_objects)
    named = None
    if archives:
        for archive_index, archive in enumerate(archives):
            try:
                members = with_library_copies(read_archive(archive), already_defined)
            except (ArchiveError, spec.MachOFormatError) as exc:
                raise LinkError(
                    f"archive {archive_index} is outside the proven subset: {exc}"
                ) from exc
            selected_members = [] if archive_selections is not None else None
            pulled, pending = select_members(
                members,
                pending,
                already_defined=already_defined,
                selected_members=selected_members,
                runtime_main=runtime_main,
            )
            if archive_selections is not None:
                import hashlib
                archive_hash = hashlib.sha256(archive).hexdigest()
                for member in selected_members:
                    archive_selections.append({
                        "archive_index": archive_index,
                        "member": member.name,
                        "archive_sha256": archive_hash,
                        "member_sha256": hashlib.sha256(member.data).hexdigest(),
                    })
            resolved_objects.extend(_coerce_link_objects(
                list(pulled),
                start_index=len(resolved_objects),
            ))
            # Only the next archive consumes this rebuilt state. For exact
            # built-in sequences, avoid materialising all symbol tables once
            # more after the final archive. Keep the original iteration and
            # error order for custom/unsized collections, without lookahead.
            if ((type(archives) is not list and type(archives) is not tuple)
                    or archive_index + 1 < len(archives)):
                already_defined, pending = _external_symbol_state(resolved_objects)
                for name in required_symbols:
                    if name not in already_defined:
                        pending.add(name)
        # Archive members are inputs too.  Validate the selected set before the
        # relocatable core consumes it; unselected members were already parsed
        # by read_archive and a malformed member failed above.
        _validate_input_load_commands(resolved_objects)
        # Selection and its receipt callbacks are finished. The resolved
        # objects now own every selected member's bytes; retaining the private
        # census or pulled list would keep those bytes alive after the consuming
        # merge retires its inputs, along with every unused member of the last
        # archive. Leave the caller's archive collection and buffers untouched.
        members = pulled = selected_members = member = None
    already_defined = None
    if "__setjmp" in pending or "__longjmp" in pending:
        from .arm64_jump_intrinsics import darwin_jump_object
        resolved_objects.append(darwin_jump_object(pending))
    if _python_extension and "___error" in pending:
        from .darwin_c_library import extension_errno_object
        resolved_objects.append(extension_errno_object())
    pending = None
    if required_symbols:
        provided, _pending = _external_symbol_state(resolved_objects)
        missing = [name for name in required_symbols if name not in provided]
        if missing:
            raise LinkError("required Mach-O symbols are not defined: " + ", ".join(missing))
        provided = _pending = missing = None
    merge_started = 0
    if coordinator_timing is not None:
        coordinator_timing.complete("macho_prepare_archives", archives_started)
        merge_started = coordinator_timing.begin("macho_prepare_merge")
    # Even one input goes through the relocatable core: that is where CPU,
    # symbol-provenance, companion-relocation, and section-target contracts
    # are normalized and checked. A one-object fast path must not bypass them.
    if _target_triple:
        merged = link_relocatable_native(
            resolved_objects,
            _consume_inputs=_consume_inputs,
            _source_view=_source_view,
            _target_triple=_target_triple,
            _final_executable=semantic_manifest is None and not _relinked,
        )
    elif compact_budget is None:
        merged = link_relocatable_native(
            resolved_objects,
            _consume_inputs=_consume_inputs,
            _source_view=_source_view,
            _final_executable=semantic_manifest is None and not _relinked,
        )
    else:
        merged = link_relocatable_native(
            resolved_objects,
            _consume_inputs=_consume_inputs,
            _source_view=_source_view,
            compact_budget=compact_budget,
            _final_executable=semantic_manifest is None and not _relinked,
        )
    if coordinator_timing is not None:
        coordinator_timing.complete("macho_prepare_merge", merge_started)
    if semantic_manifest is not None:
        # Imported lazily so the ordinary linker path and compiled-stage
        # closure do not acquire semantic-layout policy or JSON machinery.
        from .macho_semantic_layout import (
            SemanticLayoutError,
            apply_semantic_layout,
        )
        try:
            merged = apply_semantic_layout(merged, semantic_manifest).native_object
        except SemanticLayoutError as exc:
            raise LinkError(f"semantic layout rejected: {exc}") from exc
    return merged


def link_executable(
    objects: list[LinkInput],
    *,
    archives: list[bytes] | tuple[bytes, ...] = (),
    entry: str = "_main",
    minos: tuple[int, int] = (12, 0),
    identifier: bytes = b"pcc-linked",
    semantic_manifest=None,
    _consume_inputs: bool = False,
    _direct_source_view: bool = False,
    link_receipt=None,
    export_symbols=(),
    coordinator_timing=None,
    target_triple: str = "",
) -> bytes:
    # Finish only after the preparation frame has returned. In a compiled
    # caller, temporary arguments may stay owned until that frame exits.
    receipt = {} if link_receipt is not None else None
    plan, image_started = _prepare_executable_inputs(
        objects, archives, entry, minos, identifier, semantic_manifest,
        _consume_inputs, _direct_source_view, receipt,
        export_symbols=export_symbols,
        coordinator_timing=coordinator_timing,
        target_triple=target_triple,
    )
    if coordinator_timing is None:
        image = _finish_executable_image(plan, identifier, None)
    else:
        image = _finish_executable_image(plan, identifier, None, coordinator_timing=coordinator_timing)
        coordinator_timing.complete("macho_link_image", image_started)
    if link_receipt is not None:
        import hashlib
        receipt["image_sha256"] = hashlib.sha256(image).hexdigest()
        link_receipt.clear()
        link_receipt.update(receipt)
    return image


def image_library_prefix(path: str) -> str:
    """The public C namespace of a supported versioned image library.

    Require the caller to provide its absolute install name. No search of
    the linker environment or process is involved.
    """
    if not path.startswith("/") or not path.isascii() or "\0" in path:
        return ""
    parts = path.split("/")[1:]
    if any(part in ("", ".", "..") for part in parts):
        return ""
    return _IMAGE_LIBRARIES.get(parts[-1], "")


def framework_path(name: str) -> bytes:
    """The install name for a requested framework or image library."""
    if name == DARWIN_ZLIB or image_library_prefix(name):
        return name.encode("ascii")
    if name not in FRAMEWORKS:
        raise LinkError("unsupported Darwin framework: " + name)
    return ("/System/Library/Frameworks/" + name + ".framework/Versions/A/" + name).encode("ascii")


def _link_shared_template(objects, *, entry, identifier, host_import_symbols=(),
                          framework_symbols=None):
    """Private executable-shaped layout; only the shared publisher may use it.

    A public executable cannot import undefined names from another main
    executable. The temporary image is therefore never returned by that API.
    `framework_symbols` maps an imported name to the framework that exports it.
    """
    # Apple's updated LAPACK interface first shipped in macOS 13.3.
    # Traditional Accelerate imports still use the chained-fixups floor.
    minos = _MIN_CHAINED_FIXUPS_VERSION
    for symbol in framework_symbols or ():
        if "$NEWLAPACK" in symbol:
            minos = (13, 3)
            break
    plan, _image_started = _prepare_executable_inputs(
        objects, (), entry, minos, identifier, None, False, False,
        host_import_symbols=host_import_symbols, framework_symbols=framework_symbols,
    )
    return _finish_executable_image(plan, identifier, None)


def _prepare_executable_inputs(objects, archives, entry, minos, identifier,
                               semantic_manifest, consume_inputs,
                               direct_source_view, link_receipt=None,
                               export_symbols=(), host_import_symbols=(), coordinator_timing=None,
                               framework_symbols=None, target_triple=""):
    # Preserve fail-closed option validation before parsing potentially large
    # inputs.  ``link_prepared_executable`` validates again for direct users.
    if target_triple:
        from .self_backend_target_match import ios_deployment_version

        version = ios_deployment_version(target_triple)
        if version is None:
            raise LinkError("unsupported Mach-O executable target: " + target_triple)
        if version[0] < 15:
            raise LinkError("chained fixups require iOS 15 or later")
        minos = (version[0], version[1])
    minos = _validate_minos(minos)
    export_symbols = _validated_symbol_inventory(export_symbols, "export symbols")
    host_import_symbols = _validated_symbol_inventory(host_import_symbols, "host import symbols")
    selections = [] if link_receipt is not None else None
    if link_receipt is not None:
        link_receipt["archive_members"] = selections
    image_started = 0
    if coordinator_timing is not None:
        prepare_started = coordinator_timing.begin("macho_prepare_inputs")
    merged = prepare_executable_object(
        objects,
        archives=archives,
        semantic_manifest=semantic_manifest,
        _consume_inputs=consume_inputs,
        _source_view=direct_source_view,
        archive_selections=selections,
        required_symbols=export_symbols,
        runtime_main=entry == "_main",
        coordinator_timing=coordinator_timing,
        _target_triple=target_triple,
    )
    if coordinator_timing is not None:
        coordinator_timing.complete("macho_prepare_inputs", prepare_started)
        image_started = coordinator_timing.begin("macho_link_image")
    plan = _prepare_executable_image(
        merged,
        _consume_source=consume_inputs and direct_source_view,
        entry=entry,
        minos=minos,
        identifier=identifier,
        link_receipt=link_receipt,
        export_symbols=export_symbols,
        host_import_symbols=host_import_symbols,
        framework_symbols=framework_symbols,
        target_triple=target_triple,
    )
    return plan, image_started


def link_prepared_executable(
    merged: NativeObject,
    *,
    entry: str = "_main",
    minos: tuple[int, int] = (12, 0),
    identifier: bytes = b"pcc-linked",
    phase_callback=None,
    compact_budget=None,
    coordinator_timing=None,
    export_symbols=(),
) -> bytes:
    """Finalize one validated, already-merged object as an executable.

    This is the narrow incremental-link seam.  It deliberately accepts only
    ``NativeObject``: external Mach-O and archive validation must happen in
    :func:`prepare_executable_object`, never be bypassed by a cache hit.
    """
    if compact_budget is None:
        plan = _prepare_executable_image(merged, entry=entry, minos=minos,
                                         identifier=identifier, export_symbols=export_symbols)
        if coordinator_timing is None:
            return _finish_executable_image(plan, identifier, phase_callback)
        return _finish_executable_image(
            plan, identifier, phase_callback,
            coordinator_timing=coordinator_timing,
        )
    plan = _prepare_executable_image(
        merged, entry=entry, minos=minos, identifier=identifier,
        compact_budget=compact_budget,
        export_symbols=export_symbols,
    )
    # An owned source view retires its payloads while the image is prepared,
    # so measure what the source still keeps alive afterwards.
    retained_source_bytes = _compact_source_raw_bytes(merged)
    if coordinator_timing is None:
        return _finish_executable_image(
            plan, identifier, phase_callback, compact_budget=compact_budget,
            retained_source_bytes=retained_source_bytes,
        )
    return _finish_executable_image(
        plan, identifier, phase_callback, compact_budget=compact_budget,
        retained_source_bytes=retained_source_bytes,
        coordinator_timing=coordinator_timing,
    )


def _mark_native_row_symbols(
    rows: bytes, cursor: i64, end: i64, flags: i64, symbol_count: i64,
    branch: i64, got_page: i64, got_offset: i64, tallies: i64,
) -> i64:
    """Record how rows use each symbol: 1 referenced, 2 stub or GOT, 4 called.

    Returns the cursor of the first row that names no symbol, else ``end``.
    """
    while cursor < end:
        if cast(i64, load_i8(rows, cursor + 10)) != 0:
            index: i64 = cast(i64, load_i32(rows, cursor + 4)) & 0xFFFFFFFF
            if index >= symbol_count:
                return cursor
            kind: i64 = cast(i64, load_i8(rows, cursor + 11)) & 0xFF
            seen: i64 = cast(i64, load_i8(int_to_ptr(flags), index)) | 1
            if kind == branch:
                seen |= 6
                if tallies != 0:
                    # One word per validated symbol index. nreloc is u32.
                    old: i64 = cast(i64, load_i64(int_to_ptr(tallies), index * 8))
                    store_i64(int_to_ptr(tallies), index * 8, old + 1)
            elif kind == got_page or kind == got_offset:
                seen |= 2
            store_i8(int_to_ptr(flags), index, seen)
        cursor = cursor + 12
    return end


def _next_native_flag(flags: i64, index: i64, count: i64) -> i64:
    while index < count:
        if cast(i64, load_i8(int_to_ptr(flags), index)) != 0:
            return index
        index = index + 1
    return count


def _classify_native_rows(rows: bytes, names, imports, relocated, code, branches,
                          symbols=None, counts=None, sym_section="n_sect") -> None:
    """Scan complete compact rows directly without constructing row indices.

    Many rows name one symbol, so the scan only marks symbols; each marked
    name then enters the sets once.
    """
    if not rows:
        return
    count: int = len(names)
    flags = calloc(count + 1, 1)
    if ptr_is_null(flags):
        raise MemoryError("relocation symbol flags allocation failed")
    tallies = null()
    try:
        if counts is not None:
            tallies = calloc(count + 1, 8)
            if ptr_is_null(tallies):
                raise MemoryError("branch count allocation failed")
        base: int = abi_constant("object.bytes.data_offset")
        end: i64 = i64(base + len(rows))
        flags_word: i64 = i64(ptr_to_int(flags))
        total: i64 = i64(count)
        stopped: i64 = _mark_native_row_symbols(
            rows, i64(base), end, flags_word, total,
            i64(spec.ARM64_RELOC_BRANCH26), i64(spec.ARM64_RELOC_GOT_LOAD_PAGE21),
            i64(spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12), i64(ptr_to_int(tallies)),
        )
        if stopped != end:
            raise LinkError("relocation names a symbol outside the merged object")
        index: i64 = _next_native_flag(flags_word, 0, total)
        while index < total:
            name = names[index]
            seen = load_i8(flags, index)
            if name in imports:
                relocated.add(name)
                if seen & 2:
                    code.add(name)
            if seen & 4:
                branches.add(name)
                if counts is not None:
                    counts[symbols[index][sym_section]] += load_i64(tallies, index * 8)
            index = _next_native_flag(flags_word, index + 1, total)
    finally:
        if not ptr_is_null(tallies):
            free(tallies)
        free(flags)


def _in_address_order(items, section_order, sym_addr, sym_section="n_sect") -> list:
    """Sort ``(name, symbol)`` items by address, then name.

    A merge lists each section's symbols by offset, so taking the sections in
    address order usually needs only a check, not a key call per symbol.
    """
    by_section = {index: [] for index in section_order}
    for item in items:
        by_section[item[1][sym_section]].append(item)
    result = []
    for index in section_order:
        result.extend(by_section[index])
    previous: int = -1
    previous_name = ""
    for item in result:
        name = item[0]
        address: int = sym_addr[name]
        if address < previous or (address == previous and name < previous_name):
            return sorted(result, key=lambda kv: (sym_addr[kv[0]], kv[0]))
        previous = address
        previous_name = name
    return result


def _defined_nlist_rows(ordered, string_offsets, section_addr, section_numbers, sym_addr,
                        sym_type="n_type", sym_section="n_sect") -> bytes:
    """The symbol table rows of the image's definitions, in ``ordered`` order."""
    external_bit = spec.N_EXT
    private_bit = spec.N_PEXT
    defined_type = spec.N_SECT
    visibility = external_bit | private_bit
    numbers = {
        index: section_numbers[id(mapping[0])] for index, mapping in section_addr.items()
    }
    if not _NATIVE_PATCH_WORDS or sys.byteorder != "little":
        pack = spec.NLIST_64_STRUCT.pack
        return b"".join([
            pack(string_offsets[name], defined_type | (sym[sym_type] & visibility),
                 numbers[sym[sym_section]], 0, sym_addr[name])
            for name, sym in ordered
        ])
    size: int = len(ordered) * 16
    table = malloc(size + 1)
    if ptr_is_null(table):
        raise MemoryError("symbol table allocation failed")
    try:
        at: int = 0
        for name, sym in ordered:
            string_offset: int = string_offsets[name]
            if string_offset > 0xFFFFFFFF:
                raise LinkError("symbol string offset exceeds 32 bits")
            number: int = numbers[sym[sym_section]]
            if number > 0xFF:
                raise LinkError("symbol section number exceeds 8 bits")
            # n_strx, then n_type, n_sect and a zero n_desc, then n_value.
            store_i32(table, at, string_offset)
            store_i32(table, at + 4, defined_type | (sym[sym_type] & visibility) | (number << 8))
            store_i64(table, at + 8, sym_addr[name])
            at += 16
        result = _py_bytes_new(table, size)
        if ptr_is_null(result):
            raise MemoryError("symbol table bytes allocation failed")
        return result
    finally:
        free(table)


def _data_layout_rank(out):
    stype = out.flags & spec.SECTION_TYPE
    if stype == _S_THREAD_LOCAL_VARIABLES:
        return -1
    if stype == _S_THREAD_LOCAL_REGULAR:
        return 2
    if stype == _S_THREAD_LOCAL_ZEROFILL:
        return 3
    if stype == spec.S_ZEROFILL:
        return 4
    return 0


@dataclass(slots=True)
class _ImageLayout:
    """Where every segment of an executable lands, in the file and in memory."""

    text_sections: list
    sizeofcmds: int
    ncmds: int
    text_filesize: int
    data_const_off: int
    data_const_end: int
    data_off: int
    data_content_end: int
    data_file_end: int
    data_end: int
    debug_file_off: int
    debug_vm_off: int
    debug_size: int
    linkedit_off: int
    linkedit_vm_off: int
    # How much further from __TEXT the later segments are in memory than in
    # the file. ``linkedit_vm_off`` includes it.
    vm_gap: int = 0


def _segment_command_size(sections: int) -> int:
    return spec.SEGMENT_COMMAND_64.size + sections * spec.SECTION_64.size


def _command_space(text_count: int, pointer_count: int, data_count: int, debug_count: int, *,
                   frameworks, exports: bool) -> tuple[int, int]:
    """The size and number of an executable's load commands."""
    framework_size = 0
    for name in frameworks:
        framework_size += _align(24 + len(framework_path(name)) + 1, 8)
    size = (
        _segment_command_size(0)                          # __PAGEZERO
        + _segment_command_size(text_count)
        + _segment_command_size(pointer_count)            # __DATA_CONST
        + (_segment_command_size(data_count) if data_count else 0)
        + (_segment_command_size(debug_count) if debug_count else 0)
        + _segment_command_size(0)                        # __LINKEDIT
        + 16   # LC_DYLD_CHAINED_FIXUPS
        + spec.SYMTAB_COMMAND.size
        + spec.DYSYMTAB_COMMAND.size
        + _align(12 + len(DYLINKER) + 1, 8)               # LC_LOAD_DYLINKER
        + 24                                              # LC_UUID
        + spec.BUILD_VERSION_COMMAND.size                 # LC_BUILD_VERSION (ntools 0)
        + 24                                              # LC_MAIN
        + _align(24 + len(LIBSYSTEM) + 1, 8)              # LC_LOAD_DYLIB
        + framework_size
        + 16                                              # LC_CODE_SIGNATURE
        + (16 if exports else 0)                          # LC_DYLD_EXPORTS_TRIE
    )
    count = (
        1 + 1 + 1 + (1 if data_count else 0) + (1 if debug_count else 0) + 1  # segments
        + 1 + 1 + 1 + 1 + 1 + 1 + 1 + 1 + 1     # the nine others
        + len(frameworks)
        + (1 if exports else 0)
    )
    return size, count


def _veneer_island_count(payload: int, table: int) -> int:
    """Smallest n with payload + n * table <= n * island spacing."""
    if table == 0:
        return 0
    usable = _VENEER_ISLAND_SPAN - table
    if usable <= 0:
        raise LinkError("branch thunk table leaves no space between veneer islands")
    count = max(1, (payload + usable - 1) // usable)
    # Even without headers and padding, __LINKEDIT's symoff must fit a u32.
    if payload + count * table > 0xFFFFFFFF:
        raise LinkError("branch thunk islands exceed the Mach-O symbol table offset range")
    return count


def _branch_matrix(sections):
    """Count branch sites only for large, contiguous numbered code chunks.

    Indexed by original section ordinal. A zero target denotes an import.
    A zero source row is unused. Mach-O n_sect is one byte.
    """
    span = chunks = 0
    if len(sections) > 255:
        return []
    for sec in sections:
        if sec["segname_str"] != "__TEXT":
            continue
        name = "__text" if not chunks else "__text" + str(chunks)
        if (sec["sectname_str"] != name or not sec["flags"] & spec.S_ATTR_PURE_INSTRUCTIONS
                or not sec["size"] or sec["size"] % 4):
            return []
        chunks += 1
        span += sec["size"]
    if chunks < 3 or span < _BRANCH_REACH:
        return []
    width = len(sections) + 1
    return [[0] * width for _ in range(width)]


def _cross_chunk_branches(sections, matrix):
    if not matrix:
        return []
    names = ["__stubs"] + [
        s["sectname_str"] if s["segname_str"] == "__TEXT" else "" for s in sections
    ]
    edges = []
    for source, row in enumerate(matrix):
        for target, count in enumerate(row):
            if count and source != target:
                if not names[source] or not names[target]:
                    return []
                edges.append((names[source], names[target], count))
    return edges


def _branch_bounds(placed, edges, reach):
    """Lower and upper bounds on sites needing an island.

    Use the entire extent of both sections, including their end points.
    BRANCH26 takes a signed aligned displacement in [-reach, reach).
    The validated branch relocations have no address addend.
    """
    bounds = {s.sectname: (s.addr, s.addr + len(s.data)) for s in placed}
    lower = upper = 0
    for origin, target, count in edges:
        start, end = bounds[origin]
        first, last = bounds[target]
        if end + reach <= first or last + reach < start:
            lower += count
        if start + reach <= last or first + reach < end:
            upper += count
    return lower, upper


def _center_shared_chunk(code, edges):
    incoming = {}
    for _source, target, count in edges:
        incoming[target] = incoming.get(target, 0) + count
    # Keep the original __text anchor. Only numbered chunks can move.
    weight = 0
    shared = None
    for chunk in code[1:]:
        count = incoming.get(chunk.sectname, 0)
        if count > weight:
            weight = count
            shared = chunk
    if shared is None:
        return code
    others = [s for s in code if s is not shared]
    remaining = sum(len(s.data) for s in others)
    best = remaining
    index = 0
    prefix = 0
    for i, chunk in enumerate(others):
        prefix += len(chunk.data)
        distance = abs(2 * prefix - remaining)
        if distance < best:
            best = distance
            index = i + 1
    if not index or code[index] is shared:
        return code
    return others[:index] + [shared] + others[index:]


def _islands_cover(placed, reach):
    """Every site must reach every slot in at least one nearby island."""
    if not placed or placed[0].sectname != "__veneers":
        return False
    through = placed[0].addr
    for section in placed:
        if section.sectname == "__veneers":
            # Until this island's last slot is in positive reach, rely
            # on the preceding island. Its first slot sets the far edge.
            last_slot = section.addr + len(section.data) - _VENEER_SIZE
            if last_slot >= through + reach:
                return False
            through = section.addr + reach
    return placed[-1].addr + len(placed[-1].data) <= through


def _place_reachable_text(code, stubs, islands, start, edges):
    original, end = _place_text(code, stubs, islands, start)
    if not edges:
        return original, end
    minimum, _ = _branch_bounds(original, edges, _BRANCH_REACH)
    if not minimum:
        return original, end
    candidate = _center_shared_chunk(code, edges)
    if candidate is code:
        return original, end
    placed, stop = _place_text(candidate, stubs, islands, start)
    _, maximum = _branch_bounds(placed, edges, _BRANCH_REACH)
    if stop == end and maximum < minimum and _islands_cover(placed, _BRANCH_REACH):
        return placed, stop
    # The same output records hold file offsets and virtual addresses.
    # Restore both if any uncertainty prevented selecting the new order.
    return _place_text(code, stubs, islands, start)


def _place_text(text_out, stubs, veneer_islands, cursor):
    # Island 0 leads __TEXT; the rest are inserted once the bytes since the
    # previous island reach the span, so no point is further than one span
    # from an island.
    text_sections: list[_Out] = []
    _remaining_islands = list(veneer_islands)
    if _remaining_islands:
        text_sections.append(_remaining_islands.pop(0))
    _since_island = 0
    for _out in list(text_out) + ([stubs] if len(stubs.data) else []):
        if _remaining_islands and _since_island >= _VENEER_ISLAND_SPAN:
            text_sections.append(_remaining_islands.pop(0))
            _since_island = 0
        text_sections.append(_out)
        _since_island += len(_out.data)
    text_sections.extend(_remaining_islands)
    for out in text_sections:
        cursor = _align(cursor, 1 << out.align_log2)
        out.fileoff = cursor
        out.addr = TEXT_BASE + cursor
        cursor += len(out.data)
    return text_sections, cursor


def _layout_image(text_out, data_out, debug_out, stubs, got, veneer_islands,
                  *, frameworks, exports: bool, branches=()) -> _ImageLayout:
    """Assign each output section its file offset and address."""
    code_imports = len(stubs.data) > 0
    veneer_island_count = len(veneer_islands)
    # Load-command size is needed before addresses; compute it by counting.
    sizeofcmds, ncmds = _command_space(
        len(text_out) + (1 if code_imports else 0) + veneer_island_count,
        1 if code_imports else 0, len(data_out), len(debug_out),
        frameworks=frameworks, exports=exports,
    )

    cursor = spec.MACH_HEADER_64.size + sizeofcmds
    text_sections, cursor = _place_reachable_text(
        text_out, stubs, veneer_islands, cursor, branches,
    )
    text_filesize = _align(cursor, PAGE)
    # AArch64 b/bl reach is +-128 MiB.  A single thunk island can only serve
    # call sites within that of itself, so once __text passes the reach the
    # link fails late, deep in the relocation pass, with only "worst |delta|"
    # to reverse-engineer the span from.  Report the span and its margin here
    # -- before any of that work -- so a build that cannot fit says so up
    # front instead of after the whole codegen phase.
    _text_span = cursor - (spec.MACH_HEADER_64.size + sizeofcmds)
    _reach = _BRANCH_REACH
    _margin = _reach - _text_span
    if _text_span_report_wanted(os.environ.get("PCC_LINK_REPORT_TEXT_SPAN"), _margin):
        sys.stderr.write(
            "pcc link: __text span "
            + str(_text_span)
            + " bytes ("
            + ("%.1f" % (_text_span / (1 << 20)))
            + " MiB), branch reach "
            + ("%.0f" % (_reach / (1 << 20)))
            + " MiB, margin "
            + ("%+.1f" % (_margin / (1 << 20)))
            + " MiB"
            + ", "
            + str(veneer_island_count)
            + (" island" if veneer_island_count == 1 else " islands")
            + (
                ""
                if _margin >= 0
                else " (span exceeds the reach, so the islands carry it)"
            )
            + "\n"
        )

    data_const_off = text_filesize
    if code_imports:
        got.fileoff = data_const_off
        got.addr = TEXT_BASE + data_const_off
    data_const_end = _align(data_const_off + len(got.data), PAGE)

    data_off = data_const_end
    file_cursor = data_off
    vm_cursor = data_off
    data_content_end = data_off
    # Descriptor offsets align within a template starting at zero. Align its
    # actual base to every template section's requirement so later absolute
    # alignment has exactly the same padding, even after descriptor reordering.
    tls_alignment = 1
    for out in data_out:
        if (out.flags & spec.SECTION_TYPE) in (
            _S_THREAD_LOCAL_REGULAR, _S_THREAD_LOCAL_ZEROFILL,
        ):
            tls_alignment = max(tls_alignment, 1 << out.align_log2)
    tls_started = False
    for out in data_out:
        alignment = 1 << out.align_log2
        if not tls_started and (out.flags & spec.SECTION_TYPE) in (
            _S_THREAD_LOCAL_REGULAR, _S_THREAD_LOCAL_ZEROFILL,
        ):
            alignment = max(alignment, tls_alignment)
            tls_started = True
        if out.zerofill_size:
            vm_cursor = _align(vm_cursor, alignment)
            out.addr = TEXT_BASE + vm_cursor
            out.fileoff = 0
            vm_cursor += out.zerofill_size
        else:
            file_cursor = _align(file_cursor, alignment)
            vm_cursor = file_cursor
            out.fileoff = file_cursor
            out.addr = TEXT_BASE + file_cursor
            file_cursor += len(out.data)
            vm_cursor = file_cursor
            data_content_end = file_cursor
    data_file_end = _align(data_content_end, PAGE) if data_out else data_const_end
    data_end = _align(vm_cursor, PAGE) if data_out else data_const_end

    # Zerofill extends __DATA only in VM space.  __LINKEDIT follows the
    # __DATA VM end (below) but reuses the compact file offset immediately
    # after __DATA's file-backed bytes.  Darwin requires the file and VM
    # offsets to be page-congruent, not equal; both ends are PAGE-aligned.
    # Binding the file offset to data_end would materialize the entire BSS as
    # zero padding and make executable size grow with virtual-only storage.
    # Debug data is a read-only, non-executable segment. Code addresses in
    # its DWARF are image addresses interpreted/slid by the debugger, not
    # runtime pointers for dyld's chained-fixup walker.
    debug_file_off, debug_vm_off, debug_size = data_file_end, data_end, 0
    if debug_out:
        debug_alignment = max(PAGE, max(1 << out.align_log2 for out in debug_out))
        debug_file_off = _align(data_file_end, debug_alignment)
        debug_vm_off = _align(data_end, debug_alignment)
        debug_cursor = 0
        for out in debug_out:
            debug_cursor = _align(debug_cursor, 1 << out.align_log2)
            out.fileoff = debug_file_off + debug_cursor
            out.addr = TEXT_BASE + debug_vm_off + debug_cursor
            debug_cursor += len(out.data)
        debug_size = _align(debug_cursor, PAGE)
    linkedit_off = debug_file_off + debug_size
    linkedit_vm_off = debug_vm_off + debug_size

    return _ImageLayout(
        text_sections, sizeofcmds, ncmds, text_filesize, data_const_off, data_const_end,
        data_off, data_content_end, data_file_end, data_end,
        debug_file_off, debug_vm_off, debug_size, linkedit_off, linkedit_vm_off,
    )


def _image_header(layout, got, data_out, debug_out, *, fixups, fixups_off: int, nlists,
                  symtab_off: int, strtab, strtab_off: int, exports, exports_off: int,
                  n_local: int, n_extdef: int, n_imports: int, entry_offset: int, minos,
                  frameworks, sig_off: int, sig_size: int, thread_locals: bool,
                  target_triple: str = "") -> bytes:
    """The Mach-O header and load commands of a laid-out executable."""
    n_defined = n_local + n_extdef
    linkedit_size = sig_off + sig_size - layout.linkedit_off
    # --- load commands -----------------------------------------------------
    def segment(name, vmaddr, vmsize, fileoff, filesize, maxp, initp, secs,
                flags=0):
        body = spec.SEGMENT_COMMAND_64.pack({
            "cmd": spec.LC_SEGMENT_64,
            "cmdsize": _segment_command_size(len(secs)),
            "segname": name.encode().ljust(16, b"\0"),
            "vmaddr": vmaddr, "vmsize": vmsize,
            "fileoff": fileoff, "filesize": filesize,
            "maxprot": maxp, "initprot": initp,
            "nsects": len(secs), "flags": flags,
        })
        for out in secs:
            body += spec.SECTION_64.pack({
                "sectname": out.sectname.encode().ljust(16, b"\0"),
                "segname": out.segname.encode().ljust(16, b"\0"),
                "addr": out.addr, "size": out.vm_size,
                "offset": 0 if out.zerofill_size else out.fileoff,
                "align": out.align_log2,
                "reloff": 0, "nreloc": 0, "flags": out.flags,
                "reserved1": out.reserved1, "reserved2": out.reserved2,
                "reserved3": 0,
            })
        return body

    RX = spec.VM_PROT_READ | spec.VM_PROT_EXECUTE
    RW = spec.VM_PROT_READ | spec.VM_PROT_WRITE
    cmds = bytearray()
    cmds += segment("__PAGEZERO", 0, PAGEZERO_SIZE, 0, 0, 0, 0, [])
    cmds += segment("__TEXT", TEXT_BASE, layout.text_filesize, 0, layout.text_filesize,
                    RX, RX, layout.text_sections)
    cmds += segment("__DATA_CONST", TEXT_BASE + layout.vm_gap + layout.data_const_off,
                    layout.data_const_end - layout.data_const_off, layout.data_const_off,
                    layout.data_const_end - layout.data_const_off, RW, RW,
                    [got] if got is not None else [], flags=SG_READ_ONLY)
    if data_out:
        # The file payload ends at the last file-backed section (data_content_end),
        # NOT the page-aligned data_file_end: the alignment padding between them
        # overlaps the __bss/__common globals, and backing those addresses with
        # file bytes instead of zero-fill made them read garbage at startup
        # (SIGBUS in run_compiled_module_init on the self-hosted pcc1).  The
        # dyld zero-fills everything beyond the file payload inside vmsize.
        cmds += segment("__DATA", TEXT_BASE + layout.vm_gap + layout.data_off,
                        layout.data_end - layout.data_off,
                        layout.data_off, layout.data_content_end - layout.data_off,
                        RW, RW, data_out)
    if debug_out:
        cmds += segment("__DWARF", TEXT_BASE + layout.debug_vm_off, layout.debug_size,
                        layout.debug_file_off, layout.debug_size,
                        spec.VM_PROT_READ, spec.VM_PROT_READ, debug_out)
    cmds += segment("__LINKEDIT", TEXT_BASE + layout.linkedit_vm_off,
                    _align(linkedit_size, PAGE), layout.linkedit_off, linkedit_size,
                    spec.VM_PROT_READ, spec.VM_PROT_READ, [])
    cmds += struct.pack("<IIII", spec.LC_DYLD_CHAINED_FIXUPS, 16,
                        fixups_off, len(fixups))
    cmds += spec.SYMTAB_COMMAND.pack({
        "cmd": spec.LC_SYMTAB, "cmdsize": spec.SYMTAB_COMMAND.size,
        "symoff": symtab_off, "nsyms": n_defined + n_imports,
        "stroff": strtab_off, "strsize": len(strtab),
    })
    cmds += spec.DYSYMTAB_COMMAND.pack({
        "cmd": spec.LC_DYSYMTAB, "cmdsize": spec.DYSYMTAB_COMMAND.size,
        "ilocalsym": 0, "nlocalsym": n_local,
        "iextdefsym": n_local, "nextdefsym": n_extdef,
        "iundefsym": n_defined, "nundefsym": n_imports,
        "tocoff": 0, "ntoc": 0, "modtaboff": 0, "nmodtab": 0,
        "extrefsymoff": 0, "nextrefsyms": 0,
        "indirectsymoff": 0, "nindirectsyms": 0,
        "extreloff": 0, "nextrel": 0, "locreloff": 0, "nlocrel": 0,
    })
    dl_size = _align(12 + len(DYLINKER) + 1, 8)
    cmds += struct.pack("<III", spec.LC_LOAD_DYLINKER, dl_size, 12)
    cmds += DYLINKER.ljust(dl_size - 12, b"\0")
    uuid_at = len(cmds) + 8
    cmds += struct.pack("<II", spec.LC_UUID, 24) + bytes(16)
    from .macho_obj import _build_version
    platform, minimum = _build_version(target_triple, minos)
    cmds += spec.BUILD_VERSION_COMMAND.pack({
        "cmd": spec.LC_BUILD_VERSION,
        "cmdsize": spec.BUILD_VERSION_COMMAND.size,
        "platform": platform,
        "minos": minimum,
        "sdk": 0, "ntools": 0,
    })
    cmds += struct.pack("<IIQQ", spec.LC_MAIN, 24,
                        entry_offset, 0)
    dylib_size = _align(24 + len(LIBSYSTEM) + 1, 8)
    cmds += struct.pack("<IIIIII", spec.LC_LOAD_DYLIB, dylib_size, 24,
                        0, 0x10000, 0x10000)
    cmds += LIBSYSTEM.ljust(dylib_size - 24, b"\0")
    for name in frameworks:
        path = framework_path(name)
        framework_size = _align(24 + len(path) + 1, 8)
        cmds += struct.pack("<IIIIII", spec.LC_LOAD_DYLIB, framework_size, 24,
                            0, 0x10000, 0x10000)
        cmds += path.ljust(framework_size - 24, b"\0")
    if exports:
        cmds += struct.pack("<IIII", spec.LC_DYLD_EXPORTS_TRIE, 16,
                            exports_off, len(exports))
    cmds += struct.pack("<IIII", spec.LC_CODE_SIGNATURE, 16, sig_off, sig_size)

    if len(cmds) != layout.sizeofcmds:
        raise LinkError(
            f"load-command size mismatch: predicted {layout.sizeofcmds}, built {len(cmds)}"
        )
    cmds[uuid_at:uuid_at + 16] = _image_uuid(cmds, fixups, nlists, strtab, exports)

    # MH_HAS_TLV_DESCRIPTORS (0x800000): dyld only processes thread-local
    # descriptors — replacing each thunk with tlv_get_addr and allocating the
    # pthread key — when this flag is set. Without it a __thread_vars section
    # is inert and the first TLV access calls the raw __tlv_bootstrap thunk,
    # which aborts.
    mh_flags = 0x00200085
    if thread_locals:
        mh_flags |= 0x00800000
    header = spec.MACH_HEADER_64.pack({
        "magic": spec.MH_MAGIC_64, "cputype": spec.CPU_TYPE_ARM64,
        "cpusubtype": spec.CPU_SUBTYPE_ARM64_ALL, "filetype": spec.MH_EXECUTE,
        "ncmds": layout.ncmds, "sizeofcmds": layout.sizeofcmds,
        "flags": mh_flags, "reserved": 0,
    })
    return header + bytes(cmds)


def _chained_fixups(seg_infos, seg_count: int, imports, provider_ordinals, weak_imports) -> bytes:
    """LC_DYLD_CHAINED_FIXUPS: the segments' chain starts and the import table."""
    sym_blob = bytearray(b"\0")
    import_entries = []
    for name in imports:
        if len(sym_blob) >= (1 << 23):
            raise LinkError("chained-import symbol string offset exceeds 23 bits")
        import_entries.append(
            provider_ordinals.get(name, 1)
            | ((1 if name in weak_imports else 0) << 8) | (len(sym_blob) << 9)
        )
        sym_blob += name.encode() + b"\0"
    while len(sym_blob) % 8:
        sym_blob += b"\0"

    starts_off = 32
    # seg_count word + per-segment offset table, then the seg_info blobs.
    offsets = [0] * seg_count
    cursor = 4 + seg_count * 4
    for seg_index in sorted(seg_infos):
        offsets[seg_index] = cursor
        cursor += len(seg_infos[seg_index])
    starts = bytearray(struct.pack("<I", seg_count))
    for i in range(seg_count):
        starts += struct.pack("<I", offsets[i])
    for seg_index in sorted(seg_infos):
        starts += seg_infos[seg_index]
    while len(starts) % 8:
        starts += b"\0"
    imports_off = starts_off + len(starts)
    imports_blob = struct.pack("<%dI" % len(import_entries), *import_entries)
    while len(imports_blob) % 8:
        imports_blob += b"\0"
    syms_off = imports_off + len(imports_blob)
    return struct.pack(
        "<7I", 0, starts_off, imports_off, syms_off,
        len(import_entries), CHAINED_IMPORT, 0,
    ) + b"\0" * (starts_off - 28) + bytes(starts) + imports_blob + bytes(sym_blob)


def _data_section_bounds(segment, section):
    """ld64 boundary symbols for a regular user data section."""
    if not is_user_data_section(segment, section):
        return ()
    suffix = segment + "$" + section
    return ("section$start$" + suffix, "section$end$" + suffix)


def _layout_symbol(positional, name, kind, section, address):
    """Use the input symbol layout for definitions owned by the linker."""
    if positional:
        return name, kind, section, 0, address
    return {"name": name, "n_type": kind, "n_sect": section, "n_desc": 0, "n_value": address}


def _prepare_executable_image(
    merged: NativeObject,
    *,
    entry: str = "_main",
    minos: tuple[int, int] = (12, 0),
    identifier: bytes = b"pcc-linked",
    link_receipt=None,
    compact_budget=None,
    _consume_source=False,
    _owned_output=None,
    export_symbols=(),
    host_import_symbols=(),
    framework_symbols=None,
    target_triple: str = "",
):
    """Resolve addresses into immutable output regions, without allocating an image."""

    export_symbols = _validated_symbol_inventory(export_symbols, "export symbols")
    host_import_symbols = _validated_symbol_inventory(host_import_symbols, "host import symbols")
    framework_symbols = framework_symbols or {}
    framework_imports = set(_validated_symbol_inventory(tuple(sorted(framework_symbols)), "framework imports"))
    if ((export_symbols or host_import_symbols or framework_symbols) and _owned_output is not None
            or (host_import_symbols or framework_symbols) and compact_budget is not None):
        raise LinkError("explicit Mach-O symbol inventories do not support compact output")
    host_imports = set(host_import_symbols)
    frameworks = tuple(sorted(set(framework_symbols.values())))
    for name in frameworks:
        framework_path(name)
    if framework_imports and host_imports.intersection(framework_imports):
        raise LinkError("conflicting Mach-O import providers")

    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if isinstance(merged, OwnedMergedSourceView):
            if getattr(merged, "_host_row_store", None) is not None and _owned_output is None:
                from .macho_host_prepare import close_staged_source_rows
                close_staged_source_rows(merged)
                raise LinkError("staged relocation rows require owned output")

    minos = _validate_minos(minos)
    if not isinstance(merged, (NativeObject, OwnedMergedSourceView)):
        raise LinkError("prepared executable input must be a NativeObject")
    source_raw_bytes = 0
    if compact_budget is not None:
        source_raw_bytes = _compact_source_raw_bytes(merged)
        if export_symbols:
            _check_compact_export_peak(compact_budget, export_symbols, source_raw_bytes,
                                       "Mach-O export inventory")
    # The owned source view already implements the linker-facing interface.
    # Keep the two concrete routes explicit for native codegen: a union-typed
    # method call can otherwise bind NativeObject.link_view to the source view.
    source_view = isinstance(merged, OwnedMergedSourceView)
    if source_view:
        obj = merged
    else:
        obj = merged.link_view()
        del merged

    # Read the private rows in place. An exposed view uses its original
    # dictionaries, including any changes the caller made before the link.
    positional = source_view and obj._positional_symbols
    if source_view:
        sections = OwnedMergedSourceView.sections(obj)
        symbols = obj._symbols if positional else OwnedMergedSourceView.symbols(obj)
    else:
        sections = obj.sections()
        symbols = obj.symbols()
    if positional:
        sym_name, sym_type, sym_section, sym_desc, sym_value = 0, 1, 2, 3, 4
    else:
        sym_name, sym_type, sym_section, sym_desc, sym_value = "name", "n_type", "n_sect", "n_desc", "n_value"
    # Module constants cost an attribute lookup each: read them once for the
    # walks over every symbol.
    type_mask = spec.N_TYPE
    section_type = spec.N_SECT
    external_bit = spec.N_EXT
    defined = {}
    undefined = []
    for symbol in symbols:
        kind = symbol[sym_type] & type_mask
        if kind == section_type:
            defined[symbol[sym_name]] = symbol
        elif kind == spec.N_UNDF:
            undefined.append(symbol)
    imports = {symbol[sym_name] for symbol in undefined}
    weak_imports = {
        symbol[sym_name] for symbol in undefined if symbol[sym_desc] & spec.N_WEAK_REF
    }
    # The linker owns the stack-map table's start symbol: the GC runtime
    # references it weakly, and an executable defines it exactly when it has a
    # table (an input stack-map section may not define symbols).
    table_symbol = "_" + PRECISE_STACKMAP_TABLE_SYMBOL
    if table_symbol in defined:
        raise LinkError(f"input defines the linker-owned symbol {table_symbol!r}")
    for index, section in enumerate(sections, start=1):
        if (section["segname_str"], section["sectname_str"]) == ("__DATA", "__pcc_stackmaps"):
            defined[table_symbol] = _layout_symbol(
                positional, table_symbol, spec.N_SECT | spec.N_EXT, index, section["addr"],
            )
            imports.discard(table_symbol)
            weak_imports.discard(table_symbol)
        # Bind only after the last merge. An intermediate object may acquire
        # more contributions, and the end address is one past the payload.
        for edge, name in enumerate(_data_section_bounds(section["segname_str"], section["sectname_str"])):
            if name in imports:
                defined[name] = _layout_symbol(
                    positional, name, spec.N_SECT, index,
                    section["addr"] + (section["size"] if edge else 0),
                )
                imports.remove(name)
                weak_imports.discard(name)
    imports = sorted(imports)
    collisions = [name for name in host_import_symbols if name in defined]
    if collisions:
        raise LinkError("shared image defines host-provider symbols: " + ", ".join(collisions))
    for name in export_symbols:
        symbol = defined.get(name)
        if symbol is None:
            raise LinkError("requested Mach-O export is not defined: " + name)
        if symbol[sym_desc] & spec.N_WEAK_DEF:
            raise LinkError("exporting weak definitions requires unsupported dynamic coalescing")
        if not symbol[sym_type] & spec.N_EXT or symbol[sym_type] & spec.N_PEXT:
            raise LinkError("requested Mach-O export is not public: " + name)
    if entry == "_main" and RUNTIME_MAIN_ENTRY in defined:
        entry = RUNTIME_MAIN_ENTRY
    if entry not in defined:
        raise LinkError(f"entry symbol {entry!r} is not defined by the inputs")
    entry_symbol = defined[entry]
    entry_section_index = entry_symbol[sym_section]
    if not 1 <= entry_section_index <= len(sections):
        raise LinkError(
            f"entry symbol {entry!r} names section {entry_section_index}"
        )
    entry_section = sections[entry_section_index - 1]
    if (
        entry_section["segname_str"] != "__TEXT"
        or not (entry_section["flags"] & spec.S_ATTR_PURE_INSTRUCTIONS)
    ):
        raise LinkError(
            f"entry symbol {entry!r} must be in an executable __TEXT section"
        )

    for symbol in symbols:
        name = symbol[sym_name]
        if not name or not name.isascii() or "\0" in name:
            raise LinkError(f"symbol name {name!r} is not a valid dyld name")

    # Classify imports by how they are referenced. An import reached by a
    # BRANCH26 (a call) needs a stub + GOT slot; an import reached only by a
    # data pointer (UNSIGNED) — e.g. a TLV descriptor's __tlv_bootstrap thunk
    # — needs neither, just an ordinal and a chained-fixup bind at the data
    # location. GOT_LOAD of an import also needs a GOT slot.
    code_imports_set: set[str] = set()
    relocated_imports: set[str] = set()
    branch_targets_set: set[str] = set()
    names_all = [s[sym_name] for s in symbols]
    imports_set = set(imports)
    patch_data_offset = abi_constant("object.bytes.data_offset") if _NATIVE_PATCH_WORDS else 0
    branch_kind = spec.ARM64_RELOC_BRANCH26
    got_page = spec.ARM64_RELOC_GOT_LOAD_PAGE21
    got_offset = spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12
    branch_matrix = _branch_matrix(sections)
    for ordinal, sec in enumerate(sections, start=1):
        counts = branch_matrix[ordinal] if branch_matrix else None
        rows = relocations = row_window = row_error = None
        try:
            if source_view:
                import sys as execution_runtime
                if execution_runtime.implementation.name == "cpython":
                    if _owned_output is not None:
                        row_window = _owned_output.row_window(obj, sec)
                        if row_window is not None:
                            try:
                                rows = row_window.__enter__()
                            except BaseException:
                                row_window = None
                                raise
                            relocations = OwnedMergedSourceView._section_relocation_index_list(
                                obj, rows, ordered=False,
                            )
                if relocations is None:
                    rows = OwnedMergedSourceView.compact_relocation_rows(obj, sec)
                    count = len(rows) // 12
                    _validate_final_link_relocation_count(count)
                    if _NATIVE_PATCH_WORDS and type(rows) is bytes:
                        _classify_native_rows(
                            rows, names_all, imports_set, relocated_imports,
                            code_imports_set, branch_targets_set, symbols, counts, sym_section,
                        )
                        continue
                    relocations = range(count)
            else:
                relocations = obj.iter_relocations(sec, ordered=False)
            for r in relocations:
                if source_view:
                    start = r * 12  # _COMPACT_RELOCATION: <IIBBBB
                    if _NATIVE_PATCH_WORDS:
                        cursor = patch_data_offset + start
                        reloc_symbolnum = load_i32(rows, cursor + 4) & 0xFFFFFFFF
                        reloc_extern = load_i8(rows, cursor + 10) & 0xFF
                        reloc_type = load_i8(rows, cursor + 11) & 0xFF
                    else:
                        (
                            _address, reloc_symbolnum, _pcrel, _length,
                            reloc_extern, reloc_type,
                        ) = _COMPACT_RELOCATION.unpack_from(rows, start)
                else:
                    reloc_symbolnum = r["r_symbolnum"]
                    reloc_extern = r["r_extern"]
                    reloc_type = r["r_type"]
                if not reloc_extern:
                    continue
                nm = names_all[reloc_symbolnum]
                if nm in imports_set:
                    relocated_imports.add(nm)
                    if reloc_type == branch_kind or reloc_type == got_page or reloc_type == got_offset:
                        code_imports_set.add(nm)
                if reloc_type == branch_kind:
                    # Every call target is a candidate for a range-extension
                    # thunk; which ones need one is only known once addresses
                    # exist, and sizing the island from the candidates avoids a
                    # second layout pass (an unused slot is 12 zero bytes).
                    branch_targets_set.add(nm)
                    if counts is not None:
                        counts[symbols[reloc_symbolnum][sym_section]] += 1
        except BaseException:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if row_window is not None:
                    row_error = execution_runtime.exc_info()
            raise
        finally:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if row_window is not None:
                    try:
                        if relocations is not None:
                            relocations = None  # an index list holds nothing to release
                    except BaseException:
                        if row_error is None:
                            row_error = execution_runtime.exc_info()
                            raise
                    finally:
                        rows = relocations = None
                        try:
                            if row_error is None:
                                row_window.__exit__(None, None, None)
                            else:
                                row_window.__exit__(*row_error)
                        finally:
                            row_window = row_error = None
    cross_chunk = _cross_chunk_branches(sections, branch_matrix)
    branch_matrix = counts = None
    branch_targets = sorted(branch_targets_set)
    veneer_index = {name: i for i, name in enumerate(branch_targets)}
    unreferenced_imports = sorted(set(imports) - relocated_imports)
    if unreferenced_imports:
        raise LinkError(
            "undefined symbol(s) have no relocation naming an import: "
            + ", ".join(repr(name) for name in unreferenced_imports)
        )
    _validate_import_names(imports, weak_imports, host_imports | framework_imports)
    # Keep the two-level namespace consistent between nlist and the
    # chained import records. Ordinals follow LC_LOAD_DYLIB order.
    provider_ordinals = {name: spec.EXECUTABLE_ORDINAL for name in host_imports}
    for name in sorted(framework_symbols):
        if name not in imports_set:
            raise LinkError("framework symbol is not imported: " + name)
        provider_ordinals[name] = 2 + frameworks.index(framework_symbols[name])
    code_imports = [n for n in imports if n in code_imports_set]

    # Thread block: __thread_data then __thread_bss, concatenated with each
    # section's alignment. A symbol defined in those sections gets its offset
    # within that block, which is what a TLV descriptor's third field holds.
    thread_block_offset: dict[str, int] = {}
    thread_bases = {}
    _tblk = 0
    for index, sec in enumerate(sections, start=1):
        stype = sec["flags"] & spec.SECTION_TYPE
        if stype in (_S_THREAD_LOCAL_REGULAR, _S_THREAD_LOCAL_ZEROFILL):
            _tblk = _align(_tblk, 1 << sec["align"])
            thread_bases[index] = _tblk - sec["addr"]
            _tblk += sec["size"]
    if thread_bases:
        for sym in symbols:
            if (sym[sym_type] & type_mask) == section_type:
                bias = thread_bases.get(sym[sym_section])
                if bias is not None:
                    thread_block_offset[sym[sym_name]] = bias + sym[sym_value]

    # --- section layout ----------------------------------------------------
    text_out: list[_Out] = []
    data_out: list[_Out] = []
    debug_out: list[_Out] = []
    dropped_unwind = []
    for sec in sections:
        segname = sec["segname_str"]
        sectname = sec["sectname_str"]
        # Unwind metadata is dropped at executable link, exactly as ld does:
        # ld consumes __LD,__compact_unwind (and __TEXT,__eh_frame) into a
        # synthesized __TEXT,__unwind_info. pcc does not synthesize
        # __unwind_info, so it drops the inputs instead. The only cost is
        # unwinding THROUGH these frames (C++ exceptions, backtraces), which
        # LINK-P1-MACHO-LINK-DYLD already scopes out; ordinary control flow
        # and the runtime's own py_err_occurred error model are unaffected.
        # Rows that only describe frame-pointer frames (all pcc emits) lose
        # nothing the frame chain does not keep, so their drop is quiet; a
        # personality, LSDA or __eh_frame carries exception handling, so its
        # drop is reported.
        if (segname, sectname) in _DROPPED_UNWIND_SECTIONS:
            if (segname, sectname) != ("__LD", "__compact_unwind") or (
                _unwind_rows_name_handlers(obj, sec, source_view, _owned_output)
            ):
                dropped_unwind.append(f"{segname},{sectname}")
            continue
        stype = sec["flags"] & spec.SECTION_TYPE
        is_zf = stype in (0x1, 0x12)  # S_ZEROFILL / S_THREAD_LOCAL_ZEROFILL
        # A zerofill section has no file content (sec["offset"] is 0); reading
        # obj.data[0:size] for it would splice the mach header + __text into
        # __bss and the section's globals would read instruction bytes. It
        # occupies vm space only; dyld zeroes it.
        out = None
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if _owned_output is not None:
                out = _Out(
                    segname, sectname, sec["flags"], sec["align"],
                    _owned_output.layout_data(obj, sec, is_zf),
                )
                if source_view and not is_zf:
                    source_raw_bytes -= min(source_raw_bytes, len(out.data))
        if out is None and compact_budget is not None and not is_zf:
            # Count the original buffers, mutable output accumulated so far,
            # and both a possible payload slice and its new mutable copy.
            _check_compact_copy_peak(
                compact_budget,
                source_raw_bytes
                + sum(len(part.data) for part in text_out + data_out + debug_out)
                + 2 * sec["size"],
                "Mach-O mutable section output",
            )
        if out is None and source_view:
            # The owned view is single-use: retire each source payload once
            # it is copied, so the image is not held twice at its peak.
            payload = OwnedMergedSourceView.take_section_data(obj, sec)
        elif out is None:
            payload = obj.section_data(sec)
        if out is None:
            out = _Out(
                segname, sectname, sec["flags"], sec["align"],
                bytearray() if is_zf
                else bytearray(payload),
            )
            if source_view and not is_zf:
                source_raw_bytes -= min(source_raw_bytes, len(payload))
        payload = None
        out.zerofill_size = sec["size"] if is_zf else 0
        if segname == "__TEXT":
            text_out.append(out)
        elif segname == "__DATA":
            data_out.append(out)
        elif segname == "__DWARF":
            if sec["flags"] != spec.S_ATTR_DEBUG or not sectname.startswith("__debug_"):
                raise LinkError("unsupported executable DWARF section flags/name")
            debug_out.append(out)
        else:
            raise LinkError(
                f"segment {segname} is outside the proven layout"
            )

    # Mach-O TLS is one compact template: file-backed __thread_data followed
    # immediately by virtual-only __thread_bss.  Input objects commonly put
    # ordinary __bss/__common before __thread_bss; preserving that order in
    # the final image makes dyld's TLS template offsets disagree with the
    # compact offsets stored in __thread_vars descriptors. Descriptors are
    # not part of the TLS template: put their fixups before potentially huge
    # ordinary DATA (including pointer-free stack-map location tails). Keep
    # TLS data followed by TLS zerofill, then ordinary zerofill. Stable sorting
    # preserves relative order within each semantic class (including multiple TLS
    # sections) remains the merged-object order used by thread_block_offset.
    data_out.sort(key=_data_layout_rank)
    if dropped_unwind:
        # Visible on stderr so a caller knows the binary has no unwind tables.
        sys.stderr.write(
            "pcc link: dropped unwind metadata (no __unwind_info synthesis): "
            + ", ".join(sorted(set(dropped_unwind))) + "\n"
        )

    # S_SYMBOL_STUBS / S_NON_LAZY_SYMBOL_POINTERS both index the indirect
    # symbol table through reserved1, and dyld kills a binary whose stub or
    # pointer section claims those types without one. Chained fixups bind the
    # GOT by walking the chain, not through the indirect table, so pcc's
    # stubs and GOT are plain sections and no indirect table is emitted.
    # (Measured: with the special types and no indirect table the process is
    # SIGKILLed with no diagnostic; as plain sections the same binary runs.)
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            _owned_output.reserve_buffers((_STUB_SIZE + 8) * len(code_imports), 2)
    stubs = _Out("__TEXT", "__stubs", spec.S_REGULAR
                 | spec.S_ATTR_PURE_INSTRUCTIONS | spec.S_ATTR_SOME_INSTRUCTIONS,
                 2, bytearray(b"\0" * (_STUB_SIZE * len(code_imports))))
    got = _Out("__DATA_CONST", "__got", spec.S_REGULAR, 3,
               bytearray(b"\0" * (8 * len(code_imports))))
    # Range-extension thunks.  AArch64 b/bl reach +-128 MiB.  A single
    # island at offset 0 only serves sites within 128 MiB of the start, which
    # __text outgrew: one island was the standing bug behind
    # "range-extension thunk itself out of range".  Islands are spread every
    # _VENEER_ISLAND_SPAN bytes instead, and every island carries the whole
    # table, so a call site always has one in reach.  Each thunk is
    # adrp + add + br x16, and adrp reaches +-4 GiB, so any island can name
    # any target in the image.
    _veneer_table_bytes = _VENEER_SIZE * len(branch_targets)

    def _make_veneer_island():
        return _Out("__TEXT", "__veneers", spec.S_REGULAR
                    | spec.S_ATTR_PURE_INSTRUCTIONS
                    | spec.S_ATTR_SOME_INSTRUCTIONS,
                    2, bytearray(b"\0" * _veneer_table_bytes))

    if branch_targets:
        _text_payload = sum(len(out.data) for out in text_out)
        if code_imports:
            _text_payload += _STUB_SIZE * len(code_imports)
        veneer_island_count = _veneer_island_count(_text_payload, _veneer_table_bytes)
    else:
        veneer_island_count = 0
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            _owned_output.reserve_buffers(
                _veneer_table_bytes * veneer_island_count,
                max(1, veneer_island_count),
            )
    veneer_islands = [_make_veneer_island() for _ in range(veneer_island_count)]
    veneers = veneer_islands[0] if veneer_islands else _make_veneer_island()

    layout = _layout_image(
        text_out, data_out, debug_out, stubs, got, veneer_islands,
        frameworks=frameworks, exports=bool(export_symbols), branches=cross_chunk,
    )
    text_sections = layout.text_sections
    text_filesize = layout.text_filesize
    data_const_off = layout.data_const_off
    data_const_end = layout.data_const_end
    data_off = layout.data_off
    data_file_end = layout.data_file_end
    debug_size = layout.debug_size
    linkedit_off = layout.linkedit_off

    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            _owned_output.reserve_pages(
                2 + (data_const_end - data_const_off + data_file_end - data_off + debug_size) // PAGE,
            )

    # --- symbol addresses --------------------------------------------------
    section_addr = {}
    output_by_key = {
        (out.segname, out.sectname): out for out in text_out + data_out + debug_out
    }
    for index, sec in enumerate(sections, start=1):
        out = output_by_key.get((sec["segname_str"], sec["sectname_str"]))
        if out is not None:
            section_addr[index] = (out, sec["addr"])
    sym_addr: dict[str, int] = {}
    dropped_symbols: set[str] = set()
    for name, sym in defined.items():
        mapping = section_addr.get(sym[sym_section])
        if mapping is None:
            # This symbol lived in a dropped unwind section. Keep it out of
            # the address map; it must also not be a relocation target (an
            # unwind label reached from live code would be a real error, not
            # dead metadata) — checked below.
            dropped_symbols.add(name)
            continue
        out, sec_addr = mapping
        sym_addr[name] = out.addr + (sym[sym_value] - sec_addr)
    stub_addr = {
        name: stubs.addr + i * _STUB_SIZE for i, name in enumerate(code_imports)
    }
    got_addr = {name: got.addr + i * 8 for i, name in enumerate(code_imports)}
    def veneer_addr_for(name: str, site: int) -> int:
        """Address of ``name``'s thunk in the island nearest ``site``."""
        offset = veneer_index[name] * _VENEER_SIZE
        best = veneer_islands[0].addr + offset
        best_delta = abs(best - site)
        for island in veneer_islands[1:]:
            candidate = island.addr + offset
            delta = abs(candidate - site)
            if delta < best_delta:
                best = candidate
                best_delta = delta
        return best

    # --- stub bodies -------------------------------------------------------
    for i, name in enumerate(code_imports):
        at = stubs.addr + i * _STUB_SIZE
        target = got_addr[name]
        adrp = _adrp_imm(0x90000010, (target >> 12) - (at >> 12))
        ldr = _ldr_uimm12(0xF9400210, target & 0xFFF, 8)
        struct.pack_into("<3I", stubs.data, i * _STUB_SIZE, adrp, ldr, 0xD61F0200)

    # --- apply relocations -------------------------------------------------
    # name -> final target address, for every thunk a branch actually needed.
    veneer_used: dict = {}
    unreachable_veneers: list = []
    import_ordinal = {name: i for i, name in enumerate(imports)}
    # Chained-fixup BIND sites outside the GOT: a TLV descriptor's thunk
    # field is an import pointer in __DATA that dyld binds. Collected here,
    # emitted into the fixups chain below.
    tlv_bind_sites: list[tuple] = []  # (_Out, offset_in_out, ordinal)
    # Ordinary data pointers to imports (``void *(*f)() = memset;``): a
    # chained BIND with the inline addend, in whichever data segment holds
    # the pointer. (_Out, offset_in_out, ordinal, addend)
    data_bind_sites: list[tuple] = []
    # In-image data pointers (UNSIGNED to a defined symbol) hold absolute
    # addresses that must follow the ASLR slide, so each needs a REBASE
    # chained fixup. (_Out, offset_in_out, target_offset_from_image_base)
    rebase_sites: list[tuple] = []
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            _owned_output.phase("relocations_begin")
    _S_TLV_VARS = 0x13
    # Read once: under pcc1 each spec.X and abi_constant(...) in the per-relocation
    # loop below was a module-dictionary lookup or call (a seventh of a link).
    reloc_addend = spec.ARM64_RELOC_ADDEND
    reloc_branch26 = spec.ARM64_RELOC_BRANCH26
    reloc_page21 = spec.ARM64_RELOC_PAGE21
    reloc_got_page21 = spec.ARM64_RELOC_GOT_LOAD_PAGE21
    reloc_pageoff12 = spec.ARM64_RELOC_PAGEOFF12
    reloc_got_pageoff12 = spec.ARM64_RELOC_GOT_LOAD_PAGEOFF12
    reloc_unsigned = spec.ARM64_RELOC_UNSIGNED
    native_targets = native_stubs = None
    if source_view and _NATIVE_PATCH_WORDS and _owned_output is None:
        native_targets = _native_address_table(names_all, sym_addr)
        native_stubs = _native_address_table(names_all, stub_addr)
    for sec_index, sec in enumerate(sections, start=1):
        mapping = section_addr.get(sec_index)
        if mapping is None:
            continue  # a dropped unwind section carries no live relocations
        out, sec_addr = mapping
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if _owned_output is not None:
                _owned_output.begin_section(obj, sec, out)
        pending_addend = 0
        text_runs = None
        rows = relocations = row_window = row_error = None
        try:
            if source_view:
                import sys as execution_runtime
                if execution_runtime.implementation.name == "cpython":
                    if _owned_output is not None:
                        row_window = _owned_output.row_window(obj, sec)
                        if row_window is not None:
                            try:
                                rows = row_window.__enter__()
                            except BaseException:
                                row_window = None
                                raise
                            relocations = OwnedMergedSourceView._section_relocation_index_list(
                                obj, rows, ordered=True,
                            )
                if relocations is None:
                    rows = OwnedMergedSourceView.compact_relocation_rows(obj, sec)
                    if type(obj) is OwnedMergedSourceView and _owned_output is None:
                        text_runs = obj._ordered_text_runs(sec, rows)
                    if text_runs is None:
                        relocations = OwnedMergedSourceView._section_relocation_index_list(
                            obj, rows, ordered=True,
                        )
                        if (native_targets is not None and out.segname == "__DATA"
                                and (sec["flags"] & spec.SECTION_TYPE) != _S_TLV_VARS
                                and _apply_native_data_pointers(
                                    rows, relocations, out, native_targets, rebase_sites)):
                            relocations = ()
                    else:
                        if native_targets is not None and _native_patch_target(rows, out.data):
                            relocations = _apply_native_text_rows(
                                rows, text_runs, out.data, out.addr, native_targets, native_stubs,
                            )
                        import sys as execution_runtime
                        if execution_runtime.implementation.name == "cpython":
                            from .macho_host_text import apply_defined_text_rows, in_run_order
                            remaining = apply_defined_text_rows(
                                rows, out.data, out.addr,
                                [sym_addr.get(name) for name in names_all],
                                _pageoff12, LinkError,
                                stubs=[stub_addr.get(name) for name in names_all],
                            )
                            if remaining is not None:
                                relocations = in_run_order(remaining, text_runs)
                        if relocations is None:
                            relocations = OwnedMergedSourceView._text_run_indices(obj, text_runs)
            else:
                relocations = obj.iter_relocations(sec, ordered=True)
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if source_view and _owned_output is not None:
                    _owned_output.reserve_order(len(rows) // 12)
            out_data = out.data
            out_addr = out.addr
            in_tlv_section = (sec["flags"] & spec.SECTION_TYPE) == _S_TLV_VARS
            for entry_r in relocations:
                if source_view:
                    start = entry_r * 12  # _COMPACT_RELOCATION: <IIBBBB
                    if _NATIVE_PATCH_WORDS:
                        cursor = patch_data_offset + start
                        reloc_address = load_i32(rows, cursor) & 0xFFFFFFFF
                        reloc_symbolnum = load_i32(rows, cursor + 4) & 0xFFFFFFFF
                        reloc_extern = load_i8(rows, cursor + 10) & 0xFF
                        reloc_type = load_i8(rows, cursor + 11) & 0xFF
                    else:
                        (
                            reloc_address, reloc_symbolnum, _pcrel, _length,
                            reloc_extern, reloc_type,
                        ) = _COMPACT_RELOCATION.unpack_from(rows, start)
                else:
                    reloc_address = entry_r["r_address"]
                    reloc_symbolnum = entry_r["r_symbolnum"]
                    reloc_extern = entry_r["r_extern"]
                    reloc_type = entry_r["r_type"]
                if reloc_type == reloc_addend:
                    pending_addend = reloc_symbolnum
                    continue
                if out.segname == "__DWARF":
                    if source_view:
                        if _NATIVE_PATCH_WORDS:
                            _pcrel = load_i8(rows, patch_data_offset + start + 8) & 0xFF
                            _length = load_i8(rows, patch_data_offset + start + 9) & 0xFF
                    else:
                        _pcrel, _length = entry_r["r_pcrel"], entry_r["r_length"]
                    if reloc_type != reloc_unsigned or _pcrel or _length != 3 or pending_addend:
                        raise LinkError("unsupported DWARF code-address relocation")
                if not reloc_extern:
                    target_index = reloc_symbolnum
                    if 1 <= target_index <= len(sections):
                        target_sec = sections[target_index - 1]
                        target_key = (
                            target_sec["segname_str"],
                            target_sec["sectname_str"],
                        )
                        if target_key in _DROPPED_UNWIND_SECTIONS:
                            raise LinkError(
                                "live section targets dropped unwind metadata "
                                f"{target_key[0]},{target_key[1]} — not safe "
                                "to drop"
                            )
                    if out.segname == "__DWARF":
                        if target_index not in section_addr:
                            raise LinkError("DWARF address targets an absent code section")
                        target_out, old_address = section_addr[target_index]
                        if not target_out.flags & spec.S_ATTR_PURE_INSTRUCTIONS:
                            raise LinkError("DWARF address relocation does not target code")
                        stored, = struct.unpack_from("<Q", out_data, reloc_address)
                        relative = stored - old_address
                        if not 0 <= relative < len(target_out.data):
                            raise LinkError("DWARF address is outside its code section")
                        _write_patch_u64(out_data, reloc_address, target_out.addr + relative)
                        continue
                    raise LinkError(
                        "section-target relocations must be normalized to a "
                        "defined symbol before executable linking"
                    )
                symbol_index = reloc_symbolnum
                if not 0 <= symbol_index < len(names_all):
                    raise LinkError(
                        f"relocation names symbol index {symbol_index}, but the "
                        f"merged object has {len(names_all)} symbols"
                    )
                name = names_all[symbol_index]
                addend, pending_addend = pending_addend, 0
                at_off = reloc_address
                at = out_addr + at_off
                rtype = reloc_type
                if name in sym_addr:
                    target = sym_addr[name] + addend
                elif name in dropped_symbols:
                    raise LinkError(
                        f"live section references {name!r}, which lives in "
                        "dropped unwind metadata — not safe to drop"
                    )
                elif name in imports_set:
                    target = None  # resolved through stub/GOT below
                else:
                    raise LinkError(f"unresolved symbol {name!r}")

                if rtype == reloc_branch26:
                    dest = stub_addr[name] if target is None else target
                    word = _read_patch_word(out_data, at_off)
                    delta = dest - at
                    if not -(1 << 27) <= delta < (1 << 27):
                        # Out of b/bl reach: branch to this symbol's thunk in the
                        # __veneers island instead, and record the real target so
                        # the thunk body can be emitted below.
                        thunk = veneer_addr_for(name, at)
                        veneer_used[name] = dest
                        delta = thunk - at
                        if not -(1 << 27) <= delta < (1 << 27):
                            import sys as execution_runtime
                            if execution_runtime.implementation.name == "cpython":
                                if _owned_output is not None:
                                    _owned_output.reserve_fixup()
                            unreachable_veneers.append((name, at, thunk, delta))
                            continue
                    _write_patch_word(out_data, at_off, _branch26(word, delta))
                elif rtype in (reloc_page21,
                               reloc_got_page21):
                    # GOT relaxation: a GOT load of a DEFINED symbol needs no GOT
                    # slot — the target is in-image, so adrp points at the
                    # symbol's own page (and the paired PAGEOFF12 rewrites the
                    # ldr into an add below). Only true imports keep a GOT slot.
                    # This is exactly what ld does, and it avoids a multi-page
                    # GOT with rebase chained-fixups whose stride/page-start math
                    # would be a silent-SIGKILL hazard.
                    if rtype == reloc_got_page21 and target is None:
                        dest = got_addr[name]
                    else:
                        dest = target
                    if dest is None:
                        raise LinkError(f"{name!r} needs a GOT slot for PAGE21")
                    word = _read_patch_word(out_data, at_off)
                    _write_patch_word(
                        out_data, at_off,
                        _adrp_imm(word, (dest >> 12) - (at >> 12)),
                    )
                elif rtype == reloc_pageoff12:
                    if target is None:
                        raise LinkError(f"{name!r} needs a GOT slot for PAGEOFF12")
                    word = _read_patch_word(out_data, at_off)
                    _write_patch_word(out_data, at_off, _pageoff12(word, target & 0xFFF))
                elif rtype == reloc_got_pageoff12:
                    if target is not None:
                        # Relax: ldr xt,[xn,#imm]  ->  add xt,xn,#imm, so the
                        # value is the symbol's address directly, not loaded
                        # from a GOT slot. `ldr (unsigned) x` is 0xF94xxxxx;
                        # `add (imm) x` is 0x91000000 with the same Rt/Rn.
                        word = _read_patch_word(out_data, at_off)
                        rt = word & 0x1F
                        rn = (word >> 5) & 0x1F
                        add = 0x91000000 | ((target & 0xFFF) << 10) | (rn << 5) | rt
                        _write_patch_word(out_data, at_off, add)
                    else:
                        word = _read_patch_word(out_data, at_off)
                        _write_patch_word(
                            out_data, at_off,
                            _ldr_uimm12(word, got_addr[name] & 0xFFF, 8),
                        )
                elif rtype == reloc_unsigned:
                    in_tlv_desc = in_tlv_section
                    if target is None:
                        if in_tlv_desc and name in import_ordinal:
                            # Descriptor thunk: a chained-fixup bind to the import
                            # (e.g. __tlv_bootstrap). Field is zeroed; dyld fills
                            # it via the chain.
                            _write_patch_u64(out_data, at_off, 0)
                            import sys as execution_runtime
                            if execution_runtime.implementation.name == "cpython":
                                if _owned_output is not None:
                                    _owned_output.reserve_fixup()
                            tlv_bind_sites.append(
                                (out, at_off, import_ordinal[name]))
                        elif (
                            name in import_ordinal
                            and out.segname in ("__DATA", "__DATA_CONST")
                        ):
                            addend = _read_patch_signed64(out_data, at_off)
                            if not 0 <= addend < (1 << 8):
                                raise LinkError(
                                    f"import {name!r} data pointer addend {addend} "
                                    "does not fit a chained bind"
                                )
                            _write_patch_u64(out_data, at_off, 0)
                            import sys as execution_runtime
                            if execution_runtime.implementation.name == "cpython":
                                if _owned_output is not None:
                                    _owned_output.reserve_fixup()
                            data_bind_sites.append(
                                (out, at_off, import_ordinal[name], addend))
                        else:
                            raise LinkError(f"import {name!r} in a data pointer")
                    elif in_tlv_desc and name in thread_block_offset:
                        # Descriptor offset field: the variable's offset within
                        # the thread block, not its vmaddr.
                        _write_patch_u64(out_data, at_off, thread_block_offset[name])
                    else:
                        inline = _read_patch_signed64(out_data, at_off)
                        absolute = target + inline
                        # Store the offset from the image base; the rebase fixup
                        # below adds the runtime base back (surviving ASLR). Only
                        # data sections carry rebases — a pointer in __TEXT would
                        # be in a read-only, non-fixup segment.
                        if out.segname == "__DWARF":
                            _write_patch_u64(out_data, at_off, absolute)
                        elif out.segname in ("__DATA", "__DATA_CONST"):
                            import sys as execution_runtime
                            if execution_runtime.implementation.name == "cpython":
                                if _owned_output is not None:
                                    _owned_output.reserve_fixup()
                            rebase_sites.append(
                                (out, at_off, absolute - TEXT_BASE))
                            _write_patch_u64(out_data, at_off, absolute - TEXT_BASE)
                        else:
                            raise LinkError(
                                f"absolute pointer relocation in "
                                f"{out.segname},{out.sectname} requires a "
                                "chained rebase in a writable data segment"
                            )
                elif rtype == spec.ARM64_RELOC_TLVP_LOAD_PAGE21:
                    # The TLV descriptor is a defined symbol in __thread_vars, so
                    # this adrp points at its own page exactly like a relaxed GOT
                    # load. (`target` is the descriptor address.)
                    if target is None:
                        raise LinkError(f"TLV descriptor {name!r} is not defined")
                    word = _read_patch_word(out_data, at_off)
                    _write_patch_word(
                        out_data, at_off,
                        _adrp_imm(word, (target >> 12) - (at >> 12)),
                    )
                elif rtype == spec.ARM64_RELOC_TLVP_LOAD_PAGEOFF12:
                    # Relax `ldr xt,[xn,#off]` to `add xt,xn,#off`: the value is
                    # the descriptor's address directly (ld does the same).
                    if target is None:
                        raise LinkError(f"TLV descriptor {name!r} is not defined")
                    word = _read_patch_word(out_data, at_off)
                    rt = word & 0x1F
                    rn = (word >> 5) & 0x1F
                    _write_patch_word(
                        out_data, at_off,
                        0x91000000 | ((target & 0xFFF) << 10) | (rn << 5) | rt,
                    )
                else:
                    raise LinkError(f"relocation type {rtype} not applied")

        except BaseException:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if row_window is not None:
                    row_error = execution_runtime.exc_info()
            raise
        finally:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if row_window is not None:
                    try:
                        if relocations is not None:
                            relocations = None  # an index list holds nothing to release
                    except BaseException:
                        if row_error is None:
                            row_error = execution_runtime.exc_info()
                            raise
                    finally:
                        rows = relocations = None
                        try:
                            if row_error is None:
                                row_window.__exit__(None, None, None)
                            else:
                                row_window.__exit__(*row_error)
                        finally:
                            row_window = row_error = None

        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if _owned_output is not None:
                _owned_output.end_section(out)

    # All addresses now live in the output sections and fixup tables. The
    # indexed view is a separate owned object and can be retired here. The
    # source view aliases the borrowed ``merged`` argument; its caller owns
    # the release after this function returns.
    if not source_view:
        del obj
    elif _consume_source and type(obj) is OwnedMergedSourceView:
        # Only the direct executable owner transfers these tables. A
        # prepared view provided by a caller retains its row inventory.
        rows = relocations = text_runs = None
        native_targets = native_stubs = None
        obj._text_runs.clear()
        obj._raw_relocations.clear()
        obj._symbol_index.clear()
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            # Every ordered iterator has exhausted and closed its integer
            # arena. Retire the final local row/generator aliases as well.
            rows = relocations = None
            _owned_output.retire_payloads(obj)
            _owned_output.retire_relocations(obj)
            _owned_output.phase("relocations_end")
            _owned_output.phase("stackmap_validate_begin")

    # The relocatable linker rebuilds stack-map tables semantically.  Check
    # the resolved table once more after native address relocations, before
    # those pointer words are encoded as dyld chained-rebase records.  This
    # ensures a corrupt/truncated table cannot reach executable publication.
    for out in data_out:
        if (out.segname, out.sectname) != ("__DATA", "__pcc_stackmaps"):
            continue
        try:
            import sys as execution_runtime
            if execution_runtime.implementation.name == "cpython":
                if _owned_output is not None:
                    _owned_output.validate(out)
                    continue
            if compact_budget is None:
                validate_stack_map_payload(
                    bytes(out.data),
                    expected_arch=ARCH_AARCH64,
                    final_image=True,
                )
            else:
                surrounding_raw_bytes = (
                    source_raw_bytes
                    + sum(len(part.data) for part in text_sections + data_out + debug_out)
                    + len(got.data)
                )
                compact_budget.check_peak(
                    surrounding_raw_bytes + len(out.data),
                    label="Mach-O final stack-map validation snapshot",
                )
                previous_retained_bytes = compact_budget.retained_bytes
                # The validator charges its new immutable snapshot once;
                # add the already-live source and mutable output buffers so
                # they share one allowance with the global ID-set/cache peak.
                compact_budget.retained_bytes = (
                    previous_retained_bytes + surrounding_raw_bytes
                )
                try:
                    validate_stack_map_payload(
                        bytes(out.data),
                        expected_arch=ARCH_AARCH64,
                        final_image=True,
                        compact_budget=compact_budget,
                    )
                finally:
                    compact_budget.retained_bytes = previous_retained_bytes
        except PreciseStackMapError as exc:
            raise LinkError(f"final stack-map table is invalid: {exc}") from exc

    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            _owned_output.phase("stackmap_validate_end")

    if unreachable_veneers:
        # The island itself is out of reach, which means __text exceeds what
        # one island at offset 0 can serve (roughly 128 MiB past the lowest
        # call site that needs a thunk).  Report it rather than emit a
        # mis-encoded branch; the fix is more islands, not a wider field.
        worst = max(abs(r[3]) for r in unreachable_veneers)
        raise LinkError(
            "range-extension thunk itself out of range for "
            + str(len(unreachable_veneers))
            + " call site(s), worst |delta| "
            + str(worst)
            + " vs +-"
            + str(1 << 27)
            + "; __text needs more than one thunk island"
        )

    # --- range-extension thunk bodies --------------------------------------
    # Every island carries a body for every thunk actually taken: which
    # island a given call site reaches is decided per site, so they cannot
    # be filled selectively.
    for name, dest in veneer_used.items():
        off = veneer_index[name] * _VENEER_SIZE
        for island in veneer_islands:
            at = island.addr + off
            adrp = _adrp_imm(0x90000010, (dest >> 12) - (at >> 12))
            add = _addimm12(0x91000210, dest & 0xFFF)
            struct.pack_into("<3I", island.data, off, adrp, add, 0xD61F0200)

    # --- chained fixups: binds across the segments that carry them ---------
    # A bind pointer is an import reference dyld resolves by walking a chain.
    # Two kinds here: GOT slots in __DATA_CONST (code imports) and TLV
    # descriptor thunks in __DATA. Each segment with binds gets its own
    # dyld_chained_starts_in_segment with per-page starts; within a page the
    # `next` field is the 4-byte stride to the following bind (0 = end).
    dc_index = 2  # __PAGEZERO, __TEXT, __DATA_CONST
    data_index = 3  # __DATA (only present when data_out)
    seg_count = 4 + (1 if data_out else 0) + (1 if debug_out else 0)

    # Collect fixup sites per segment index. Each site carries its
    # `base_word` — the 64-bit chained pointer WITHOUT the `next` field, which
    # _build_seg_info fills in. A bind sets bit 63 and an import ordinal; a
    # rebase clears bit 63 and encodes the target's offset from the image
    # base (36 bits) plus high8 (8 bits at bit 36).
    def _bind_word(ordinal):
        if not 0 <= ordinal < (1 << 24):
            raise LinkError(f"chained-import ordinal {ordinal} exceeds 24 bits")
        return (1 << 63) | ordinal

    def _rebase_word(image_off):
        if image_off < 0 or image_off >= (1 << 36):
            raise LinkError(f"rebase target offset {image_off} exceeds 36 bits")
        high8 = 0  # our addresses fit in 36 bits from the image base
        return (high8 << 36) | (image_off & ((1 << 36) - 1))

    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            _owned_output.phase("fixups_begin")
    seg_fixups: dict[int, list] = {}
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            _owned_output.reserve_fixup(len(code_imports))
    if code_imports:
        seg_fixups[dc_index] = [
            (got.addr + i * 8, got, i * 8, _bind_word(import_ordinal[name]))
            for i, name in enumerate(code_imports)
        ]
    has_tlv_bind_sites = bool(tlv_bind_sites)
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            # These private lists have no reader after conversion except the
            # saved TLV flag. Retire each old tuple only after its replacement
            # has been appended; keep the public/native path as the oracle.
            for index in range(len(tlv_bind_sites)):
                out, off, ordinal = tlv_bind_sites[index]
                seg_fixups.setdefault(data_index, []).append(
                    (out.addr + off, out, off, _bind_word(ordinal)))
                tlv_bind_sites[index] = None
            tlv_bind_sites.clear()
            for index in range(len(data_bind_sites)):
                out, off, ordinal, addend = data_bind_sites[index]
                seg_index = dc_index if out.segname == "__DATA_CONST" else data_index
                seg_fixups.setdefault(seg_index, []).append(
                    (out.addr + off, out, off, _bind_word(ordinal) | (addend << 24)))
                data_bind_sites[index] = None
            data_bind_sites.clear()
            for index in range(len(rebase_sites)):
                out, off, image_off = rebase_sites[index]
                seg_index = dc_index if out.segname == "__DATA_CONST" else data_index
                seg_fixups.setdefault(seg_index, []).append(
                    (out.addr + off, out, off, _rebase_word(image_off)))
                rebase_sites[index] = None
            rebase_sites.clear()
    if tlv_bind_sites:
        seg_fixups.setdefault(data_index, []).extend(
            (out.addr + off, out, off, _bind_word(ordinal))
            for out, off, ordinal in tlv_bind_sites
        )
    for out, off, ordinal, addend in data_bind_sites:
        # DYLD_CHAINED_PTR_64(_OFFSET) bind: addend is bits 24..31.
        seg_index = dc_index if out.segname == "__DATA_CONST" else data_index
        seg_fixups.setdefault(seg_index, []).append(
            (out.addr + off, out, off, _bind_word(ordinal) | (addend << 24)))
    for out, off, image_off in rebase_sites:
        seg_index = dc_index if out.segname == "__DATA_CONST" else data_index
        seg_fixups.setdefault(seg_index, []).append(
            (out.addr + off, out, off, _rebase_word(image_off)))

    seg_vm = {
        dc_index: (TEXT_BASE + data_const_off, data_const_end - data_const_off,
                   data_const_off),
        # dyld_chained_starts_in_segment describes pages present in the file,
        # not the segment's virtual-only zerofill tail.  Using the full
        # __DATA vmsize here makes the starts table claim BSS pages whose
        # numeric offsets overlap compact __LINKEDIT bytes.  dyld can then
        # expose those bytes through __common/__bss instead of zero-fill.
        # The file extent bounds every site; the starts table below covers
        # only through the last actual fixup, as in Apple's linker.
        data_index: (
            TEXT_BASE + data_off,
            data_file_end - data_off,
            data_off,
        ),
    }

    seg_infos = {}
    for seg_index, fixups in seg_fixups.items():
        seg_vmaddr, seg_size, seg_file_off = seg_vm[seg_index]
        import sys as execution_runtime
        if execution_runtime.implementation.name == "cpython":
            if _owned_output is not None:
                seg_infos[seg_index] = _owned_output._build_seg_info(
                    fixups, seg_vmaddr, seg_size, seg_file_off)
                fixups.clear()
                continue
        seg_infos[seg_index] = _build_seg_info(
            fixups, seg_vmaddr, seg_size, seg_file_off, _owned_output)
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            seg_fixups.clear()
            fixups = None

    fixups = _chained_fixups(seg_infos, seg_count, imports, provider_ordinals, weak_imports)

    fixups_off = linkedit_off
    symtab_off = _align(fixups_off + len(fixups), 8)

    # --- symbol table ------------------------------------------------------
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            _owned_output.phase("fixups_end")
            _owned_output.retire_symbol_lookups(
                thread_block_offset, veneer_index, veneer_used, code_imports_set,
                branch_targets_set, dropped_symbols, names_all, branch_targets,
            )
            _owned_output.begin_symbol_table()
            _owned_output.phase("symbols_begin")
    nlist_parts: list[bytes] = []
    # Symbols in dropped unwind sections have no address; they are not in
    # sym_addr and must not appear in the symbol table either.
    local_defs = []
    external_defs = []
    for name, sym in defined.items():
        if name in sym_addr:
            if sym[sym_type] & external_bit:
                external_defs.append((name, sym))
            else:
                local_defs.append((name, sym))
    section_order = [
        index for index, mapping in sorted(section_addr.items(), key=lambda item: item[1][0].addr)
    ]
    local_defs = _in_address_order(local_defs, section_order, sym_addr, sym_section)
    external_defs = _in_address_order(external_defs, section_order, sym_addr, sym_section)
    # LC_DYSYMTAB describes three contiguous partitions.  Keeping local and
    # external definitions interleaved while claiming nlocalsym == 0 makes
    # the command disagree with the actual nlist entries and confuses tools
    # (and future dyld consumers) that trust the partition indices.
    ordered = local_defs + external_defs
    string_offsets, strtab = _build_string_table(
        [name for name, _sym in ordered] + imports,
    )
    # Section numbers follow the emitted section order, derived from
    # text_sections so the two orders cannot drift. Index by identity once:
    # a per-symbol list.index compared _Out records through their dataclass
    # __eq__, a measurable share of a native link with many symbols.
    section_numbers = {
        id(out): number
        for number, out in enumerate(
            text_sections + ([got] if code_imports else []) + data_out + debug_out, start=1,
        )
    }
    nlist_parts.append(_defined_nlist_rows(
        ordered, string_offsets, section_addr, section_numbers, sym_addr, sym_type, sym_section,
    ))
    n_local = len(local_defs)
    n_extdef = len(external_defs)
    for name in imports:
        strx = string_offsets[name]
        nlist_parts.append(spec.NLIST_64_STRUCT.pack(
            strx, spec.N_UNDF | spec.N_EXT, spec.NO_SECT,
            (provider_ordinals.get(name, 1) << 8)
            | (spec.N_WEAK_REF if name in weak_imports else 0), 0,
        ))
    nlists = b"".join(nlist_parts)
    nlist_parts.clear()
    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            _owned_output.phase("symbols_end")
    strtab_off = symtab_off + len(nlists)
    if export_symbols and compact_budget is not None:
        live_bytes = source_raw_bytes + len(fixups) + len(nlists) + len(strtab)
        live_bytes += sum(len(out.data) for out in text_sections + ([got] if code_imports else [])
                          + data_out + debug_out)
        _check_compact_export_peak(compact_budget, export_symbols, live_bytes, "Mach-O export trie")
    export_rows = []
    for name in export_symbols:
        if name not in sym_addr:
            raise LinkError("requested Mach-O export has no emitted address: " + name)
        symbol = defined[name]
        section = sections[symbol[sym_section] - 1]
        flags = 1 if section["flags"] & spec.SECTION_TYPE == _S_THREAD_LOCAL_VARIABLES else 0
        export_rows.append((name.encode("ascii"), sym_addr[name] - TEXT_BASE, flags))
    exports = build_exports_trie(export_rows) if export_symbols else b""
    exports_off = strtab_off + len(strtab)
    sig_off = _align(exports_off + len(exports), 16)
    # __LINKEDIT must COVER the code signature: dyld's strict validation
    # rejects a binary whose signature sits outside the segment (observed as
    # "main executable failed strict validation"). The blob size is knowable
    # in advance — one SHA-256 per 4096-byte page up to sig_off — so predict
    # it, write it into both LC_CODE_SIGNATURE and __LINKEDIT, and sign once.
    sig_size = _align8(
        20 + _CD_FIXED + len(identifier) + 1 + ((sig_off + 4095) // 4096) * 32
    )

    if link_receipt is not None:
        # Describe the load command and ordinal actually emitted. libSystem
        # may reexport these names; this makes no physical symbol-owner claim.
        link_receipt["dynamic_libraries"] = [
            {"ordinal": 1, "install_name": LIBSYSTEM.decode("ascii")},
        ]
        for index in range(len(frameworks)):
            link_receipt["dynamic_libraries"].append(
                {"ordinal": 2 + index, "install_name": framework_path(frameworks[index]).decode("ascii")})
        link_receipt["imports"] = [
            {"symbol": name,
             "library_ordinal": (spec.BIND_SPECIAL_DYLIB_MAIN_EXECUTABLE if name in host_imports
                                 else provider_ordinals.get(name, 1)),
             "weak": name in weak_imports}
            for name in imports
        ]
        if export_symbols:
            link_receipt["exports"] = [
                {"symbol": name, "image_offset": sym_addr[name] - TEXT_BASE}
                for name in export_symbols
            ]
    header = _image_header(
        layout, got if code_imports else None, data_out, debug_out,
        fixups=fixups, fixups_off=fixups_off, nlists=nlists, symtab_off=symtab_off,
        strtab=strtab, strtab_off=strtab_off, exports=exports, exports_off=exports_off,
        n_local=n_local, n_extdef=n_extdef, n_imports=len(imports),
        entry_offset=sym_addr[entry] - TEXT_BASE, minos=minos,
        target_triple=target_triple,
        frameworks=frameworks, sig_off=sig_off, sig_size=sig_size,
        thread_locals=has_tlv_bind_sites,
    )

    import sys as execution_runtime
    if execution_runtime.implementation.name == "cpython":
        if _owned_output is not None:
            return _owned_output.plan(
                sig_off,
                text_sections + ([got] if code_imports else []) + data_out + debug_out,
                ((0, header, "header/load commands"),
                 (fixups_off, fixups, "chained fixups"),
                 (symtab_off, nlists, "symbol table"),
                 (strtab_off, strtab, "string table")),
                sig_size, text_filesize,
            )
    if compact_budget is not None:
        # The mutable output and all immutable OutputRegion snapshots coexist
        # until this preparation frame returns. Source buffers are borrowed.
        output_raw_bytes = sum(
            len(out.data)
            for out in text_sections + ([got] if code_imports else []) + data_out + debug_out
        )
        metadata_raw_bytes = (
            len(header) + len(fixups) + len(nlists) + len(strtab) + len(exports)
        )
        _check_compact_copy_peak(
            compact_budget,
            source_raw_bytes + 2 * output_raw_bytes + 3 * metadata_raw_bytes,
            "Mach-O OutputRegion snapshots",
        )
    regions = [OutputRegion(0, header, "header/load commands")]
    for out in text_sections + ([got] if code_imports else []) + data_out + debug_out:
        if out.zerofill_size:
            continue  # zerofill occupies vm only; nothing in the file
        regions.append(OutputRegion(
            out.fileoff,
            bytes(out.data),
            f"{out.segname},{out.sectname}",
        ))
    regions.extend((
        OutputRegion(fixups_off, bytes(fixups), "chained fixups"),
        OutputRegion(symtab_off, bytes(nlists), "symbol table"),
        OutputRegion(strtab_off, bytes(strtab), "string table"),
    ))
    if export_symbols:
        regions.append(OutputRegion(exports_off, exports, "export trie"))
    return sig_off, regions, sig_size, text_filesize


def _finish_executable_image(
    plan, identifier, phase_callback, *, compact_budget=None,
    retained_source_bytes: int = 0,
    coordinator_timing=None,
) -> bytes:
    """Materialise, sign and return the image in one buffer.

    ``sig_size`` is predicted before layout is frozen -- the check below is
    what proves it -- so the signature's own bytes can be reserved up front
    and written in place.  The previous shape paid for the whole image twice:
    once turning the output bytearray into ``bytes``, and again in
    ``image + blob``, which allocates the full result and copies both halves.
    On a 130 MiB-text Stage2 executable that is a few hundred MiB of peak at
    the exact moment the link is already at its high-water mark.
    """
    sig_off, regions, sig_size, text_filesize = plan
    if compact_budget is not None:
        _check_compact_copy_peak(
            compact_budget,
            retained_source_bytes + 2 * sum(len(region.data) for region in regions)
            + sig_off + sig_size,
            "Mach-O image materialization",
        )
    try:
        image = materialize_output_buffer(sig_off, regions, reserve=sig_size)
    except ParallelLinkError as exc:
        raise LinkError(f"parallel Mach-O output failed: {exc}") from exc
    # The buffer owns the bytes now. Retire per-section copies before
    # allocating hash pages and the signature.
    regions.clear()

    if compact_budget is not None:
        # Do not rely on memoryview slicing being zero-copy in native code.
        _check_compact_copy_peak(
            compact_budget,
            retained_source_bytes + 2 * len(image) + sig_size,
            "Mach-O signature input snapshot",
        )
    if phase_callback is not None:
        phase_callback("sign_begin")
    try:
        if coordinator_timing is not None:
            sign_phase_started = coordinator_timing.begin("macho_sign")
        blob = build_signature(
            memoryview(image)[:sig_off], identifier=identifier,
            exec_seg_base=0, exec_seg_limit=text_filesize, exec_seg_flags=1,
        )
        if coordinator_timing is not None:
            coordinator_timing.complete("macho_sign", sign_phase_started)
    finally:
        if phase_callback is not None:
            phase_callback("sign_end")
    if len(blob) != sig_size:
        raise LinkError(
            f"signature size mismatch: predicted {sig_size}, built {len(blob)}"
        )
    image[sig_off:] = blob
    # One conversion, not two: the old shape paid `bytes(bytearray)` inside
    # materialize_output and then `image + blob` here, each a full-size
    # allocation plus copy at the link's high-water mark.  Returning bytes
    # keeps the public contract -- parse_signature and spec.parse_object
    # downstream both require it.
    if compact_budget is not None:
        _check_compact_copy_peak(
            compact_budget,
            retained_source_bytes + 2 * len(image) + len(blob),
            "Mach-O final image bytes freeze",
        )
    return bytes(image)
