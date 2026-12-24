"""The FIXED-only descriptor trace is checked and tied to its real source."""
from pathlib import Path
import hashlib

import pytest

from pcc.proof import extract_described_fixed as extract
from pcc.proof.described_fixed_slots import amd64_actual_slots, arm64_actual_slots
from pcc.proof.memory import At, Field
from pcc.proof.prelude import Cons, Nil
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
    ("__pcc_freestanding__ = True", "__pcc_freestanding__ = True\nload_i64 = lambda *args: 0"),
])
def test_fixed_extractor_refuses_unreviewed_source(tmp_path, old, new):
    text = extract.SOURCE.read_text()
    assert text.count(old) == 1
    changed = tmp_path / extract.SOURCE.name
    changed.write_text(text.replace(old, new))
    with pytest.raises(ValueError, match="unsupported described-layout source"):
        extract.translate(changed)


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
