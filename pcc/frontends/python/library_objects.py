"""The compiled modules of pcc's library that come with an installation.

A program that imports ``asyncio`` links about 260 library modules. Compiling
them takes all processors for two minutes, and the result is the same for
every program and every machine with the same compiler and target. A release
therefore carries it: one file for each target beside the runtime archive,
``pcc/runtime/library/TARGET.pcl``, made by ``scripts/build_library_objects.py``.

The file holds what ``module_object_cache`` and ``module_export_cache`` would
have kept, under the same names, so both ask it when their own directory has
no answer. It is read only. ``PCC_LIBRARY_OBJECTS`` names another file; ``0``
or ``off`` leaves it out. A file of another compiler or target, or a damaged
one, is not used: the modules are compiled instead.

The first line is ``SCHEMA, compiler checksum, target, native compilers, index
size, index digest``. The native compilers are the digests of the ``pcc1`` that
the release was built with: an executable cannot name its own sources. The
index is compressed JSON, ``{directory: [[name, offset, size], ...]}``, and
each file is compressed for itself.
"""

from __future__ import annotations

import hashlib
import json
import os
import zlib

_SCHEMA = "pcc.library-objects.v1"
SETTING = "PCC_LIBRARY_OBJECTS"
_OFF = ("0", "false", "no", "off")
_LEVEL = 6


class LibraryObjects:
    """An opened file of kept library modules."""

    def __init__(self, path: str, start: int, index: dict, compiler: str):
        # The checksum of the compiler sources behind the objects.
        self.compiler = compiler
        self._path = path
        self._start = start
        self._index = index

    def names(self, directory: str) -> list:
        """The files kept under a cache directory's name, ``ab/ab12...``."""
        return [row[0] for row in self._index.get(_key(directory), ())]

    def read(self, directory: str, name: str) -> bytes:
        """One file's bytes, or b"" when it cannot be read."""
        for row in self._index.get(_key(directory), ()):
            if row[0] != name:
                continue
            try:
                with open(self._path, "rb") as stream:
                    stream.seek(self._start + row[1])
                    return zlib.decompress(stream.read(row[2]))
            except (OSError, ValueError, zlib.error):
                return b""
        return b""


def _key(directory: str) -> str:
    return os.path.basename(directory)


def library_path(target: str) -> str:
    """Where this installation's file for the target is, or ""."""
    chosen = str(os.environ.get(SETTING, "") or "").strip()
    if chosen.lower() in _OFF and chosen:
        return ""
    if chosen:
        return os.path.abspath(chosen)
    from pcc.frontends.python.pipeline_dependency_closure import _pcc_package_dir_candidates

    for package in _pcc_package_dir_candidates():
        path = os.path.join(package, "runtime", "library", target + ".pcl")
        if os.path.isfile(path):
            return path
    return ""


def open_library(target: str, compiler: str = "", native: str = ""):
    """The library file for the target that this compiler can use, or None.

    ``compiler`` is the checksum of the host compiler's sources; a compiled
    pcc passes the digest of its executable as ``native`` instead.
    """
    path = library_path(target)
    if not path or not (compiler or native):
        return None
    try:
        with open(path, "rb") as stream:
            header = stream.readline(4096)
            fields = header.decode("ascii").rstrip("\n").split("\t")
            if len(fields) != 6 or fields[0] != _SCHEMA or fields[2] != target:
                return None
            if fields[1] != compiler and (not native or native not in fields[3].split(",")):
                return None
            packed = stream.read(int(fields[4]))
        if hashlib.sha256(packed).hexdigest() != fields[5]:
            return None
        index = json.loads(zlib.decompress(packed).decode("ascii"))
        return LibraryObjects(path, len(header) + len(packed), index, fields[1])
    except (OSError, ValueError, zlib.error):
        return None


def write_library(path: str, target: str, compiler: str, natives, files) -> int:
    """Write the ``(directory key, name, packed bytes)`` rows; the file's size.
    ``natives`` are the digests of the compiled pcc that may use it."""
    index: dict = {}
    offset = 0
    for key, name, packed in files:
        index.setdefault(key, []).append([name, offset, len(packed)])
        offset += len(packed)
    table = zlib.compress(json.dumps(index, separators=(",", ":")).encode("ascii"), 9)
    header = "\t".join([
        _SCHEMA, compiler, target, ",".join(natives), str(len(table)), hashlib.sha256(table).hexdigest(),
    ]) + "\n"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temporary = path + "." + str(os.getpid()) + ".tmp"
    with open(temporary, "wb") as stream:
        stream.write(header.encode("ascii"))
        stream.write(table)
        for _key_name, _name, packed in files:
            stream.write(packed)
    os.replace(temporary, path)
    return len(header) + len(table) + offset


def pack(data: bytes) -> bytes:
    return zlib.compress(data, _LEVEL)
