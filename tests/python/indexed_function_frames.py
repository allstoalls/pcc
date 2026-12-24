"""Test-only framing controls for the existing compact indexed wire.

These probes do not produce a complete-invocation receipt. The ordinary
decoder and qualifying consumers are unchanged. A fragment is constructed
only to compare one decoded function with the original complete module.
"""

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import stat

from pcc.backend import self_backend_indexed_codec as codec
from pcc.backend.indexed_header_pack import unpack_indexed_header
from tests.python.indexed_receipt_support import LIMIT, unique_json


_CHUNK = 65536
_MAGIC = b"PCCIDXMOD1\n"
_COMPACT = "pcc.self-backend.indexed-module.v4"
_PROJECTED = "pcc.self-backend.indexed-module.v5"
_PACKED = "pcc.self-backend.indexed-module.v6"


@dataclass(frozen=True)
class FunctionFrame:
    index: int
    offset: int
    encoded_bytes: int
    scalar_count: int
    sha256: str


@dataclass(frozen=True)
class CompactFrames:
    header: dict
    frames: tuple[FunctionFrame, ...]
    identity: tuple
    size: int
    sha256: str


def _identity(info):
    assert stat.S_ISREG(info.st_mode), "not a regular compact input"
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _natural(value):
    assert type(value) is int and value >= 0, "invalid compact integer"
    return value


def _read(stream, size, digest):
    raw = stream.read(size)
    assert len(raw) == size, "truncated compact input"
    digest.update(raw)
    return raw


def scan_compact_frames(path: Path, expected_size: int, expected_sha256: str,
                        *, max_bytes: int = LIMIT) -> CompactFrames:
    """Independently check spans and hash an already bounded v4-v6 file.

    Full decoded-work and encoded-file limits remain those of the old
    complete-module contract. Span validation is not kernel validation.
    """
    before = _identity(path.lstat())
    assert 0 < expected_size <= max_bytes <= LIMIT, "compact file size limit"
    assert before[2] == expected_size, "compact input size changed"
    complete = hashlib.sha256()
    with path.open("rb") as stream:
        assert _identity(os.fstat(stream.fileno())) == before
        assert _read(stream, len(_MAGIC), complete) == _MAGIC
        line = stream.readline(32)
        complete.update(line)
        assert line.endswith(b"\n") and line[:-1].isdigit(), "invalid compact header length"
        size = int(line)
        assert 0 < size <= expected_size - stream.tell(), "compact header size limit"
        raw = _read(stream, size, complete)
        header = unique_json(raw)
        assert isinstance(header, dict)
        if header.get("schema") == _PACKED:
            assert set(header) == {"schema", "triple", "raw_header_bytes", "packed_header_bytes"}
            packed_size = _natural(header["packed_header_bytes"])
            raw_size = _natural(header["raw_header_bytes"])
            assert 0 < packed_size < raw_size <= codec._COMPACT_DECODED_LIMIT
            assert packed_size <= expected_size - stream.tell()
            envelope = header
            packed = _read(stream, packed_size, complete)
            raw = unpack_indexed_header(packed, raw_size, codec._COMPACT_DECODED_LIMIT)
            header = unique_json(raw)
            assert isinstance(header, dict)
            assert header.get("schema") == _PROJECTED and header.get("triple") == envelope["triple"]
        assert header.get("schema") in (_COMPACT, _PROJECTED), "not compact wire"
        assert header.get("scalar_width") == 8 and header.get("byte_order") == "little"
        assert "source_debug" not in header
        rows = header.get("functions")
        assert isinstance(rows, list) and isinstance(header.get("globals"), list)
        assert len(raw) <= codec._COMPACT_DECODED_LIMIT
        remaining_scalars = (codec._COMPACT_DECODED_LIMIT - len(raw)) // 8
        frames, names = [], set()
        for index, row in enumerate(rows):
            assert isinstance(row, dict)
            name = row.get("name")
            assert isinstance(name, str) and name and name not in names, "duplicate compact function"
            names.add(name)
            arenas = row.get("arenas")
            assert isinstance(arenas, list) and len(arenas) == len(codec._ARENA_FIELDS)
            scalars, encoded = 0, 0
            for arena_index, entry in enumerate(arenas):
                assert isinstance(entry, list) and len(entry) == 2
                count, length = map(_natural, entry)
                assert count <= remaining_scalars, "compact decoded size limit"
                remaining_scalars -= count
                wire_count = count
                if header["schema"] == _PROJECTED and arena_index == codec._VALUE_SCALARS_WIRE_INDEX:
                    assert count % 8 == 0, "invalid projected extent"
                    wire_count = count // 8 * 5
                assert wire_count <= length <= wire_count * 10, "invalid compact arena extent"
                scalars += count
                encoded += length
            offset = stream.tell()
            assert encoded <= expected_size - offset, "truncated compact function"
            digest = hashlib.sha256()
            left = encoded
            while left:
                chunk = _read(stream, min(left, _CHUNK), complete)
                digest.update(chunk)
                left -= len(chunk)
            frames.append(FunctionFrame(index, offset, encoded, scalars, digest.hexdigest()))
        # No acceptance of a prefix, duplicate extent, or unaccounted bytes.
        assert sum(frame.scalar_count for frame in frames) == _natural(header.get("total_scalars"))
        assert stream.tell() == expected_size and not stream.read(1), "compact trailing bytes"
        assert _identity(os.fstat(stream.fileno())) == before
    assert _identity(path.lstat()) == before, "compact input changed"
    assert complete.hexdigest() == expected_sha256, "compact ordered digest changed"
    return CompactFrames(header, tuple(frames), before, expected_size, complete.hexdigest())


def decode_function_probe(path: Path, inventory: CompactFrames, index: int, destination: Path):
    """Reframe one verified slice as an ordinary v4/v5 diagnostic module.

    Keep exact shared global/type metadata, original function row, and exact
    arena bytes. This does *not* assert completeness of a program or substitute
    for complete-module decode/validation of the input.
    """
    assert _identity(path.lstat()) == inventory.identity, "compact input changed"
    frame = inventory.frames[index]
    assert frame.index == index
    header = dict(inventory.header)
    header["functions"] = [inventory.header["functions"][index]]
    header["total_scalars"] = frame.scalar_count
    raw = json.dumps(header, sort_keys=True, separators=(",", ":")).encode("utf-8")
    prefix = _MAGIC + str(len(raw)).encode("ascii") + b"\n" + raw
    assert len(prefix) + frame.encoded_bytes <= LIMIT, "function probe encoded size limit"
    assert len(raw) + frame.scalar_count * 8 <= codec._COMPACT_DECODED_LIMIT
    digest = hashlib.sha256()
    with path.open("rb") as reader, destination.open("xb") as writer:
        assert _identity(os.fstat(reader.fileno())) == inventory.identity
        reader.seek(frame.offset)
        left = frame.encoded_bytes
        writer.write(prefix)
        while left:
            raw = reader.read(min(left, _CHUNK))
            assert raw, "truncated compact frame"
            digest.update(raw)
            writer.write(raw)
            left -= len(raw)
        assert _identity(os.fstat(reader.fileno())) == inventory.identity
    assert _identity(path.lstat()) == inventory.identity
    assert digest.hexdigest() == frame.sha256, "compact frame digest changed"
    return codec.decode_indexed_module_file(str(destination), max_bytes=LIMIT)


def canonical_function_digest(function):
    """Canonical metadata plus the exact logical i64 arena sequences."""
    kernel = function.indexed_kernel
    raw = json.dumps(codec._function_to_wire(function, kernel), sort_keys=True,
                     separators=(",", ":")).encode("utf-8")
    digest = hashlib.sha256()
    digest.update(len(raw).to_bytes(8, "little") + raw)
    for _name, arena in codec._kernel_arenas(kernel):
        # Canonical SLEB uniquely represents each signed value. Retain its
        # extent and the full count, including the three v5 projected columns.
        packed = arena.pack_sleb_bytes()
        digest.update(len(arena).to_bytes(8, "little") + len(packed).to_bytes(8, "little"))
        digest.update(packed)
    return digest.hexdigest()
