"""Keep a runtime archive's merged form, so small links do not merge it again.

The files live under ``~/.cache/pcc/runtime-link`` and hold no program data:
one index per archive, which tells a link which members it selects, and one
prelinked blob per selected member set (``pcc.backend.macho_prelink``). Their
names cover the archive's file state and the linker that made them, so a new
archive or compiler never reads an old one. A link that finds nothing usable
makes the files for the next; a link the format does not cover returns None
and the caller links the ordinary way, with the same image as the result.

``PCC_RUNTIME_LINK_CACHE_DIR`` names another directory; ``0`` or ``off``
turns the cache off.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import struct
import sys
import time

_SCHEMA = "pcc.runtime-link.v1"
# A file rewritten while its timestamp still equals the previous write's would
# keep its state. Trust only states that were already this old when read.
_SETTLED_NS = 2_000_000_000
# Merging a large program dominates its link, and its fallback would do so twice.
_PROGRAM_BYTES = 40 * 1024 * 1024
# A blob is about 27 MB. A program selects one of a few member sets.
_KEPT_FILES = 12
_SUFFIX = ".prelink"
_LINKER_MODULES = (
    "macho_archive", "macho_exec", "macho_link", "macho_obj", "macho_prelink",
    "macho_spec", "native_object", "precise_stackmap",
)


def cache_directory() -> str:
    """The cache directory, or "" when there is none."""
    chosen = os.environ.get("PCC_RUNTIME_LINK_CACHE_DIR", "")
    if chosen:
        return "" if chosen in ("0", "off") else chosen
    home = os.environ.get("HOME", "")
    return os.path.join(home, ".cache", "pcc", "runtime-link") if home else ""


def _linker_files(modules=_LINKER_MODULES) -> list[str]:
    """The files that decide what this process's linker produces."""
    if sys.implementation.name == "cpython":
        from pcc.backend import macho_prelink
        backend = os.path.dirname(os.path.abspath(macho_prelink.__file__))
        return [os.path.join(backend, name + ".py") for name in modules]
    launched = str(sys.executable or "")
    if launched and not os.path.dirname(launched):
        launched = str(shutil.which(launched) or "")
    return [launched] if launched else []


def _archive_key(archive: str, modules=_LINKER_MODULES) -> str:
    """Names this archive under this linker, or "" when a state may still change."""
    files = _linker_files(modules)
    if not files:
        return ""
    fields = [_SCHEMA, sys.implementation.name]
    newest = 0
    for path in [os.path.realpath(archive)] + files:
        state = os.stat(path)
        newest = max(newest, state.st_mtime_ns, state.st_ctime_ns)
        fields.append(path)
        fields.append(",".join([str(value) for value in (
            state.st_ino, state.st_size, state.st_mtime_ns, state.st_ctime_ns,
        )]))
    if newest > int(time.time()) * 1_000_000_000 - _SETTLED_NS:
        return ""
    return hashlib.sha256("\n".join(fields).encode("utf-8")).hexdigest()[:32]


def _read(path: str) -> bytes:
    """A cache file's bytes, or b"" when there is none."""
    try:
        with open(path, "rb") as stream:
            return stream.read()
    except OSError:
        return b""


def _write(path: str, data: bytes) -> None:
    temporary = path + "." + str(os.getpid()) + ".tmp"
    with open(temporary, "wb") as stream:
        stream.write(data)
        stream.flush()
        # The name must never outlive a crash that lost the contents.
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _retire_old_files(directory: str) -> None:
    """Keep the newest files. Each is only a cache of the archive."""
    rows = []
    for name in os.listdir(directory):
        if name.endswith(_SUFFIX) or (_SUFFIX + ".") in name and name.endswith(".tmp"):
            path = os.path.join(directory, name)
            try:
                rows.append((os.stat(path).st_mtime_ns, path))
            except OSError:
                continue
    rows.sort()
    for _written, path in rows[:-_KEPT_FILES]:
        try:
            os.unlink(path)
        except OSError:
            continue


def _selection_name(key: str, selected: list[int]) -> str:
    text = ",".join([str(position) for position in selected])
    return key + "-" + hashlib.sha256(text.encode("ascii")).hexdigest()[:16] + _SUFFIX


def _decoded(path: str, decode):
    """The decoded cache file, or None. A damaged file is removed."""
    from pcc.backend.macho_prelink import DamagedPrelink

    data = _read(path)
    if not data:
        return None
    try:
        return decode(data)
    except (DamagedPrelink, ValueError, IndexError, struct.error):
        os.unlink(path)
        return None


def open_archive_index(directory: str, key: str, archive: str):
    """The archive's index, with its members and the index's bytes if it was made now."""
    from pcc.backend import macho_prelink
    from pcc.backend.macho_archive import read_archive

    index = _decoded(os.path.join(directory, key + "-index" + _SUFFIX), macho_prelink.decode_archive_index)
    if index is not None:
        return index, None, b""
    os.makedirs(directory, exist_ok=True)
    with open(archive, "rb") as stream:
        members = read_archive(stream.read())
    data = macho_prelink.encode_archive_index(members)
    return macho_prelink.decode_archive_index(data), members, data


def _prelinked_runtime(archive: str, defined, pending):
    """The prelinked runtime this program selects, made now if it is missing."""
    from pcc.backend import macho_prelink
    from pcc.backend.macho_archive import read_archive

    directory = cache_directory()
    key = _archive_key(archive)
    if not directory or not key:
        raise macho_prelink.PrelinkUnavailable("nothing can be kept for this archive")
    index, members, index_data = open_archive_index(directory, key, archive)
    selected = index.select(defined, pending)
    path = os.path.join(directory, _selection_name(key, selected))
    runtime = _decoded(path, macho_prelink.PrelinkedRuntime)
    data = b""
    if runtime is None:
        if members is None:
            with open(archive, "rb") as stream:
                members = read_archive(stream.read())
        data = macho_prelink.encode_prelinked_runtime([members[position] for position in selected])
        runtime = macho_prelink.PrelinkedRuntime(data)
    if members is not None:
        if _archive_key(archive) != key:
            raise macho_prelink.PrelinkUnavailable("the archive changed while it was read")
        if data:
            _write(path, data)
        if index_data:
            _write(os.path.join(directory, key + "-index" + _SUFFIX), index_data)
        _retire_old_files(directory)
    return runtime


def link_with_prelinked_runtime(ordered, archive: str, *, phase_callback=None, coordinator_timing=None):
    """The program's signed image, or None when the ordinary link must make it."""
    if not cache_directory():
        return None
    from pcc.backend.macho_archive import ArchiveError
    from pcc.backend.macho_exec import prepare_executable_object
    from pcc.backend.macho_internal_inputs import load_ordered_link_inputs
    from pcc.backend.macho_link import LinkError
    from pcc.backend.macho_prelink import (
        PrelinkUnavailable, link_prelinked_executable, program_symbol_state,
    )
    from pcc.backend.macho_spec import MachOFormatError
    from pcc.backend.precise_stackmap import PreciseStackMapError

    try:
        if sum([os.path.getsize(path) for _kind, path in ordered]) > _PROGRAM_BYTES:
            return None
        objects = [loaded for loaded, _elapsed in load_ordered_link_inputs(ordered)]
        view = prepare_executable_object(
            objects, _consume_inputs=True, _source_view=True, runtime_main=True,
        )
        defined, pending = program_symbol_state(view)
        runtime = _prelinked_runtime(archive, defined, pending)
        return link_prelinked_executable(
            runtime, view, phase_callback=phase_callback, coordinator_timing=coordinator_timing,
        )
    except (PrelinkUnavailable, ArchiveError, MachOFormatError, LinkError, PreciseStackMapError,
            OSError, ValueError, IndexError, struct.error):
        # The ordinary link reads the original inputs and owns the diagnosis.
        return None
