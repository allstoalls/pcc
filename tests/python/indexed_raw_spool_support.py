"""Independent, resource-bounded validation of the opt-in raw-spool receipt.

The wire is the complete unchanged v1 module, not a new partial IR format.
Every function is reconstructed by the existing decoder, and every module's
shared globals, named types and symbol scope are retained for the verifier.
The complete original inputs and emitted objects remain the artifact.
"""

from dataclasses import asdict, dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from pcc.backend import indexed_input_receipts as producer
from pcc.backend import self_backend_indexed_codec as codec
from pcc.backend.self_backend_ir import ParsedModule
from tests.python.indexed_receipt_support import (
    LIMIT, _digest_file, _file_format, _has_local_operand_use, _marker_literal,
    inventory_dump, unique_json, verify_indexed_manifest,
)

MODE = producer.RAW_SPOOL_MODE
_CHUNK = 65536
_FRAME_LIMIT = 8192
_SCHEMA = "pcc.self-backend.indexed-module.v1"
_MAGIC = b"PCCIDXMOD1\n"


@dataclass(frozen=True)
class RawFrame:
    index: int
    name: str
    offset: int
    bytes: int
    sha256: str
    metadata_sha256: str


@dataclass(frozen=True)
class RawModule:
    header: dict
    header_sha256: str
    frames: tuple[RawFrame, ...]
    sha256: str
    identity: tuple
    metadata_bytes: int

    def inventory(self):
        return {"header_sha256": self.header_sha256,
                "functions": [asdict(frame) for frame in self.frames]}


@dataclass(frozen=True)
class RawSpool:
    dump: Path
    binary: Path
    inventory: dict
    retention: dict
    invocation: dict
    link: dict
    input_names: tuple[str, ...]


def _identity(info):
    assert stat.S_ISREG(info.st_mode), "MALFORMED: raw spool file kind"
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _natural(value):
    assert type(value) is int and value >= 0, "MALFORMED: raw wire integer"
    return value


def _canonical_json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")


def _read(stream, size, digest):
    raw = stream.read(size)
    assert len(raw) == size, "MALFORMED: truncated raw input"
    digest.update(raw)
    return raw


def scan_raw_module(path, expected_size, expected_sha256=None, *,
                    frame_limit=None, metadata_limit=LIMIT):
    """Check complete v1 framing and hash without allocating its scalar arenas."""
    before = _identity(path.lstat())
    assert 0 < expected_size <= producer.RAW_MODULE_LIMIT, "OVERSIZE: raw module"
    assert before[2] == expected_size, "IDENTITY_CHANGED: raw module size"
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        assert _identity(os.fstat(stream.fileno())) == before
        assert _read(stream, len(_MAGIC), digest) == _MAGIC, "MALFORMED: raw magic"
        line = stream.readline(32)
        digest.update(line)
        assert line.endswith(b"\n") and line[:-1].isdigit(), "MALFORMED: raw header length"
        length = int(line)
        assert 0 < length <= producer.RAW_HEADER_LIMIT, "OVERSIZE: raw header"
        assert length <= expected_size - stream.tell(), "MALFORMED: raw header extent"
        raw_header = _read(stream, length, digest)
        header = unique_json(raw_header)
        assert isinstance(header, dict) and set(header) == {
            "schema", "scalar_width", "byte_order", "triple", "named_type_bodies",
            "globals", "functions", "total_scalars",
        }, "MALFORMED: raw header"
        assert header["schema"] == _SCHEMA, "MALFORMED: unsupported raw wire"
        assert header["scalar_width"] == 8 and header["byte_order"] == "little"
        assert isinstance(header["triple"], str) and header["triple"]
        assert isinstance(header["globals"], list) and isinstance(header["named_type_bodies"], dict)
        rows = header["functions"]
        assert isinstance(rows, list)
        if frame_limit is None:
            frame_limit = _FRAME_LIMIT
        assert 0 <= frame_limit <= _FRAME_LIMIT and len(rows) <= frame_limit, (
            "OVERSIZE: raw frame inventory"
        )
        assert 0 <= metadata_limit <= LIMIT, "OVERSIZE: raw frame metadata"
        metadata_bytes = 0
        total = _natural(header["total_scalars"])
        assert total <= (expected_size - stream.tell()) // 8
        assert stream.tell() + total * 8 == expected_size, "MALFORMED: raw extent"
        frames, names = [], set()
        remaining = total
        for index, row in enumerate(rows):
            assert isinstance(row, dict)
            name = row.get("name")
            assert isinstance(name, str) and name and name not in names, "AMBIGUOUS: raw function"
            names.add(name)
            arenas = row.get("arenas")
            assert isinstance(arenas, list) and len(arenas) == len(codec._ARENA_FIELDS)
            count = 0
            for entry, field in zip(arenas, codec._ARENA_FIELDS):
                assert isinstance(entry, list) and len(entry) == 2 and entry[0] == field[0], (
                    "MALFORMED: raw arena inventory"
                )
                size = _natural(entry[1])
                assert size <= remaining, "MALFORMED: raw scalar extent"
                remaining -= size
                count += size
            metadata = _canonical_json(row)
            scalar_bytes = count * 8
            assert len(metadata) + scalar_bytes <= producer.RAW_FUNCTION_LIMIT, "OVERSIZE: raw function"
            offset = stream.tell()
            # The two digests have fixed width; precharge the exact JSON
            # representation (including conservative list separators) before
            # reading any payload or retaining this frame's metadata.
            placeholder = RawFrame(index, name, offset, scalar_bytes, "0" * 64, "0" * 64)
            metadata_bytes += len(json.dumps(asdict(placeholder)).encode("utf-8")) + 2
            assert metadata_bytes <= metadata_limit, "OVERSIZE: raw frame metadata"
            frame_digest = hashlib.sha256()
            left = scalar_bytes
            while left:
                raw = _read(stream, min(_CHUNK, left), digest)
                frame_digest.update(raw)
                left -= len(raw)
            frames.append(RawFrame(index, name, offset, scalar_bytes, frame_digest.hexdigest(),
                                   hashlib.sha256(metadata).hexdigest()))
        assert remaining == 0 and stream.tell() == expected_size and not stream.read(1), (
            "MALFORMED: incomplete raw inventory"
        )
        assert _identity(os.fstat(stream.fileno())) == before
    assert _identity(path.lstat()) == before, "IDENTITY_CHANGED: raw input during read"
    if expected_sha256 is not None:
        assert digest.hexdigest() == expected_sha256, "IDENTITY_CHANGED: raw ordered digest"
    return RawModule(header, hashlib.sha256(raw_header).hexdigest(), tuple(frames),
                     digest.hexdigest(), before, metadata_bytes)


def read_raw_spool(dump, record, binary, read_bounded, *, expected_target=None, expected_passes=()):
    assert record.get("indexed_retention_format") == MODE
    files = inventory_dump(dump, raw_spool=True)
    assert "indexed-capture-failed" not in files, "MISSING: poisoned raw spool"
    assert "invocation.json" in files and "link.json" in files, "MISSING: raw spool completion"
    sizes = {name: path.stat().st_size for name, path in files.items()}
    json_names = [name for name in files if name.endswith(".json")]
    input_names = [name for name in files if name.endswith(".pidx")]
    output_names = [name for name in files if re.fullmatch(r"self_backend_output_[0-9]+\.(pco|s)", name)]
    assert set(files) == set(json_names + input_names + output_names), "MALFORMED: raw spool files"
    for names, item_limit, total_limit in (
        (json_names, LIMIT, LIMIT),
        (input_names, producer.RAW_MODULE_LIMIT, producer.RAW_INPUT_LIMIT),
        (output_names, producer.RAW_OUTPUT_MODULE_LIMIT, producer.RAW_OUTPUT_LIMIT),
    ):
        assert all(0 < sizes[name] <= item_limit for name in names), "OVERSIZE: raw spool item"
        assert sum(sizes[name] for name in names) <= total_limit, "OVERSIZE: raw spool aggregate"
    documents, hashes, headers, modules = {}, {}, {}, {}
    # Precharge the bounded file table and outer envelope. Module and frame
    # rows draw down one invocation-wide metadata and count budget, not one
    # fresh allowance per input. Final wrapper size is checked separately.
    placeholder = {"schema": "pcc.indexed-input-retention.raw-spool.v1",
                   "invocation": record["indexed_input_invocation"],
                   "files": [{"name": name, "bytes": sizes[name], "sha256": "0" * 64,
                              "format": _file_format(name)} for name in sorted(files)],
                   "modules": []}
    remaining_metadata = LIMIT - len(json.dumps(placeholder).encode("utf-8"))
    remaining_frames = _FRAME_LIMIT
    assert remaining_metadata >= 0, "OVERSIZE: raw spool metadata"
    for name in sorted(files):
        if name in json_names:
            raw, hashes[name] = read_bounded(files[name], sizes[name])
            documents[name] = unique_json(raw)
        elif name in input_names:
            module_placeholder = {"name": name, "header_sha256": "0" * 64, "functions": []}
            remaining_metadata -= len(json.dumps(module_placeholder).encode("utf-8")) + 2
            assert remaining_metadata >= 0, "OVERSIZE: raw spool metadata"
            module = scan_raw_module(files[name], sizes[name],
                                     frame_limit=remaining_frames, metadata_limit=remaining_metadata)
            remaining_frames -= len(module.frames)
            remaining_metadata -= module.metadata_bytes
            hashes[name] = module.sha256
            headers[name] = {key: module.header[key] for key in ("schema", "triple")}
            modules[name] = module.inventory()
            del module
        else:
            hashes[name] = _digest_file(files[name], sizes[name])
    invocation, link, ordered = verify_indexed_manifest(
        files, sizes, hashes, documents, record, binary, headers.__getitem__,
        expected_target, expected_passes, raw_spool=True,
    )
    assert len({hashes[name] for name in ordered}) == len(ordered), "AMBIGUOUS: duplicate raw module"
    retention = {"schema": "pcc.indexed-input-retention.raw-spool.v1",
                 "invocation": record["indexed_input_invocation"],
                 "files": [{"name": name, "bytes": sizes[name], "sha256": hashes[name],
                            "format": _file_format(name)} for name in sorted(files)],
                 "modules": [{"name": name, **modules[name]} for name in ordered]}
    assert len(_canonical_json(retention)) <= LIMIT, "OVERSIZE: raw spool metadata"
    return RawSpool(dump, binary, hashes, retention, invocation, link, tuple(ordered))


def _write_fragment(path, header, source=None, frame=None, identity=None):
    raw = _canonical_json(header)
    prefix = _MAGIC + str(len(raw)).encode("ascii") + b"\n" + raw
    size = len(prefix) + (frame.bytes if frame is not None else 0)
    assert size <= producer.RAW_FUNCTION_LIMIT, "OVERSIZE: raw decode fragment"
    with path.open("xb") as writer:
        writer.write(prefix)
        if frame is not None:
            assert _identity(source.lstat()) == identity
            with source.open("rb") as reader:
                assert _identity(os.fstat(reader.fileno())) == identity
                reader.seek(frame.offset)
                digest = hashlib.sha256()
                left = frame.bytes
                while left:
                    data = _read(reader, min(left, _CHUNK), digest)
                    writer.write(data)
                    left -= len(data)
                assert _identity(os.fstat(reader.fileno())) == identity
            assert digest.hexdigest() == frame.sha256, "IDENTITY_CHANGED: raw function payload"
            assert _identity(source.lstat()) == identity
    return codec.decode_indexed_module_file(str(path), max_bytes=producer.RAW_FUNCTION_LIMIT)


def _stackmap_digest(plan):
    data = {key: getattr(plan, key) for key in (
        "function_name", "function_id", "frame_size", "end_label", "block_entry_labels",
        "instruction_suffix_labels", "terminator_prefix_labels", "target",
    )}
    data["records"] = [asdict(record) for record in plan.diagnostic_records()]
    return hashlib.sha256(_canonical_json(data)).hexdigest()


def _symbol_digest(symbols):
    context = symbols.type_context
    data = {"internal_prefix": symbols.internal_prefix,
            "defined_symbols": sorted(symbols.defined_symbols),
            "internal_symbols": sorted(symbols.internal_symbols),
            "thread_local_symbols": sorted(symbols.thread_local_symbols),
            "target_triple": symbols.target_triple,
            "local_external_symbols": sorted(symbols.local_external_symbols),
            "low_alignments": symbols.low_alignments,
            "named_type_bodies": context.named_type_bodies if context else None,
            "context_target": context.target_triple if context else None}
    return hashlib.sha256(_canonical_json(data)).hexdigest()


def verify_raw_two_root(spool, marker, opposite, source_sha256):
    """Apply the same full-module IR, stackmap and two-root semantic checks.

    Raw bytes are reread and authenticated. No global or function is omitted,
    and only fresh diagnostic copies are prepared. The exact existing probe
    predicate is used on the unique corresponding function's unprepared data.
    """
    from pcc.backend.self_backend_module_symbols import prepare_module_symbols
    from pcc.backend.self_backend_prepare import prepare_parsed_module_for_target
    from pcc.backend.self_backend_precise_stackmaps import build_stack_map_plans
    from pcc.backend.self_backend_verify import verify_parsed_module
    from pcc.backend.self_backend_x86_64_linux import _aggregate_returned_indirect
    from tests.python.two_root_indexed_lifecycle_support import _Graph, _assert_probe

    wanted = (marker.encode("utf-8"), marker.encode("utf-8") + b"\0")
    unwanted = (opposite.encode("utf-8"), opposite.encode("utf-8") + b"\0")
    selected, probes, module_results = [], [], []
    files = {row["name"]: row for row in spool.retention["files"]}
    with TemporaryDirectory(prefix="pcc-raw-spool-verify-") as temporary:
        folder = Path(temporary)
        for index, name in enumerate(spool.input_names):
            source = spool.dump / name
            wire = scan_raw_module(source, files[name]["bytes"], spool.inventory[name])
            assert {"name": name, **wire.inventory()} == spool.retention["modules"][index]
            header = dict(wire.header)
            header["functions"] = []
            header["total_scalars"] = 0
            glob_path = folder / "globals.pidx"
            shared = _write_fragment(glob_path, header)
            try:
                # This independently validates all shared declarations even
                # for a module with no functions. No fragment may invent its
                # own globals/type context, or change the complete symbols.
                assert not shared.functions
                verify_parsed_module(shared)
                matches = [g for g in shared.globals_ if _marker_literal(g, wanted) is not None]
                assert len(matches) <= 1, "AMBIGUOUS: program IR marker"
                if matches:
                    assert sum(g.name == matches[0].name for g in shared.globals_) == 1, (
                        "AMBIGUOUS: marker local definition"
                    )
                assert all(_marker_literal(g, unwanted) is None for g in shared.globals_), (
                    "wrong two-root executable IR source"
                )
                declarations = [SimpleNamespace(name=row["name"], is_global=row["is_global"],
                                type_context=shared.type_context) for row in wire.header["functions"]]
                symbols = prepare_module_symbols("", list(shared.globals_), declarations, shared.triple,
                                                 local_external_symbols=shared.local_external_symbols)
                symbol_sha = _symbol_digest(symbols)
                plan_sha = hashlib.sha256()
                used_marker = False
                for frame in wire.frames:
                    row = wire.header["functions"][frame.index]
                    assert hashlib.sha256(_canonical_json(row)).hexdigest() == frame.metadata_sha256
                    header = dict(wire.header)
                    header["functions"] = [row]
                    header["globals"] = []
                    header["total_scalars"] = frame.bytes // 8
                    path = folder / "function.pidx"
                    fragment = _write_fragment(path, header, source, frame, wire.identity)
                    plans = ()
                    try:
                        assert not fragment.globals_ and len(fragment.functions) == 1
                        assert fragment.triple == shared.triple
                        assert fragment.type_context.named_type_bodies == shared.type_context.named_type_bodies
                        function = fragment.functions[0]
                        assert function.name == frame.name and function.is_global == row["is_global"]
                        function.type_context = shared.type_context
                        module = ParsedModule(shared.triple, shared.globals_, (function,),
                                              shared.type_context, shared.local_external_symbols)
                        if matches and _has_local_operand_use(module, "@" + matches[0].name):
                            used_marker = True
                        if function.name.endswith("_probe"):
                            graph = _Graph(module, function)
                            fail_name = function.name[:-5] + "fail"
                            if any(call.symbol == fail_name and not call.indirect for call in graph.calls):
                                _assert_probe(graph)
                                probes.append((index, frame.index))
                            del graph
                        prepared = prepare_parsed_module_for_target(
                            module, aggregate_returned_indirect=_aggregate_returned_indirect,
                        )
                        plans = build_stack_map_plans(prepared.functions, prepared.globals_,
                                                      target="x86_64-linux")
                        assert len(plans) == 1, "missing function stackmap plan"
                        plan_sha.update(bytes.fromhex(_stackmap_digest(plans[0])))
                    finally:
                        for plan in plans:
                            if plan.packed_records is not None:
                                plan.packed_records.close()
                        for function in fragment.functions:
                            function.indexed_kernel.close_native_tables()
                        path.unlink()
                if matches:
                    assert used_marker, "MISSING: marker has no local function use"
                    selected.append(index)
                module_results.append({"index": index, "functions": len(wire.frames),
                                       "symbols_sha256": symbol_sha,
                                       "stackmap_plans_sha256": plan_sha.hexdigest()})
            finally:
                glob_path.unlink()
            assert _identity(source.lstat()) == wire.identity
        assert len(selected) == 1, "MISSING or AMBIGUOUS: program marker"
        assert spool.invocation["modules"][selected[0]]["source_sha256"] == source_sha256
        assert len(probes) == 1 and probes[0][0] == selected[0], "expected exactly one corresponding probe"
    # Detect changed metadata, output or input bytes during semantic replay.
    assert set(inventory_dump(spool.dump, raw_spool=True)) == set(files)
    for name, row in files.items():
        assert row["sha256"] == _digest_file(spool.dump / name, row["bytes"])
    assert spool.link["binary_sha256"] == _digest_file(spool.binary, spool.link["binary_bytes"])
    return {"selected_module": selected[0], "probe_function": probes[0][1],
            "modules": module_results}


@dataclass(frozen=True)
class RawTwoRootInput:
    spool: RawSpool
    marker: str
    opposite: str
    source_sha256: str


_MARKERS = {
    "TWO_ROOT_CLEANUP_EXCEPTION_OK": "TWO_ROOT_TRACING_CLEANUP_OK",
    "TWO_ROOT_TRACING_CLEANUP_OK": "TWO_ROOT_CLEANUP_EXCEPTION_OK",
}


def raw_spool_evidence(dump, record, source, binary, archive, read_bounded, check,
                       *, expected_target=None, expected_marker=None):
    """Complete evidence only after independent full data and IR verification."""
    from tests.python.indexed_receipt_support import indexed_evidence_shell
    from tests.python.two_root_lifecycle_support import assert_compiler_two_root_error_edge

    marker = record["indexed_stream_marker"]
    assert marker in _MARKERS and (expected_marker is None or marker == expected_marker)
    assert check is assert_compiler_two_root_error_edge, "raw spool requires the two-root verifier"
    observed = {"source_sha256": _digest_file(source, source.stat().st_size),
                "runtime_sha256": _digest_file(archive, archive.stat().st_size)}
    assert all(record[key] == value for key, value in observed.items()), (
        "IDENTITY_CHANGED: source or runtime changed"
    )
    captured = read_raw_spool(dump, record, binary, read_bounded, expected_target=expected_target)
    semantic = check(RawTwoRootInput(captured, marker, _MARKERS[marker], record["source_sha256"]))
    evidence = indexed_evidence_shell(record, selected_required=False)
    evidence.update(schema="pcc.observed-executable-indexed-input.v2",
                    representation="indexed-raw-spool",
                    scope="same-invocation complete raw inputs and emitted objects; independently verified function semantics and actual link identity",
                    limits_bytes={"module": producer.RAW_MODULE_LIMIT,
                                  "total_observed_ir": producer.RAW_INPUT_LIMIT,
                                  "header": producer.RAW_HEADER_LIMIT,
                                  "function": producer.RAW_FUNCTION_LIMIT,
                                  "json_with_metadata": LIMIT,
                                  "output_module": producer.RAW_OUTPUT_MODULE_LIMIT,
                                  "total_emitted_output": producer.RAW_OUTPUT_LIMIT},
                    observed_identity=observed, binary_sha256=captured.link["binary_sha256"],
                    retention=captured.retention, observed_dump_sha256=captured.inventory,
                    semantic=semantic, frame_inventory_limit=_FRAME_LIMIT)
    assert len(json.dumps(evidence).encode("utf-8")) + 1 <= LIMIT, "OVERSIZE: raw spool evidence JSON"
    return evidence
