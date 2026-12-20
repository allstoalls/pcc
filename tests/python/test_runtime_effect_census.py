"""IR and Mach-O inputs for the read-only runtime effect census."""

import hashlib
import json
import struct

import pytest

from pcc.backend.macho_spec import ARM64_RELOC_BRANCH26
from pcc.backend.native_object import (
    NativeObject, NativeRelocation, NativeSection, NativeSymbol, encode_native_object,
)
from scripts.research.runtime_effect_census import census, runtime_candidates


def function(name, instructions, linkage="external"):
    return f"define {linkage} i64 @{name}(ptr %p) {{\nentry:\n{instructions}\nret i64 %n\n}}\n"


LEAF = function("length", "%n = load i64, ptr %p")
PARENT = function("parent", "%n = call i64 (ptr) @length(ptr %p)")


def test_forward_edges_and_transitive_effects_are_order_independent():
    root = function("root", """br i1 %condition, label %yes, label %no
yes:
  ret i64 0
no:
  %n = call i64 @parent(ptr %p)""")
    for sources in ((root, PARENT, LEAF), (LEAF, PARENT, root)):
        assert runtime_candidates(sources) == (3, {"length": [], "parent": ["length"], "root": ["parent"]})
        assert runtime_candidates(sources, shadowed={"length"}) == (3, {})
    assert runtime_candidates([LEAF, PARENT, LEAF]) == (3, {})
    assert runtime_candidates([PARENT, LEAF.replace("external", "internal")]) == (2, {})


@pytest.mark.parametrize("body", [
    "store i64 4, ptr %p", "%n = load volatile i64, ptr %p", "%n = alloca i64",
    "%n = call i64 %indirect(ptr %p)", "call void @pcc_gc_release(ptr %p)",
    "call void @pcc_thread_safepoint()", "%n = call ptr @allocator(i64 32)",
    "%n = call i64 @length(ptr %p)", "%n = call i64 @parent(ptr %p)",
    "br label %unknown", "br label %entry\nend:", "br label %head\nhead:\nbr label %head\nend:",
    "invoke i64 @length(ptr %p) to label %b unwind label %c", "%n = sdiv i64 1, %den",
    "%n = call i64 @user_callback(ptr %p)", "unreachable",
])
def test_unsafe_or_incomplete_callees_block_every_parent(body):
    assert runtime_candidates([PARENT, function("length", body)]) == (2, {})


def test_only_unambiguous_direct_calls_receive_credit(tmp_path):
    # Encode one ordinary BL, one tail B, one weak BL, one BLR, a local BL
    # and a direct call without a relocation. Only the first qualifies.
    data = struct.pack("<6I", 0x94000000, 0x14000000, 0x94000000, 0xD63F0040,
                       0x94000000, 0x97FFFFFF)
    section = NativeSection("__TEXT", "__text", 0, 2, data, tuple(
        NativeRelocation(offset, target, ARM64_RELOC_BRANCH26, True)
        for offset, target in [(0, 2), (4, 2), (8, 1), (16, 0)]
    ))
    obj = NativeObject((section,), (
        NativeSymbol("_local", 1, 0, False),
        NativeSymbol("_length", 0, 0, True, weak_reference=True),
        NativeSymbol("_parent", 0, 0, True),
    ))
    (tmp_path / "module_0.direct.pco").write_bytes(encode_native_object(obj))
    directory = tmp_path / "runtime.a.objects"
    directory.mkdir()
    ir = directory / "support.ll"
    ir.write_bytes((PARENT + LEAF).encode())
    receipt = tmp_path / "runtime.a.provenance.json"
    receipt.write_text(json.dumps({
        "schema": "pcc.runtime-archive-provenance.v2", "archive": "runtime.a",
        "target_triple": "arm64-apple-darwin", "member_count": 1,
        "members": [{"member": "support.o", "target_triple": "arm64-apple-darwin",
                     "uses_host_cc": False, "ir_sha256": hashlib.sha256(ir.read_bytes()).hexdigest()}],
    }))
    result = census(tmp_path, receipt, 1)
    assert (result["bl"], result["blr"], result["external_bl"]) == (4, 1, 1)
    assert result["by_target"] == {"parent": 1}
    assert len(result["sha256"]) == 3 and result["runtime_modules"] == 1
    with pytest.raises(ValueError, match="missing or extra"):
        census(tmp_path, receipt, 2)
    ir.write_bytes(b"changed")
    with pytest.raises(ValueError, match="provenance mismatch"):
        census(tmp_path, receipt, 1)
    ir.write_bytes(b"")
    with pytest.raises(ValueError, match="empty input"):
        census(tmp_path, receipt, 1)
    (directory / "extra.ll").write_text(LEAF)
    with pytest.raises(ValueError, match="extra runtime IR"):
        census(tmp_path, receipt, 1)
