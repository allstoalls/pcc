"""Diagnostic equivalence of bounded, independently framed old-wire slices."""
import hashlib
import json

import pytest

from pcc.backend import self_backend_indexed_codec as codec
from pcc.backend.self_backend_parse import parse_self_backend_module
from tests.python.indexed_function_frames import (
    canonical_function_digest, decode_function_probe, scan_compact_frames,
)
from tests.python.indexed_receipt_support import (
    LIMIT, _has_local_operand_use, select_indexed_program_ir,
)
from tests.python.test_indexed_codec_compact import (
    _legacy_v4_from_complete_wire, _wire_bytes, _wire_parts,
)


def _module():
    module = parse_self_backend_module(
        'target triple = "x86_64-unknown-linux-gnu"\n'
        '@marker = internal constant [4 x i8] c"\\46\\52\\4D\\00"\n'
        'define i8 @marker_use() {\nentry:\n'
        ' %v = load i8, ptr @marker\n ret i8 %v\n}\n'
        'define i64 @other(i64 %arg) {\nentry:\n'
        ' %sum = add i64 %arg, 9223372036854775807\n ret i64 %sum\n}\n'
        'define i64 @last() {\nentry:\n ret i64 -65\n}\n'
    )
    for f in module.functions:
        codec.get_indexed_function_kernel(f)
    return module


def _wire(tmp_path, version):
    full = tmp_path / "full.pidx"
    path = tmp_path / "compact.pidx"
    module = _module()
    codec.encode_indexed_module_file(str(full), module)
    if version == 4:
        path.write_bytes(_legacy_v4_from_complete_wire(full))
    else:
        codec.encode_indexed_module_file(str(path), module, compact=True, max_bytes=LIMIT,
                                         prefer_packed_header=version == 6)
    _, header, _ = _wire_parts(path)
    assert header["schema"] == "pcc.self-backend.indexed-module.v" + str(version)
    return path


def _scan(path, **kwargs):
    raw = path.read_bytes()
    return scan_compact_frames(path, len(raw), hashlib.sha256(raw).hexdigest(), **kwargs)


def _close(module):
    for f in module.functions:
        f.indexed_kernel.close_native_tables()


@pytest.mark.parametrize("version", [4, 5, 6])
def test_compact_function_probes_preserve_kernel_and_marker(tmp_path, version):
    path = _wire(tmp_path, version)
    inventory = _scan(path)
    restored = codec.decode_indexed_module_file(str(path), max_bytes=LIMIT)
    try:
        assert len(inventory.frames) == len(restored.functions) == 3
        assert select_indexed_program_ir([path.read_bytes()], "FRM") == (0,)
        observed_uses = []
        for index, original in enumerate(restored.functions):
            dest = tmp_path / f"probe-{index}.pidx"
            fragment = decode_function_probe(path, inventory, index, dest)
            try:
                assert fragment.triple == restored.triple
                assert fragment.globals_ == restored.globals_
                assert len(fragment.functions) == 1
                actual = fragment.functions[0]
                assert codec._function_to_wire(actual, actual.indexed_kernel) == (
                    codec._function_to_wire(original, original.indexed_kernel)
                )
                for (a, left), (b, right) in zip(codec._kernel_arenas(actual.indexed_kernel),
                                                codec._kernel_arenas(original.indexed_kernel)):
                    assert a == b and left.diagnostic_values() == right.diagnostic_values()
                assert canonical_function_digest(actual) == canonical_function_digest(original)
                observed_uses.append(_has_local_operand_use(fragment, "@marker"))
            finally:
                _close(fragment)
        assert observed_uses == [True, False, False]
    finally:
        _close(restored)


@pytest.mark.parametrize("version", [4, 5, 6])
@pytest.mark.parametrize("mutation", ["reordered", "corrupt", "truncated", "appended"])
def test_compact_function_frames_reject_changed_ordered_bytes(tmp_path, version, mutation):
    path = _wire(tmp_path, version)
    inventory = _scan(path)
    raw = path.read_bytes()
    frames = inventory.frames
    if mutation == "reordered":
        prefix = raw[:frames[0].offset]
        changed = prefix + b"".join(raw[f.offset:f.offset + f.encoded_bytes] for f in reversed(frames))
        assert len(changed) == len(raw) and changed != raw
    elif mutation == "corrupt":
        changed = raw[:-1] + bytes([raw[-1] ^ 1])
    elif mutation == "truncated":
        changed = raw[:-1]
    else:
        changed = raw + b"x"
    path.write_bytes(changed)
    with pytest.raises(AssertionError):
        scan_compact_frames(path, inventory.size, inventory.sha256)


@pytest.mark.parametrize("mutation", ["duplicate", "scalar_total", "oversized", "trailing", "truncated"])
def test_compact_frame_scan_rejects_bad_inventory_even_with_new_digest(tmp_path, mutation):
    path = _wire(tmp_path, 5)
    magic, header, payload = _wire_parts(path)
    if mutation == "duplicate":
        header["functions"][1]["name"] = header["functions"][0]["name"]
    elif mutation == "scalar_total":
        header["total_scalars"] += 1
    elif mutation == "oversized":
        header["functions"][0]["arenas"][0][0] = codec._COMPACT_DECODED_LIMIT
    elif mutation == "trailing":
        payload += b"x"
    else:
        payload = payload[:-1]
    path.write_bytes(_wire_bytes(magic, header, payload))
    with pytest.raises(AssertionError):
        _scan(path)


def test_compact_frame_scan_preserves_existing_max_file_bound(tmp_path):
    path = _wire(tmp_path, 6)
    with pytest.raises(AssertionError, match="size limit"):
        _scan(path, max_bytes=path.stat().st_size - 1)


def test_function_probe_rejects_changed_source_after_scan(tmp_path):
    path = _wire(tmp_path, 5)
    inventory = _scan(path)
    raw = path.read_bytes()
    path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    with pytest.raises(AssertionError, match="changed"):
        decode_function_probe(path, inventory, 0, tmp_path / "fragment.pidx")
