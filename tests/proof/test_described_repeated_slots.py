"""Source-bound repeated geometry, kernel checks and concrete callback traces."""
from pathlib import Path

import pytest

from pcc.proof import extract_described_fixed as extract
from pcc.proof.described_repeated_slots_source import (
    described_alignment_guard, described_examined, described_extent,
    described_header_sizes, described_next, described_offset, described_total,
    described_visit, element_table_ok,
)
from pcc.proof.memory import At, Field
from pcc.proof.prelude import Cons, Nil
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively
from tests.proof.test_described_fixed_slots import mutate_source_function

PROOF = Path(extract.__file__).parent


def test_repeated_extraction_is_current():
    assert (PROOF / "described_repeated_slots_source.py").read_text() == extract.translate_repeated()


@pytest.mark.parametrize("old,new", [
    ("total: i64 = fixed_refs + element_refs * load_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET)",
     "total: i64 = fixed_refs + element_refs"),
    ("element: i64 = remaining // element_refs", "element: i64 = remaining % element_refs"),
    ("ref: i64 = remaining % element_refs", "ref: i64 = remaining // element_refs"),
    ("offset = prefix + element * stride + load_i64(descriptor, _DESC_HEADER_BYTES + (fixed_refs + ref) * 8)",
     "offset = prefix + element * stride + load_i64(descriptor, _DESC_HEADER_BYTES + ref * 8)"),
    ("offset = prefix + element * stride + load_i64", "offset = prefix + element + load_i64"),
    ("elif repeat_count > (_MAX_I64 - prefix) // stride:",
     "elif repeat_count >= (_MAX_I64 - prefix) // stride:"),
    ("element_refs > stride // 8", "element_refs > stride"),
    ("previous = -8", "previous = 0"),
    ("offset > stride - 8", "offset > stride"),
    ("if offset < 0 or offset > stride - 8", "if offset < -8 or offset > stride - 8"),
    ("cursor = cursor + 1", "cursor = cursor + 2"),
    ("examined = examined + 1", "examined = examined + 2"),
    ("store_i64(state_out, 0, cursor)", "store_i64(state_out, 0, cursor + 1)"),
])
def test_repeated_extractor_rejects_unreviewed_source(tmp_path, old, new):
    text = extract.SOURCE.read_text()
    assert old in text
    validator_fragments = (
        "elif repeat_count > (_MAX_I64 - prefix) // stride:",
        "element_refs > stride // 8", "previous = -8", "offset > stride - 8",
        "if offset < 0 or offset > stride - 8",
    )
    function = "pcc_gc_described_extent" if old in validator_fragments else "pcc_gc_described_visit_slots_slice"
    mutant = tmp_path / extract.SOURCE.name
    mutant.write_text(mutate_source_function(text, function, old, new))
    with pytest.raises(ValueError, match="unsupported described-layout source"):
        extract.translate_repeated(mutant)


def test_repeated_geometry_theorems_check():
    path = str(PROOF / "described_repeated_slots.py")
    Session().check_file(path)
    confirm_natively(path)


@pytest.mark.parametrize("wrong", (49, 64))
def test_wrong_repeated_slot_has_no_proof(tmp_path, wrong):
    path = tmp_path / "wrong_repeated.py"
    path.write_text(f"""from pcc.proof.runtime import Nat
from pcc.proof.prelude import Eq, Refl
from pcc.proof.described_repeated_slots_source import described_offset

def read(address: Nat) -> Nat:
    return 32 if address == 40 else 40 if address == 48 else 0 if address == 56 else 16

def impossible_slot() -> Eq[described_offset(read, 48, 24, 2, 2, 2), {wrong}]:
    return Refl()
""")
    with pytest.raises(CheckError, match="is required") as error:
        Session(roots=[str(tmp_path)]).check_file(str(path))
    confirm_natively(path, error.value)


@pytest.mark.parametrize("prefix,stride,fixed,elements,repeats", [
    (48, 24, (32, 40), (0, 16), 0),
    (48, 24, (32, 40), (0, 16), 1),
    (48, 24, (32, 40), (0, 16), 3),
    (32, 16, (), (0, 8), 0),
    (32, 16, (), (0, 8), 1),
    (32, 16, (), (0, 8), 3),
    (32, 1, (), (), 8),
    (40, 0, (32,), (), 0),
])
def test_repeated_extracted_trace_and_state(prefix, stride, fixed, elements, repeats):
    words = (*fixed, *elements)
    expected = [*fixed, *(prefix + element * stride + offset
                          for element in range(repeats) for offset in elements)]
    n = len(expected)
    extent = prefix + stride * repeats
    assert described_extent(prefix, stride, repeats) == extent
    assert described_total(len(fixed), len(elements), repeats) == n
    assert described_header_sizes(40 + 8 * len(words), prefix, stride, len(fixed), len(elements))
    assert described_alignment_guard(prefix, stride, len(elements))
    reads = []
    def read(address):
        assert address >= 40 and address % 8 == 0
        reads.append(address)
        assert (address - 40) // 8 < len(words)
        return words[(address - 40) // 8]
    assert element_table_ok(read, stride, len(fixed), -8, 0, len(elements))
    for cursor in range(n + 2):
        for budget in (1, 2, 3, 7):
            reads.clear()
            trace = described_visit(read, 19, prefix, stride, len(fixed), len(elements), repeats, cursor, budget)
            actual = []
            while isinstance(trace, Cons):
                assert isinstance(trace.head, Field) and isinstance(trace.head.place, At)
                assert trace.head.place.block == 19 and trace.head.role == 1
                actual.append(trace.head.place.offset)
                trace = trace.tail
            assert isinstance(trace, Nil)
            assert actual == expected[cursor:cursor + budget]
            assert len(reads) == len(actual)
            assert all(32 <= offset and offset + 8 <= extent and offset % 8 == 0 for offset in actual)
            assert all(a + 8 <= b for a, b in zip(actual, actual[1:]))
            assert described_examined(n, cursor, budget) == len(actual)
            assert described_next(n, cursor, budget) == (cursor + len(actual) if cursor + len(actual) < n else -1)


def test_false_cross_element_gap_has_no_proof(tmp_path):
    text = (PROOF / "described_repeated_slots.py").read_text()
    old = "prefix + left * stride + lo + 8 <= prefix + right * stride + hi"
    assert text.count(old) == 1
    path = tmp_path / "wrong_gap.py"
    path.write_text(text.replace(old, old.replace("lo + 8", "lo + 9")))
    with pytest.raises(CheckError) as error:
        Session(roots=[str(tmp_path)]).check_file(str(path))
    confirm_natively(path, error.value)
