"""Raw-spool receipts remain fail closed without weakening legacy modes."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path

import pytest

from pcc.backend import indexed_input_receipts as producer
from pcc.backend import self_backend_indexed_codec as codec
from pcc.backend.self_backend_ir import GlobalDef, ParsedModule, TypeDesc
from pcc.backend.self_backend_parse import parse_self_backend_module
from scripts import ci_native_object_regressions as gate
from tests.python import indexed_raw_spool_support as spool
from tests.python import indexed_receipt_support as indexed
from tests.python import owned_regression_support as support
from tests.python.test_indexed_input_receipts import module, setup
from tests.python.test_two_root_indexed_lifecycle_support import _module, _raw
from tests.python.two_root_lifecycle_support import assert_compiler_two_root_error_edge
from tests.test_ci_native_object_regressions import _program_ir
from tests.test_indexed_executable_receipts import _encode, _inputs, _publish, _sha, _write_json


MARKER = "TWO_ROOT_CLEANUP_EXCEPTION_OK"
TARGET = "x86_64-unknown-linux-gnu"


def _program(tmp_path, monkeypatch, *, marker=MARKER, fault=None, name="witness"):
    roots = _module(monkeypatch, fault=fault)
    marked = parse_self_backend_module('target triple = "' + TARGET + '"\n' + _program_ir(marker))
    for function in marked.functions:
        codec.get_indexed_function_kernel(function)
    combined = replace(roots, globals_=roots.globals_ + marked.globals_,
                       functions=roots.functions + marked.functions)
    return _raw(tmp_path, combined, name)


def _publish_raw(args, raw_modules):
    dump, record, source, binary, _archive = args
    _publish(dump, raw_modules, source, binary)
    for filename, schema in (("invocation.json", "pcc.indexed-input-invocation.v2"),
                             ("link.json", "pcc.indexed-input-link.v2")):
        path = dump / filename
        value = json.loads(path.read_text())
        value.update(schema=schema, mode=producer.RAW_SPOOL_MODE)
        _write_json(path, value)
    record["indexed_retention_format"] = producer.RAW_SPOOL_MODE
    record["indexed_stream_marker"] = MARKER


def _fixture(tmp_path, monkeypatch):
    args = _inputs(tmp_path)
    for path in args[0].iterdir():
        path.unlink()
    dep = _encode(tmp_path, _program_ir("unrelated dependency"))
    program = _program(tmp_path, monkeypatch)
    _publish_raw(args, [dep, program])
    return args, dep, program


def _record(args):
    support._record_observed_ir_dump(args[0], assert_compiler_two_root_error_edge,
                                     *args[1:], completed=True, selected_required=False)
    args[1]["binary_sha256"] = gate.sha(args[3])
    return json.loads((args[2].parent / "executable-ir-dump.json").read_text())


def _read(args):
    return spool.read_raw_spool(args[0], args[1], args[3], support._read_bounded_dump,
                                expected_target=TARGET)


def test_raw_spool_outer_replays_complete_ir_and_exact_frames(tmp_path, monkeypatch):
    args, _dep, _program_bytes = _fixture(tmp_path, monkeypatch)
    evidence = _record(args)
    assert evidence["qualification"] == "NOT_ASSESSED"
    assert evidence["producer_completeness"] == evidence["all_modules_captured"] == "LINK_BOUND"
    assert evidence["semantic"]["selected_module"] == 1
    assert len(evidence["semantic"]["modules"]) == 2
    assert all("base64" not in row for row in evidence["retention"]["files"])
    for row in evidence["retention"]["files"]:
        raw = (args[0] / row["name"]).read_bytes()
        assert row["bytes"] == len(raw) and row["sha256"] == _sha(raw)
    for module in evidence["retention"]["modules"]:
        raw = (args[0] / module["name"]).read_bytes()
        for index, frame in enumerate(module["functions"]):
            assert frame["index"] == index
            assert frame["sha256"] == _sha(raw[frame["offset"]:frame["offset"] + frame["bytes"]])
    assert gate.verify_raw_two_root_ir(tmp_path, args[1], "two-root-cleanup", TARGET) == evidence


@pytest.mark.parametrize("mutation", [
    "missing", "extra", "truncated", "reordered", "output", "link", "poison", "mode",
])
def test_raw_spool_rejects_dropped_extra_changed_and_misordered_bytes(tmp_path, monkeypatch, mutation):
    args, _dep, _program_bytes = _fixture(tmp_path, monkeypatch)
    captured = _read(args)
    path = args[0] / captured.input_names[1]
    if mutation == "missing":
        path.unlink()
    elif mutation == "extra":
        (args[0] / "unclaimed.pidx").write_bytes(path.read_bytes())
    elif mutation == "truncated":
        path.write_bytes(path.read_bytes()[:-1])
    elif mutation == "reordered":
        frames = captured.retention["modules"][1]["functions"]
        data = path.read_bytes()
        changed = data[:frames[0]["offset"]] + b"".join(
            data[frame["offset"]:frame["offset"]+frame["bytes"]] for frame in reversed(frames)
        )
        assert changed != data and len(changed) == len(data)
        path.write_bytes(changed)
    elif mutation == "output":
        p = args[0] / "self_backend_output_1.pco"
        p.write_bytes(p.read_bytes() + b"x")
    elif mutation == "link":
        p = args[0] / "link.json"
        value = json.loads(p.read_text())
        value["modules"].reverse()
        _write_json(p, value)
    elif mutation == "poison":
        (args[0] / "indexed-capture-failed").write_bytes(b"failure")
    else:
        p = args[0] / "invocation.json"
        value = json.loads(p.read_text())
        value["mode"] = "compact"
        _write_json(p, value)
    with pytest.raises((AssertionError, ValueError)):
        _read(args)


def test_raw_spool_duplicate_module_rejected_even_with_matching_hashes(tmp_path, monkeypatch):
    args, _dep, program = _fixture(tmp_path, monkeypatch)
    _publish_raw(args, [program, program])
    with pytest.raises(AssertionError, match="duplicate raw module"):
        _read(args)


@pytest.mark.parametrize("mutation", ["duplicate", "count", "order", "oversize", "truncated"])
def test_raw_scan_rejects_structural_corruption_with_rebound_hashes(tmp_path, monkeypatch, mutation):
    args, dep, program = _fixture(tmp_path, monkeypatch)
    path = args[0] / "self_backend_input_1.pidx"
    with path.open("rb") as stream:
        magic = stream.readline()
        header = json.loads(stream.read(int(stream.readline())))
        payload = stream.read()
    if mutation == "duplicate":
        header["functions"][1]["name"] = header["functions"][0]["name"]
    elif mutation == "count":
        header["total_scalars"] += 1
    elif mutation == "order":
        header["functions"][0]["arenas"].reverse()
    elif mutation == "oversize":
        header["functions"][0]["arenas"][0][1] = producer.RAW_FUNCTION_LIMIT
    else:
        payload = payload[:-1]
    body = json.dumps(header, sort_keys=True).encode()
    wrong = magic + str(len(body)).encode() + b"\n" + body + payload
    assert wrong != program
    _publish_raw(args, [dep, wrong])
    with pytest.raises((AssertionError, ValueError)):
        _read(args)


def test_outer_raw_spool_rejects_forged_function_inventory(tmp_path, monkeypatch):
    args, _dep, _program_bytes = _fixture(tmp_path, monkeypatch)
    evidence = _record(args)
    evidence["retention"]["modules"][1]["functions"][0]["sha256"] = "0" * 64
    path = tmp_path / "executable-ir-dump.json"
    _write_json(path, evidence)
    args[1]["executable_ir_dump_evidence"]["sha256"] = gate.sha(path)
    with pytest.raises(AssertionError, match="replayed evidence"):
        gate.verify_raw_two_root_ir(tmp_path, args[1], "two-root-cleanup", TARGET)


def test_raw_spool_repeats_probe_even_with_all_input_hashes_rebound(tmp_path, monkeypatch):
    args, dep, _program_bytes = _fixture(tmp_path, monkeypatch)
    evidence = _record(args)
    wrong = _program(tmp_path, monkeypatch, fault="map_count", name="wrong")
    _publish_raw(args, [dep, wrong])
    captured = _read(args)
    evidence["retention"] = captured.retention
    evidence["observed_dump_sha256"] = captured.inventory
    args[1]["observed_ir_dump_sha256"] = args[1]["executable_input_ir"] = captured.inventory
    path = tmp_path / "executable-ir-dump.json"
    _write_json(path, evidence)
    args[1]["executable_ir_dump_evidence"]["sha256"] = gate.sha(path)
    with pytest.raises((AssertionError, ValueError), match="map"):
        gate.verify_raw_two_root_ir(tmp_path, args[1], "two-root-cleanup", TARGET)


@pytest.mark.parametrize("limit", ["RAW_MODULE_LIMIT", "RAW_INPUT_LIMIT", "RAW_OUTPUT_LIMIT"])
def test_raw_spool_resource_limits_precede_any_decode(tmp_path, monkeypatch, limit):
    args, _dep, _program_bytes = _fixture(tmp_path, monkeypatch)
    monkeypatch.setattr(producer, limit, 1)
    monkeypatch.setattr(spool, "scan_raw_module", lambda *a, **k: pytest.fail("oversize reached decoder"))
    with pytest.raises(AssertionError, match="OVERSIZE"):
        _read(args)


def test_raw_spool_producer_retains_large_v1_input_and_actual_output(tmp_path, monkeypatch):
    monkeypatch.setenv(producer.RAW_SPOOL_ENV, producer.RAW_SPOOL_MODE)
    dump, sources, names, contexts = setup(tmp_path, monkeypatch, 2)
    # This is a capture capacity fixture, not a program claiming execution.
    wide = ParsedModule(TARGET, (GlobalDef("big", TypeDesc("int", width=8),
                              "x" * (producer.LIMIT + 32), False, False),), ())
    artifacts = []
    for index, parsed in ((1, wide), (0, module())):
        capture = producer.begin_capture(parsed, contexts[index], [])
        assert capture is not None
        assert capture["representation"] == "pcc.self-backend.indexed-module.v1"
        if index:
            assert capture["input"]["bytes"] > producer.LIMIT
        output = tmp_path / (str(index) + ".pco")
        output.write_bytes(bytes([index]) * 50)
        producer.finish_capture(capture, str(output), "PCO")
        artifacts.append((names[index], "PCO", str(output)))
    artifacts.reverse()
    link = producer.prepare_link(artifacts)
    assert link is not None and link["mode"] == producer.RAW_SPOOL_MODE
    binary = tmp_path / "linked"
    binary.write_bytes(b"host-only linking identity")
    producer.finish_link(link, artifacts, str(binary))
    assert json.loads((dump / "link.json").read_text())["binary_sha256"] == _sha(binary.read_bytes())
    # Raw snapshot integrity is checked around the actual output link match.
    p = dump / "self_backend_input_1.pidx"
    p.write_bytes(p.read_bytes()[:-1] + b"z")
    assert producer.prepare_link(artifacts) is None
    assert (dump / "indexed-capture-failed").is_file()


def test_raw_spool_producer_never_widens_legacy_invocation(tmp_path, monkeypatch):
    dump, _sources, _names, contexts = setup(tmp_path, monkeypatch)
    monkeypatch.setenv(producer.RAW_SPOOL_ENV, producer.RAW_SPOOL_MODE)
    assert producer.begin_capture(module(), contexts[0], []) is None
    assert (dump / "indexed-capture-failed").is_file()



def test_raw_frame_budget_is_aggregate_across_modules(tmp_path, monkeypatch):
    args, _dep, _program_bytes = _fixture(tmp_path, monkeypatch)
    captured = _read(args)
    counts = [len(row["functions"]) for row in captured.retention["modules"]]
    assert all(counts)
    # Each input alone fits this budget; their combined inventory does not.
    monkeypatch.setattr(spool, "_FRAME_LIMIT", max(counts))
    with pytest.raises(AssertionError, match="OVERSIZE: raw frame inventory"):
        _read(args)


def test_raw_frame_metadata_precharged_before_payload_read(tmp_path, monkeypatch):
    args, _dep, _program_bytes = _fixture(tmp_path, monkeypatch)
    captured = _read(args)
    source = args[0] / captured.input_names[1]
    original = spool._read
    offsets = []
    def observe(stream, size, digest):
        offsets.append(stream.tell())
        return original(stream, size, digest)
    monkeypatch.setattr(spool, "_read", observe)
    with pytest.raises(AssertionError, match="OVERSIZE: raw frame metadata"):
        spool.scan_raw_module(source, source.stat().st_size, metadata_limit=1)
    # Only the magic and bounded JSON header were read. No arena payload.
    assert len(offsets) == 2


def test_raw_outer_requires_explicit_representation_receipt(tmp_path, monkeypatch):
    args, _dep, _program_bytes = _fixture(tmp_path, monkeypatch)
    _record(args)
    del args[1]["executable_input_representation"]
    with pytest.raises(AssertionError, match="missing raw spool representation"):
        gate.verify_raw_two_root_ir(tmp_path, args[1], "two-root-cleanup", TARGET)


def _large_producer_transport(tmp_path, monkeypatch, count):
    """Drive the real capture/link protocol. Payloads test transport, not native execution."""
    args = _inputs(tmp_path)
    dump, record, source, binary, archive = args
    for path in dump.iterdir():
        path.unlink()
    record.update(indexed_retention_format=producer.RAW_SPOOL_MODE, indexed_stream_marker=MARKER)
    monkeypatch.setenv(producer.RAW_SPOOL_ENV, producer.RAW_SPOOL_MODE)
    monkeypatch.setenv("PCC_DEBUG_SELF_IR_DUMP_DIR", str(dump))
    monkeypatch.setenv("PCC_DEBUG_SELF_IR_INVOCATION", record["indexed_input_invocation"])
    sources = []
    names = []
    for index in range(count):
        path = source if index == count - 1 else tmp_path / f"dep_{index}.py"
        if path != source:
            path.write_text(f"value = {index}\n")
        sources.append(str(path))
        names.append("program" if path == source else f"dependency{index}")
    invocation = producer.begin_invocation(sources, names)
    assert invocation is not None and invocation["count"] == count
    manifest = tmp_path / "worker.manifest"
    manifest.write_text("test global coordinator assignment")
    producer.attach_manifest(str(manifest), invocation, list(range(count)))
    program = tmp_path / "selected.pidx"
    program.write_bytes(_program(tmp_path, monkeypatch, name="selected-program"))
    artifacts = []
    # Capture out of order, then link in coordinator-global order.
    for index in reversed(range(count)):
        context = producer.worker_context(str(manifest), index, names[index], sources[index])
        assert context is not None
        parsed = codec.decode_indexed_module_file(str(program)) if index == count - 1 else module(index)
        capture = producer.begin_capture(parsed, context, [])
        assert capture is not None, list(dump.iterdir())
        output = tmp_path / f"output_{index}.pco"
        output.write_bytes(b"host-only protocol payload " + str(index).encode())
        producer.finish_capture(capture, str(output), "PCO")
        assert not (dump / "indexed-capture-failed").exists()
        assert not (dump / ".capture-lock").exists()
        assert not any(item.name.endswith(".partial") for item in dump.iterdir())
        artifacts.append((names[index], "PCO", str(output)))
        for function in parsed.functions:
            function.indexed_kernel.close_native_tables()
    artifacts.reverse()
    assert len(list(dump.iterdir())) == 4 * count + 1
    link = producer.prepare_link(artifacts)
    assert link is not None
    producer.finish_link(link, artifacts, str(binary))
    assert len(list(dump.iterdir())) == 4 * count + 2
    return args, artifacts


@pytest.mark.parametrize("count", [34, 64])
def test_raw_transport_larger_inventory_full_ordered_replay(tmp_path, monkeypatch, count):
    seen = []
    original = producer._entries

    def observe(directory):
        names = original(directory)
        seen.append((len(names), ".capture-lock" in names))
        return names

    monkeypatch.setattr(producer, "_entries", observe)
    args, _artifacts = _large_producer_transport(tmp_path, monkeypatch, count)
    assert max(number for number, _ in seen) == 4 * count + 1
    assert any(number == 4 * count + 1 and locked for number, locked in seen)
    captured = _read(args)
    evidence = _record(args)
    assert evidence["semantic"]["selected_module"] == count - 1
    assert len(evidence["semantic"]["modules"]) == len(captured.input_names) == count
    assert len(captured.retention["files"]) == 4 * count + 2
    assert gate.verify_raw_two_root_ir(tmp_path, args[1], "two-root-cleanup", TARGET) == evidence
    # Legacy compact discovery cannot admit this same inventory.
    with pytest.raises(AssertionError, match="OVERSIZE: observed IR module inventory"):
        indexed.inventory_dump(args[0])
    # A late extra file is rejected even if all required inputs remain intact.
    (args[0] / "unexpected.partial").write_bytes(b"x")
    with pytest.raises(AssertionError, match="(OVERSIZE|MALFORMED)"):
        _read(args)


@pytest.mark.parametrize("raw,count,accepted", [
    (False, 31, True), (False, 34, False),
    (True, 34, True), (True, 64, True), (True, 65, False),
])
def test_receipt_mode_specific_invocation_count(tmp_path, monkeypatch, raw, count, accepted):
    dump = tmp_path / "dump"
    dump.mkdir()
    source = tmp_path / "source.py"
    source.write_bytes(b"identity")
    monkeypatch.setenv("PCC_DEBUG_SELF_IR_DUMP_DIR", str(dump))
    monkeypatch.setenv("PCC_DEBUG_SELF_IR_INVOCATION", "a" * 32)
    monkeypatch.setenv(producer.RAW_SPOOL_ENV, producer.RAW_SPOOL_MODE if raw else "")
    sources = [str(source)] * count
    modules = [f"module_{i}" for i in range(count)]
    invocation = producer.begin_invocation(sources, modules)
    assert (invocation is not None) == accepted
    if accepted:
        assert invocation["count"] == count
        assert len(list(dump.iterdir())) == 1
    else:
        assert {p.name for p in dump.iterdir()} == {"indexed-capture-failed"}
        failure = json.loads((dump / "indexed-capture-failed").read_text())
        assert failure["reason"] == "module_inventory_limit"
        assert failure["inventory_count"] == count * 4 + 2


@pytest.mark.parametrize("mutation", ["duplicate", "empty", "mismatch", "invalid-token"])
def test_raw_large_invocation_rejects_invalid_identity(tmp_path, monkeypatch, mutation):
    dump = tmp_path / "dump"
    dump.mkdir()
    source = tmp_path / "source.py"
    source.write_bytes(b"identity")
    monkeypatch.setenv("PCC_DEBUG_SELF_IR_DUMP_DIR", str(dump))
    monkeypatch.setenv("PCC_DEBUG_SELF_IR_INVOCATION", "invalid" if mutation == "invalid-token" else "a" * 32)
    monkeypatch.setenv(producer.RAW_SPOOL_ENV, producer.RAW_SPOOL_MODE)
    modules = [f"module_{i}" for i in range(34)]
    sources = [str(source)] * 34
    if mutation == "duplicate":
        modules[-1] = modules[0]
    elif mutation == "empty":
        modules[-1] = ""
    elif mutation == "mismatch":
        sources.pop()
    assert producer.begin_invocation(sources, modules) is None
    assert {p.name for p in dump.iterdir()} == {"indexed-capture-failed"}
    if mutation != "invalid-token":
        failure = json.loads((dump / "indexed-capture-failed").read_text())
        assert failure["reason"] == "inventory_mismatch"


@pytest.mark.parametrize("mutation", ["count", "duplicate", "order", "boolean-index"])
def test_raw_reloaded_manifest_rejects_invalid_inventory(tmp_path, monkeypatch, mutation):
    monkeypatch.setenv(producer.RAW_SPOOL_ENV, producer.RAW_SPOOL_MODE)
    dump, _sources, _names, _contexts = setup(tmp_path, monkeypatch, 34)
    path = dump / "invocation.json"
    raw = json.loads(path.read_text())
    if mutation == "count":
        raw["count"] -= 1
    elif mutation == "duplicate":
        raw["modules"][-1]["module"] = raw["modules"][0]["module"]
    elif mutation == "order":
        raw["modules"][-1], raw["modules"][-2] = raw["modules"][-2], raw["modules"][-1]
    else:
        raw["modules"][0]["index"] = False
    _write_json(path, raw)
    with pytest.raises(ValueError, match="inventory"):
        producer._invocation(str(dump), "a" * 32)


def test_raw_late_module_failure_attribution_and_compact_refusal(tmp_path, monkeypatch):
    monkeypatch.setenv(producer.RAW_SPOOL_ENV, producer.RAW_SPOOL_MODE)
    dump, sources, _names, contexts = setup(tmp_path, monkeypatch, 34)
    capture = producer.begin_capture(module(), contexts[-1], [])
    assert capture is not None
    # A real missing output fails at the last claimed index, not an invented
    # global (index=-1) stage. Consumer binds it to the actual claim.
    producer.finish_capture(capture, str(tmp_path / "missing-output"), "PCO")
    record = {"indexed_retention_format": producer.RAW_SPOOL_MODE,
              "indexed_input_invocation": "a" * 32,
              "source_sha256": _sha(Path(sources[0]).read_bytes())}
    failure = indexed.read_first_recorded_failure(dump, record)
    assert failure is not None and failure["index"] == 33 and failure["stage"] == "output-stat"
    assert indexed.read_first_recorded_failure(dump, {**record, "indexed_retention_format": "compressed-v2"}) is None


def test_raw_large_consumer_resource_checks_precede_decode(tmp_path, monkeypatch):
    args, _artifacts = _large_producer_transport(tmp_path, monkeypatch, 34)
    path = args[0] / "invocation.json"
    path.write_bytes(path.read_bytes() + b" " * indexed.LIMIT)
    monkeypatch.setattr(spool, "scan_raw_module", lambda *a, **k: pytest.fail("oversize reached decoder"))
    with pytest.raises(AssertionError, match="OVERSIZE: raw spool item"):
        _read(args)


def test_raw_large_link_rejects_same_count_renamed_output(tmp_path, monkeypatch):
    args, artifacts = _large_producer_transport(tmp_path, monkeypatch, 34)
    dump = args[0]
    (dump / "link.json").unlink()
    output = dump / "self_backend_output_33.pco"
    output.rename(dump / "replacement.pco")
    receipt = dump / "self_backend_input_33.json"
    value = json.loads(receipt.read_text())
    value["output"]["name"] = "replacement.pco"
    _write_json(receipt, value)
    assert len(list(dump.iterdir())) == 4 * 34 + 1
    assert producer.prepare_link(artifacts) is None
    assert (dump / "indexed-capture-failed").is_file()


def test_raw_input_disk_budget_exact_boundary_before_any_decode(tmp_path, monkeypatch):
    # Deliberately sparse, non-qualifying raw inputs exercise the actual
    # aggregate stat preflight without allocating/decoding 160 MiB.
    args, _dep, _program = _fixture(tmp_path, monkeypatch)
    dump = args[0]
    for f in dump.glob("*.pidx"):
        f.unlink()
    assert producer.RAW_INPUT_LIMIT == 160 * 1024 * 1024
    assert producer.RAW_MODULE_LIMIT == 32 * 1024 * 1024
    for index in range(5):
        with (dump / f"self_backend_input_{index}.pidx").open("xb") as stream:
            stream.truncate(producer.RAW_MODULE_LIMIT)

    class ReachedDecoder(Exception):
        pass

    def stop(*args, **kwargs):
        raise ReachedDecoder

    monkeypatch.setattr(spool, "scan_raw_module", stop)
    # Exactly the disk cap passes resource preflight only. The sparse files
    # are not valid raw wire, and must never be treated as evidence.
    try:
        with pytest.raises(ReachedDecoder):
            _read(args)
        (dump / "self_backend_input_5.pidx").write_bytes(b"x")
        with pytest.raises(AssertionError, match="OVERSIZE: raw spool aggregate"):
            _read(args)
    finally:
        # Do not retain a large logical test inventory on non-sparse filesystems.
        for path in dump.glob("*.pidx"):
            path.unlink()


def test_raw_producer_disk_reservation_rejects_exact_one_byte_over(tmp_path, monkeypatch):
    monkeypatch.setenv(producer.RAW_SPOOL_ENV, producer.RAW_SPOOL_MODE)
    assert producer.RAW_INPUT_LIMIT == 160 * 1024 * 1024
    for index in range(5):
        with (tmp_path / f"self_backend_input_{index}.pidx").open("xb") as stream:
            stream.truncate(producer.RAW_MODULE_LIMIT - (1 if index == 4 else 0))
    try:
        remaining = producer._remaining(str(tmp_path), "self_backend_input_", ".pidx",
                                        producer.RAW_INPUT_LIMIT)
        assert remaining == 1
        # All individual files fit 32 MiB; only the shared aggregate is exceeded.
        (tmp_path / "self_backend_input_5.pidx").write_bytes(b"xy")
        with pytest.raises(ValueError, match="aggregate bytes exceed"):
            producer._remaining(str(tmp_path), "self_backend_input_", ".pidx",
                                producer.RAW_INPUT_LIMIT)
    finally:
        for path in tmp_path.glob("*.pidx"):
            path.unlink()


def test_complete_raw_producer_reader_same_aggregate_disk_bound(tmp_path, monkeypatch):
    # Real production capture/link protocol using small test inputs and
    # synthetic output identity payloads, not native execution qualification.
    args, artifacts = _large_producer_transport(tmp_path, monkeypatch, 34)
    dump = args[0]
    total = sum(p.stat().st_size for p in dump.glob("*.pidx"))
    monkeypatch.setattr(producer, "RAW_INPUT_LIMIT", total)
    captured = _read(args)
    assert len(captured.input_names) == 34
    (dump / "link.json").unlink()
    at_limit = producer.prepare_link(artifacts)
    assert at_limit is not None
    producer.finish_link(at_limit, artifacts, str(args[3]))
    monkeypatch.setattr(producer, "RAW_INPUT_LIMIT", total - 1)
    with pytest.raises(AssertionError, match="OVERSIZE: raw spool aggregate"):
        _read(args)
    (dump / "link.json").unlink()
    assert producer.prepare_link(artifacts) is None
    failure = json.loads((dump / "indexed-capture-failed").read_text())
    assert failure["reason"] == "aggregate_limit"
