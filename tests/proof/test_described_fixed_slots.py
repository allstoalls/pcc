"""The FIXED-only descriptor trace is checked and tied to its real source."""
import ast
from pathlib import Path
import hashlib

import pytest

from pcc.proof import extract_described_fixed as extract
from pcc.proof.described_fixed_slots import amd64_actual_slots, arm64_actual_slots
from pcc.proof.memory import At, Count, Field, Link, Null
from pcc.proof.prelude import Cons, Nil
from pcc.proof.described_fixed_slots_source import described_counted_branch, described_deferred_branch, fixed_extent_projection, fixed_bind_trace, Write
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

ROOT = Path(__file__).resolve().parents[2]
PROOF = Path(extract.__file__).parent
ABI = ROOT / "tests/go/upstream/go1.27.3/src/internal/abi"
# Independent Go 1.27.3 compiler metadata from the pinned original RegArgs.
# A type's GC bitmap is little-endian by bit within each byte, one bit per word.
GO_SOURCE_SHA256 = {
    "abi.go": "0da16138388dd2675ca8aac385667fde079780fbce86c390a3c24cf7e7663493",
    "abi_amd64.go": "b8d763278ba88322c8a7eb1b0aec4ec04063e0a86c2940eeee865a04b12b78c7",
    "abi_arm64.go": "f9a322657c339f34ac6be9e12f967922aaa1fbc19b1c159f330ab2af769c5b77",
}


def pinned_regargs_layouts():
    for name, digest in GO_SOURCE_SHA256.items():
        assert hashlib.sha256((ABI / name).read_bytes()).hexdigest() == digest
    assert "Ptrs [IntArgRegs]unsafe.Pointer" in (ABI / "abi.go").read_text()
    prefix = extract.CONSTANTS["_OBJECT_FIELDS_OFFSET"]
    for name, size, bitmap, proof in (
        ("amd64", 272, "000000ff01000000", amd64_actual_slots),
        ("arm64", 392, "00000000ffff0000", arm64_actual_slots),
    ):
        bits = bytes.fromhex(bitmap)
        expected = [prefix + i * 8 for i in range(len(bits) * 8) if bits[i // 8] & (1 << (i % 8))]
        visits = proof(17)
        actual = []
        while isinstance(visits, Cons):
            slot = visits.head
            assert isinstance(slot, Field) and isinstance(slot.place, At)
            assert slot.place.block == 17 and slot.role == 1
            actual.append(slot.place.offset)
            visits = visits.tail
        assert isinstance(visits, Nil) and actual == expected
        yield name, prefix + size, expected


def test_fixed_visitor_extraction_is_current():
    assert (PROOF / "described_fixed_slots_source.py").read_text() == extract.translate()


def mutate_source_function(text, function, old, new):
    """Mutate exactly one selected real routine, not its same-shaped sibling."""
    tree = ast.parse(text)
    node, = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == function]
    lines = text.splitlines(keepends=True)
    before = "".join(lines[:node.lineno - 1])
    body = "".join(lines[node.lineno - 1:node.end_lineno])
    after = "".join(lines[node.end_lineno:])
    assert body.count(old) == 1
    return before + body.replace(old, new) + after


@pytest.mark.parametrize("old,new", [
    ("_DESC_HEADER_BYTES = 40", "_DESC_HEADER_BYTES = 48"),
    ("if cursor < fixed_refs:", "if cursor <= fixed_refs:"),
    ("call_void_ptr_i64_ptr(visitor, ptr_add(owner, offset), 1, context)",
     "call_void_ptr_i64_ptr(visitor, ptr_add(owner, offset), 0, context)"),
    ("cursor = cursor + 1", "cursor = cursor + 2"),
    ("examined = examined + 1", "examined = examined + 2"),
    ("store_ptr(owner, _OBJECT_DESCRIPTOR_OFFSET, descriptor)",
     "store_ptr(owner, _OBJECT_DESCRIPTOR_OFFSET, owner)"),
    ("if offset < _OBJECT_FIELDS_OFFSET or offset > prefix - 8", "if offset < 0 or offset > prefix - 8"),
    ("(descriptor_bytes % 8) != 0", "(descriptor_bytes % 8) != 1"),
    ("fixed_refs > available", "fixed_refs >= available"),
    ("element_refs != available - fixed_refs", "element_refs < available - fixed_refs"),
    ("fixed_refs > (prefix - _OBJECT_FIELDS_OFFSET) // 8", "fixed_refs > prefix // 8"),
    ("offset > prefix - 8", "offset > prefix"),
    ("previous: i64 = _OBJECT_FIELDS_OFFSET - 8", "previous: i64 = 0"),
    ("store_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET, repeat_count)",
     "store_i64(owner, _OBJECT_FIELDS_OFFSET, repeat_count)"),
    ("ptr_is_null(load_ptr(owner, _OBJECT_DESCRIPTOR_OFFSET)) == 0",
     "ptr_is_null(load_ptr(owner, _OBJECT_DESCRIPTOR_OFFSET)) != 0"),
    ("if load_i64(descriptor, 0) == _COUNTED_VERSION:", "if load_i64(descriptor, 0) == _DESC_VERSION:"),
    ("_COUNTED_VERSION = 2", "_COUNTED_VERSION = 1"),
    ("if load_i64(descriptor, 0) == _DEFERRED_VERSION:", "if load_i64(descriptor, 0) != _DEFERRED_VERSION:"),
    ("_DEFERRED_VERSION = 3", "_DEFERRED_VERSION = 1"),
    ("total: i64 = fixed_refs + element_refs * load_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET)",
     "total: i64 = fixed_refs + element_refs * load_i64(descriptor, _OBJECT_REPEAT_COUNT_OFFSET)"),
    ("if value != 0 and (value & 3) == 0:", "if value != 0 and (value & 3) != 0:"),
    ("__pcc_freestanding__ = True", "__pcc_freestanding__ = True\nload_i64 = lambda *args: 0"),
])
def test_fixed_extractor_refuses_unreviewed_source(tmp_path, old, new):
    text = extract.SOURCE.read_text()
    if old in ("cursor = cursor + 1", "examined = examined + 1"):
        mutated = mutate_source_function(text, "pcc_gc_described_visit_slots_slice", old, new)
    else:
        assert text.count(old) == 1
        mutated = text.replace(old, new)
    changed = tmp_path / extract.SOURCE.name
    changed.write_text(mutated)
    with pytest.raises(ValueError, match="unsupported described-layout source"):
        extract.translate(changed)


@pytest.mark.parametrize("branch,version", [(described_counted_branch, 2), (described_deferred_branch, 3)])
def test_validated_v1_never_takes_another_branch(branch, version):
    assert [branch(number) for number in range(5)] == [number == version for number in range(5)]
    # Even a hypothetical re-extraction that made version 1 take the counted
    # path would invalidate the checked claim, not merely change the receipt.
    source = extract.translate()
    returned = f"return version == {version}"
    assert source.count(returned) == 1
    session = Session()
    session._check_source("<wrong-dispatch>", "pcc.proof.described_fixed_slots_source",
                          source.replace(returned, "return version == 1"))
    with pytest.raises(CheckError) as error:
        session.load("pcc.proof.described_fixed_slots")
    assert Path(error.value.path).name == "described_fixed_slots.py"


def test_fixed_trace_theorems_check():
    path = str(PROOF / "described_fixed_slots.py")
    session = Session()
    session.check_file(path)
    confirm_natively(path)
    assert list(pinned_regargs_layouts()) == [
        ("amd64", 304, list(range(224, 289, 8))),
        ("arm64", 424, list(range(288, 409, 8))),
    ]


@pytest.mark.parametrize("old,new", [
    ("Cons(Field(At(owner, 224), nonneg(1))", "Cons(Field(At(owner, 216), nonneg(1))"),
    ("Cons(Field(At(owner, 224), nonneg(1))", "Cons(Field(At(owner, 224), nonneg(0))"),
])
def test_wrong_slot_or_role_has_no_proof(tmp_path, old, new):
    text = (PROOF / "described_fixed_slots.py").read_text()
    assert text.count(old) == 1
    path = tmp_path / "wrong_descriptor.py"
    path.write_text(text.replace(old, new))
    session = Session(roots=[str(tmp_path)])
    with pytest.raises(CheckError, match="is required") as wrong:
        session.check_file(str(path))
    confirm_natively(path, wrong.value)


def _fixed_extent(words, size, repeats=0):
    # Checked descriptor read: malformed headers must reject before any slot
    # table access they have not authorized. Null has no readable table.
    fields = (0, 0, 0, 0, 0) if words is None else words[:5]
    def read(address):
        assert address >= 40 and address % 8 == 0
        assert words is not None and address + 8 <= min(size, len(words) * 8)
        return words[address // 8]
    return fixed_extent_projection(words is None, size, *fields, repeats, read)


@pytest.mark.parametrize("words,size,repeats", [
    (None, 40, 0),
    ([1, 64, 0, 0, 0], -1, 0),
    ([1, 64, 0, 0, 0], 39, 0),
    ([1, 64, 0, 0, 0], 41, 0),
    ([1, 64, 0, 0, 0, 32], 48, 0),
    ([2, 64, 0, 0, 0], 40, 0),
    ([1, 31, 0, 0, 0], 40, 0),
    ([1, 64, -1, 0, 0], 40, 0),
    ([1, 64, 0, -1, 0], 40, 0),
    ([1, 64, 0, 0, -1], 40, 0),
    ([1, 64, 0, 0, 0], 40, -1),
    ([1, 64, 0, 0, 0], 40, 1),
    ([1, 64, 0, 1, 0], 40, 0),
    ([1, 32, 0, 1, 0, 32], 48, 0),
    ([1, 64, 0, 0, 1, 0], 48, 0),
    ([1, 64, 0, 1, 0, -1], 48, 0),
    ([1, 64, 0, 1, 0, 24], 48, 0),
    ([1, 64, 0, 1, 0, 33], 48, 0),
    ([1, 64, 0, 1, 0, 64], 48, 0),
    ([1, 64, 0, 2, 0, 48, 32], 56, 0),
    ([1, 64, 0, 2, 0, 32, 32], 56, 0),
])
def test_fixed_projection_rejects_bad_geometry(words, size, repeats):
    extent = _fixed_extent(words, size, repeats)
    assert extent == -1
    assert fixed_bind_trace(At(1, 0), 64, extent, Null(), 0, At(2, 0)) == Nil()


def test_fixed_projection_accepts_actual_maps_and_private_writes():
    owner, descriptor = At(1, 0), At(2, 0)
    for _, size, slots in pinned_regargs_layouts():
        words = [1, size, 0, len(slots), 0, *slots]
        extent = _fixed_extent(words, len(words) * 8)
        assert extent == size
        assert fixed_bind_trace(owner, size, extent, Null(), 0, descriptor) == Cons(
            Write(24, Count(0)), Cons(Write(16, Link(descriptor)), Nil()))
        for args in ((Null(), size, extent, Null(), 0),
                     (owner, size - 1, extent, Null(), 0),
                     (owner, size, extent, descriptor, 0),
                     (owner, size, extent, Null(), 1)):
            assert fixed_bind_trace(*args, descriptor) == Nil()


def test_wrong_binding_write_has_no_proof(tmp_path):
    source = (PROOF / "described_fixed_slots.py").read_text()
    old = "Cons(Write(24, Count(nonneg(0))), Cons(Write(16, Link(descriptor)), Nil()))"
    assert source.count(old) == 1
    path = tmp_path / "wrong_binding.py"
    path.write_text(source.replace(old, old.replace("Write(24,", "Write(32,")))
    with pytest.raises(CheckError, match="is required") as wrong:
        Session(roots=[str(tmp_path)]).check_file(str(path))
    confirm_natively(path, wrong.value)
