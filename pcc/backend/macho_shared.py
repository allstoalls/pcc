"""Owned Darwin arm64 shared-library publication.

Reuse the owned linker's relocation, import, TLS and section layout, then
publish that layout as MH_DYLIB with a dyld export trie and a fresh signature.
Imports bind to libSystem, requested frameworks and image libraries or an
explicit main-executable inventory. No runtime archive is linked here.
"""

from __future__ import annotations

import hashlib
import platform
import struct
import sys

from pcc.unsafe import (
    darwin_library_open_first, dynamic_library_close, dynamic_library_symbol,
    free, malloc, ptr_is_null, store_i8,
)

from . import BackendUnavailable, macho_spec as spec
from .macho_codesign import _signature_size, build_signature, parse_signature
from .macho_exec import (
    DARWIN_ZLIB,
    FRAMEWORKS,
    LIBSYSTEM,
    PAGE,
    TEXT_BASE,
    _data_section_bounds,
    _link_shared_template,
    _libsystem_exports_symbol,
    _validated_symbol_inventory,
    framework_path,
    image_library_prefix,
    link_executable,
    prepare_executable_object,
)
from .macho_exports import build_exports_trie as _exports_trie
from .macho_obj import Section, TextSymbol, TEXT_SECTION_FLAGS
from .native_object import NativeObject
from .self_backend_target_match import is_aarch64_darwin_triple


_LC_ID_DYLIB = 0xD
_LIBSYSTEM_NAMES = frozenset({"System", "c", "m", "pthread", "dl"})


def validate_target(target):
    if (not is_aarch64_darwin_triple(target) or platform.system() != "Darwin"
            or platform.machine() != "arm64"
            or sys.implementation.name not in ("cpython", "pcc")):
        raise BackendUnavailable("owned shared libraries require a CPython or pcc Darwin arm64 host")


def validate_link_args(link_args):
    """Return the explicitly requested providers in command-line order."""
    framework, frameworks = False, []
    for argument in link_args:
        if framework:
            if argument not in FRAMEWORKS:
                raise BackendUnavailable("unsupported Darwin framework: " + repr(argument))
            if argument not in frameworks:
                frameworks.append(argument)
            framework = False
            continue
        if argument == "-framework":
            framework = True
            continue
        if argument == "-lz" or image_library_prefix(argument):
            provider = DARWIN_ZLIB if argument == "-lz" else argument
            if provider not in frameworks:
                frameworks.append(provider)
            continue
        if argument.startswith("-l") and argument[2:] in _LIBSYSTEM_NAMES:
            continue
        raise BackendUnavailable("owned Darwin linking does not support link argument " + repr(argument))
    if framework:
        raise BackendUnavailable("missing Darwin framework name")
    return frameworks


def _native_string(data):
    buf = malloc(len(data) + 1)
    if ptr_is_null(buf):
        raise MemoryError("Darwin framework lookup allocation failed")
    for i in range(len(data)):
        store_i8(buf, i, data[i])
    store_i8(buf, len(data), 0)
    return buf


def _native_framework_exports(framework, names):
    path = _native_string(framework_path(framework))
    handle = darwin_library_open_first(path)
    free(path)
    if ptr_is_null(handle):
        raise BackendUnavailable("cannot open the " + framework + " framework")
    found = set()
    try:
        for name in names:
            buf = _native_string(name[1:].encode("ascii"))
            try:
                if not ptr_is_null(dynamic_library_symbol(handle, buf, "darwin")):
                    found.add(name)
            finally:
                free(buf)
    finally:
        dynamic_library_close(handle, "darwin")
    return found


def _image_library_exports(path, names, prefix):
    """Read direct public definitions without loading the caller's code
    into the compiler. Imports, private externs and debug rows never bind."""
    try:
        with open(path, "rb") as stream:
            obj = spec.parse_object(stream.read())
        if obj.header["filetype"] != spec.MH_DYLIB or obj.header["cputype"] != spec.CPU_TYPE_ARM64:
            raise BackendUnavailable("expected an arm64 Mach-O dylib: " + path)
        requested = {name for name in names if name.startswith(prefix)}
        return {row["name"] for row in obj.symbols()
                if row["n_type"] == (spec.N_SECT | spec.N_EXT) and row["name"] in requested}
    except (OSError, spec.MachOFormatError, struct.error) as exc:
        raise BackendUnavailable("cannot read Darwin library " + path + ": " + str(exc)) from exc


def framework_imports(names, link_args):
    """The requested framework that exports each of these exact Mach-O names, by name.

    Check the requested images and their reexports, the first one first. Do not
    search the process or an image's private dependencies. The caller has
    already assigned host symbols and libSystem imports.
    """
    found = {}
    names = [s for s in names if s.startswith("_") and s.isascii() and "\0" not in s]
    for framework in validate_link_args(link_args):
        missing = [name for name in names if name not in found]
        prefix = image_library_prefix(framework)
        if prefix:
            exports = _image_library_exports(framework, missing, prefix)
        else:
            if framework == DARWIN_ZLIB:
                missing = [name for name in missing if name.startswith(("_inflate", "_deflate", "_zlib"))
                           or name in ("_adler32", "_crc32", "_compress", "_compress2", "_uncompress")]
            exports = _framework_exports(framework, missing)
        for name in exports:
            found[name] = framework
    return found


def _framework_exports(framework, names):
    if sys.implementation.name == "pcc":
        return _native_framework_exports(framework, names)
    if sys.platform != "darwin":
        raise BackendUnavailable("cannot resolve Darwin frameworks on this host")
    import ctypes
    system = ctypes.CDLL(LIBSYSTEM.decode("ascii"))
    system.dlopen.argtypes = (ctypes.c_char_p, ctypes.c_int)
    system.dlopen.restype = ctypes.c_void_p
    system.dlsym.argtypes = (ctypes.c_void_p, ctypes.c_char_p)
    system.dlsym.restype = ctypes.c_void_p
    system.dlclose.argtypes = (ctypes.c_void_p,)
    handle = system.dlopen(framework_path(framework), 0x106)  # RTLD_NOW | RTLD_LOCAL | RTLD_FIRST
    if not handle:
        raise BackendUnavailable("cannot open the " + framework + " framework")
    try:
        return {name for name in names if system.dlsym(handle, name[1:].encode("ascii"))}
    finally:
        system.dlclose(handle)


def _check_exports(merged, export_symbols):
    """A library with an explicit export list keeps every other name private."""
    defined = {symbol.name: symbol for symbol in merged.symbols if symbol.section_index and symbol.external}
    missing = [name for name in export_symbols if name not in defined]
    if missing:
        raise BackendUnavailable("owned shared library does not define its exports: " + ", ".join(missing))
    if any(defined[name].weak_definition for name in export_symbols):
        raise BackendUnavailable("owned shared libraries do not support weak-definition coalescing")


def _check_imports(merged, host_import_symbols=(), weak_definitions_are_private=False,
                   framework_symbols=()):
    from .darwin_platform_abi import DARWIN_SYSTEM_ABI

    # Share the executable linker's native loader intrinsic and host oracle.
    # Do not turn an unsupported import into a different execution owner.
    boundaries = set()
    for section in merged.sections:
        boundaries.update(_data_section_bounds(section.segname, section.sectname))
    for symbol in merged.symbols:
        # dyld would have to choose one exported weak definition for all images.
        if symbol.weak_definition and not weak_definitions_are_private:
            raise BackendUnavailable("owned shared libraries do not support weak-definition coalescing")
        if symbol.section_index and symbol.name in host_import_symbols:
            raise BackendUnavailable("owned shared library defines a host-provider symbol: " + symbol.name)
        if symbol.section_index:
            continue
        if symbol.name in boundaries or symbol.name in host_import_symbols or symbol.name in framework_symbols:
            continue
        if symbol.name not in DARWIN_SYSTEM_ABI or (
                not symbol.weak_reference and not _libsystem_exports_symbol(symbol.name)):
            raise BackendUnavailable("owned shared library has an unsupported libSystem import: " + symbol.name)


def _with_text_entry(merged, reserved_symbols=()):
    entries = [symbol for symbol in merged.symbols
               if symbol.section_index
               and merged.sections[symbol.section_index - 1].segname == "__TEXT"
               and merged.sections[symbol.section_index - 1].flags & spec.S_ATTR_PURE_INSTRUCTIONS]
    if not entries:
        # The common executable layout requires a code entry. A data-only
        # dylib has none, so add a private, owned RET solely for that layout;
        # publication removes LC_MAIN and never exports this linker symbol.
        names = {symbol.name for symbol in merged.symbols}
        names.update(reserved_symbols)
        name = "__pcc_shared_link_entry"
        while name in names:
            name += "_"
        anchor = NativeObject.from_sections([Section(
            sectname="__text", segname="__TEXT", flags=TEXT_SECTION_FLAGS,
            align_log2=2, data=struct.pack("<I", 0xD65F03C0),
            symbols=(TextSymbol(name, 0, external=False),),
        )])
        merged = prepare_executable_object([merged, anchor], _relinked=True)
        entries = [symbol for symbol in merged.symbols
                   if symbol.section_index
                   and merged.sections[symbol.section_index - 1].segname == "__TEXT"
                   and merged.sections[symbol.section_index - 1].flags & spec.S_ATTR_PURE_INSTRUCTIONS]
    entries.sort(key=lambda symbol: not symbol.external)
    return merged, entries[0].name


def link_shared_library(objects, *, target, identity, link_args=(), host_import_symbols=(), export_symbols=()):
    """Return a signed, loadable Mach-O dylib, without an external linker.

    Every external definition is exported unless *export_symbols* names the
    exports, as an extension module does with its initialization function.
    """
    validate_target(target)
    providers = validate_link_args(link_args)
    host_import_symbols = _validated_symbol_inventory(host_import_symbols, "host import symbols")
    export_symbols = _validated_symbol_inventory(export_symbols, "export symbols")
    extension = any(name.startswith(("_PyInit_", "_PyModExport_")) for name in export_symbols)
    merged = prepare_executable_object(objects, _relinked=True, _python_extension=extension)
    _check_exports(merged, export_symbols)
    if extension:
        from .darwin_c_library import extension_imports
        host_import_symbols = extension_imports(merged.symbols, host_import_symbols)
    definitions = [symbol for symbol in merged.symbols if symbol.section_index]
    if not definitions:
        raise BackendUnavailable("owned shared library requires at least one concrete definition")
    merged, entry = _with_text_entry(merged, host_import_symbols)
    framework_symbols = {}
    if providers:
        candidates = [s.name for s in merged.symbols if not s.section_index
                      and s.name not in host_import_symbols and not _libsystem_exports_symbol(s.name)]
        framework_symbols = framework_imports(candidates, link_args)
    _check_imports(merged, host_import_symbols, weak_definitions_are_private=bool(export_symbols),
                   framework_symbols=framework_symbols)
    token = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
    identifier = ("pcc-shared-" + token).encode("ascii")
    install_name = ("@rpath/libpcc_" + token + ".dylib").encode("ascii")
    if host_import_symbols or framework_symbols:
        executable = _link_shared_template(
            [merged], entry=entry, identifier=identifier,
            host_import_symbols=host_import_symbols,
            framework_symbols=framework_symbols,
        )
    else:
        executable = link_executable([merged], entry=entry, identifier=identifier)
    obj = spec.parse_object(executable)
    signature = parse_signature(executable)
    image = bytearray(executable[:signature.dataoff])

    exports = []
    sections = obj.sections()
    symtab = next(command for command in obj.commands if command.cmd == spec.LC_SYMTAB)
    sym_fields = spec.SYMTAB_COMMAND.unpack(symtab.raw)
    for index, symbol in enumerate(obj.symbols()):
        if symbol["n_type"] & spec.N_TYPE != spec.N_SECT:
            continue
        address = symbol["n_value"] - TEXT_BASE
        section = sections[symbol["n_sect"] - 1]
        flags = 1 if section["flags"] & spec.SECTION_TYPE == 0x13 else 0
        if (symbol["n_type"] & spec.N_EXT and not symbol["n_type"] & spec.N_PEXT
                and (not export_symbols or symbol["name"] in export_symbols)):
            exports.append((symbol["name"].encode("utf-8"), address, flags))
        # nlist section indices count sections, not segments, and survive
        # removal of the section-free __PAGEZERO segment unchanged.
        struct.pack_into("<Q", image, sym_fields["symoff"] + index * spec.NLIST_64.size + 8, address)
    trie = _exports_trie(exports)
    trie_offset = len(image)
    image += trie
    image += b"\0" * (-len(image) % 16)
    signature_offset = len(image)
    signature_size = _signature_size(signature_offset, identifier)
    final_size = signature_offset + signature_size

    commands = []
    for command in obj.commands:
        if command.cmd in (spec.LC_MAIN, spec.LC_LOAD_DYLINKER):
            continue
        if command.cmd == spec.LC_SEGMENT_64:
            fields = spec.SEGMENT_COMMAND_64.unpack(command.raw)
            name = fields["segname"].rstrip(b"\0")
            if name == b"__PAGEZERO":
                continue
            fields["vmaddr"] -= TEXT_BASE
            if name == b"__LINKEDIT":
                fields["filesize"] = final_size - fields["fileoff"]
                fields["vmsize"] = (fields["filesize"] + PAGE - 1) & -PAGE
            raw = spec.SEGMENT_COMMAND_64.pack(fields)
            for index in range(fields["nsects"]):
                start = spec.SEGMENT_COMMAND_64.size + index * spec.SECTION_64.size
                section = spec.SECTION_64.unpack(command.raw[start:start + spec.SECTION_64.size])
                section["addr"] -= TEXT_BASE
                raw += spec.SECTION_64.pack(section)
            commands.append(raw)
        elif command.cmd == spec.LC_DYLD_CHAINED_FIXUPS:
            data_offset = struct.unpack_from("<I", command.raw, 8)[0]
            starts = data_offset + struct.unpack_from("<I", image, data_offset + 4)[0]
            count = struct.unpack_from("<I", image, starts)[0]
            offsets = struct.unpack_from("<" + str(count) + "I", image, starts + 4)
            if not count or offsets[0] != 0:
                raise BackendUnavailable("owned shared library has an invalid PAGEZERO fixup table")
            # Keep unused padding so all starts-in-segment offsets stay valid.
            struct.pack_into("<I", image, starts, count - 1)
            struct.pack_into("<" + str(count - 1) + "I", image, starts + 4, *offsets[1:])
            commands.append(command.raw)
        elif command.cmd == spec.LC_CODE_SIGNATURE:
            commands.append(struct.pack("<IIII", spec.LC_CODE_SIGNATURE, 16, signature_offset, signature_size))
        else:
            commands.append(command.raw)
    size = (24 + len(install_name) + 1 + 7) & -8
    commands.append(struct.pack("<6I", _LC_ID_DYLIB, size, 24, 0, 0x10000, 0x10000)
                    + (install_name + b"\0").ljust(size - 24, b"\0"))
    commands.append(struct.pack("<4I", spec.LC_DYLD_EXPORTS_TRIE, 16, trie_offset, len(trie)))
    raw_commands = b"".join(commands)
    first_payload = min(section["offset"] for section in sections if section["offset"])
    if spec.MACH_HEADER_64.size + len(raw_commands) > first_payload:
        raise BackendUnavailable("owned shared-library commands exceed the reserved header space")
    header = dict(obj.header)
    header["filetype"] = spec.MH_DYLIB
    header["flags"] = (header["flags"] & ~0x200000) | 0x100000
    header["ncmds"] = len(commands)
    header["sizeofcmds"] = len(raw_commands)
    image[:first_payload] = (spec.MACH_HEADER_64.pack(header) + raw_commands).ljust(first_payload, b"\0")
    image += build_signature(memoryview(image), identifier=identifier,
                             exec_seg_base=signature.exec_seg_base,
                             exec_seg_limit=signature.exec_seg_limit, exec_seg_flags=0)
    if len(image) != final_size:
        raise ValueError("owned shared-library signature size mismatch")
    return bytes(image)
