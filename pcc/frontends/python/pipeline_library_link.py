"""Keep the linked form of the library modules that programs share.

A program that imports ``asyncio`` is linked from some 260 objects, and an
edit changes one of them. The library's objects, with the runtime members
they need, are linked once into an image (``pcc.backend.macho_library_image``)
and kept under ``~/.cache/pcc/library-link``. A link whose library objects are
the same places the program's own objects behind that image. A program with
little or none of the library is linked the same way behind an image of the
runtime alone, which all those programs share.

An object belongs to the library when the module it was compiled from lies
in pcc's or CPython's standard library or in ``site-packages``. That depends
on the object alone, so a program gets the same executable whether its image
was kept or made now. An image's name covers its objects' contents, the
runtime archive's file state and the linker, and its contents are checked
against a digest. A link the image cannot carry returns None, and the caller
links the ordinary way.

``PCC_LIBRARY_LINK_CACHE_DIR`` names another directory; ``0`` or ``off``
turns this off.
"""

from __future__ import annotations

import hashlib
import os
import struct

from pcc.frontends.python.codegen.library_files import LIBRARY, is_library_object, is_program_entry
from pcc.frontends.python.pipeline_runtime_prelink import (
    _LINKER_MODULES, _archive_key, open_archive_index,
)

_SCHEMA = "pcc.library-link.v1"
DIRECTORY_ENV = "PCC_LIBRARY_LINK_CACHE_DIR"
_OFF = ("0", "false", "no", "off")
_MODULES = (*_LINKER_MODULES, "macho_codesign", "macho_host_library_rows", "macho_library_image")
# Where modules that are not the program's own are compiled from.
_LIBRARY_PLACES = (
    "/pcc/stdlib/", "/pcc/driver/python_target.py", "/lib/python3.", "/site-packages/", "/dist-packages/",
)
# Less of a library is linked with the program, behind the runtime alone.
_LIBRARY_BYTES = 1024 * 1024
# Every compiled Python program refers to it. The runtime's image holds the
# members it needs.
_RUNTIME_ROOT = "_py_None"
# A larger program, such as pcc itself, dominates its link and may not fit.
_PROGRAM_BYTES = 64 * 1024 * 1024
# An image takes about 40% of its objects' size: 105 MB for asyncio's.
_KEPT_BYTES = 512 * 1024 * 1024
_SUFFIX = ".image"
_INDEX_SUFFIX = "-index.prelink"
# Records a set of objects that no image can hold.
_REFUSED = b"refused\n"


def cache_directory() -> str:
    """The cache directory, or "" when there is none."""
    chosen = str(os.environ.get(DIRECTORY_ENV, "") or "").strip()
    if chosen:
        return "" if chosen.lower() in _OFF else os.path.abspath(chosen)
    home = str(os.environ.get("HOME", "") or "")
    return os.path.join(home, ".cache", "pcc", "library-link") if home else ""


def source_path(data: bytes) -> str:
    """The source file an object names as its module's, or ""."""
    end = data.rfind(b".py\0")
    for _attempt in range(16):
        if end < 0:
            return ""
        start = data.rfind(b"\0", 0, end) + 1
        # The string may follow data that has no terminator.
        text = data[start:end + 3].lstrip(b"\xff")
        if text.startswith(b"/"):
            return text.decode("utf-8", "replace")
        end = data.rfind(b".py\0", 0, start)
    return ""


def library_path(data: bytes) -> str:
    """The source file of a library module's object, or "" for the program's.
    That of a module of pcc's library has no path (codegen.library_files)."""
    if is_library_object(data):
        return LIBRARY
    if is_program_entry(data):
        return ""
    path = source_path(data)
    for place in _LIBRARY_PLACES:
        if place in path:
            return path
    return ""


def _read_input(item) -> tuple[bytes, bytes, str]:
    kind, path = item
    with open(path, "rb") as stream:
        data = stream.read()
    if kind != "PCO":
        return data, b"", ""
    return data, hashlib.sha256(data).digest(), library_path(data)


def _write(path: str, pieces: list[bytes]) -> None:
    # Readers check the digest, so a crash may leave any contents behind.
    temporary = path + "." + str(os.getpid()) + ".tmp"
    try:
        with open(temporary, "wb") as stream:
            for piece in pieces:
                stream.write(piece)
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def _keep_newest(directory: str, kept: str) -> None:
    """Remove what was used longest ago while there are too many bytes."""
    rows = []
    total = 0
    for name in os.listdir(directory):
        if _SUFFIX not in name and _INDEX_SUFFIX not in name:
            continue  # not written here
        path = os.path.join(directory, name)
        try:
            state = os.stat(path)
        except OSError:
            continue
        total += state.st_size
        if path != kept:
            rows.append((state.st_mtime_ns, state.st_size, path))
    rows.sort()
    for _used, size, path in rows:
        if total <= _KEPT_BYTES:
            break
        try:
            os.unlink(path)
        except OSError:
            continue
        total -= size


def _kept_image(path: str):
    """The image in a cache file, or None. A damaged file is removed."""
    from pcc.backend.macho_library_image import LibraryImage, unsealed
    from pcc.backend.macho_prelink import DamagedPrelink, PrelinkUnavailable

    try:
        with open(path, "rb") as stream:
            data = stream.read()
    except OSError:
        return None
    if data == _REFUSED:
        raise PrelinkUnavailable("no image holds these objects")
    try:
        image = LibraryImage(unsealed(data))
    except (DamagedPrelink, ValueError, IndexError, struct.error):
        os.unlink(path)
        return None
    # What was used last is removed last.
    os.utime(path)
    return image


def _new_image(path: str, objects: list[bytes], index, members):
    """Link the library, keep the result and return it.

    Without objects this is the image of the runtime alone.
    """
    from pcc.backend.macho_library_image import (
        LibraryImage, build_library_image, external_names, read_objects, sealed,
    )
    from pcc.backend.macho_link import LinkError
    from pcc.backend.macho_prelink import PrelinkUnavailable
    from pcc.backend.macho_spec import MachOFormatError

    defined = {"_main"}
    pending = set() if objects else {_RUNTIME_ROOT}
    parts = read_objects(objects)
    for part in parts:
        if part is not None:
            provided, needed = external_names(part)
            defined.update(provided)
            pending.update(needed)
    try:
        selected = index.select(defined, pending - defined)
        contents = build_library_image(parts, [members[number].data for number in selected], selected)
    except (PrelinkUnavailable, LinkError, MachOFormatError, ValueError, IndexError, struct.error):
        _write(path, [_REFUSED])
        raise
    image = LibraryImage(contents)
    _write(path, sealed(contents))
    _keep_newest(os.path.dirname(path), path)
    return image


def link_with_library(ordered, archive: str):
    """The program's signed file in pieces, or None when the ordinary link must make it."""
    directory = cache_directory()
    if not directory:
        return None
    from pcc.backend.macho_archive import ArchiveError
    from pcc.backend.macho_library_image import link_with_library_image
    from pcc.backend.macho_link import LinkError
    from pcc.backend.macho_parallel import ParallelLinkError, ordered_parallel_map
    from pcc.backend.macho_prelink import PrelinkUnavailable, program_symbol_state
    from pcc.backend.macho_spec import MachOFormatError
    from pcc.backend.native_object import NativeObjectError

    try:
        total = sum([os.path.getsize(path) for _kind, path in ordered])
        loaded = ordered_parallel_map(list(ordered), _read_input, total_bytes=total)
        library = [(source, digest, data) for data, digest, source in loaded if source]
        library_bytes = sum([len(data) for _source, _digest, data in library])
        if library_bytes < _LIBRARY_BYTES:
            library = []
            library_bytes = 0
        if total - library_bytes > _PROGRAM_BYTES:
            return None
        archive_key = _archive_key(archive, _MODULES)
        if not archive_key:
            return None
        # The import order differs between programs, and means nothing here.
        library.sort(key=lambda row: (row[0], row[1]))
        os.makedirs(directory, exist_ok=True)
        key = hashlib.sha256()
        key.update((_SCHEMA + "\n" + archive_key + "\n").encode("ascii"))
        for _source, digest, _data in library:
            key.update(digest)
        path = os.path.join(directory, key.hexdigest()[:40] + _SUFFIX)
        index, members, index_data = open_archive_index(directory, archive_key, archive)
        if index_data:
            _write(os.path.join(directory, archive_key + _INDEX_SUFFIX), [index_data])
        view = None
        if not library:
            objects = _program_objects(ordered, loaded, None)
            view = _program_view(objects)
            root = index.names.find(_RUNTIME_ROOT)
            if root < 0 or root not in index.select(*program_symbol_state(view)):
                return None  # not a Python program

        image = _kept_image(path)
        if image is None:
            if members is None:
                members = _archive_members(archive)
            image = _new_image(path, [data for _source, _digest, data in library], index, members)
        if view is None:
            left_out = {library[position][1] for position in image.left_out}
            library = None
            objects = _program_objects(ordered, loaded, left_out)
            view = _program_view(objects)
        defined, pending = program_symbol_state(view)
        names = sorted(pending)
        numbers = image.defines(names)
        more = index.select(
            defined, [names[position] for position in range(len(names)) if numbers[position] < 0], image.members)
        if more:
            if members is None:
                members = _archive_members(archive)
            view = _program_view(objects + [members[number].data for number in more])
        if _archive_key(archive, _MODULES) != archive_key:
            return None
        return link_with_library_image(image, view)
    except (PrelinkUnavailable, ArchiveError, MachOFormatError, LinkError, ParallelLinkError,
            NativeObjectError, OSError, ValueError, IndexError, struct.error):
        # The ordinary link reads the original inputs and owns the diagnosis.
        return None


def _archive_members(archive: str):
    """The archive's members. The index knows their symbols already."""
    from pcc.backend.macho_archive import read_member_data

    with open(archive, "rb") as stream:
        return read_member_data(stream.read())


def _program_objects(ordered, loaded, left_out):
    """What is linked with the program, taken out of ``loaded``.

    ``left_out`` has the digests of the library's objects among it. None means
    that all of them are.
    """
    from pcc.backend.native_object import decode_packed_native_object

    objects = []
    for position in range(len(ordered)):
        data, digest, source = loaded[position]
        loaded[position] = None
        if ordered[position][0] != "PCO":
            objects.append(_assembled(data))
        elif left_out is None or not source or digest in left_out:
            objects.append(decode_packed_native_object(data))
    return objects


def _assembled(data: bytes):
    from pcc.backend.arm64_asm_driver import assemble_file
    from pcc.backend.native_object import NativeObject

    sections, undefined = assemble_file(data.decode("utf-8"))
    return NativeObject.from_sections(sections, undefined=undefined)


def _program_view(objects):
    from pcc.backend.macho_exec import prepare_executable_object

    return prepare_executable_object(
        list(objects), _consume_inputs=True, _source_view=True, runtime_main=True,
    )
