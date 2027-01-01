"""Physical callback record custody and final source revalidation rows."""
from pathlib import Path
import subprocess
import sys

from pcc.proof import extract_callback_hold_ownership, extract_callback_record_state, extract_callback_revalidation_writes
from pcc.proof.callback_hold_ownership_source import Captured, EmptyRecord
from pcc.proof.callback_revalidation_writes_source import revalidate_write
from pcc.proof.memory import At, Bits, Count, Gone, Link, Mem, Null, State
from pcc.proof.runtime import nonneg

PROOF = Path(extract_callback_hold_ownership.__file__).parent


def test_current_sources():
    for extractor, name in (
        (extract_callback_hold_ownership, "callback_hold_ownership_source.py"),
        (extract_callback_record_state, "callback_record_state_source.py"),
        (extract_callback_revalidation_writes, "callback_revalidation_writes_source.py"),
    ):
        assert extractor.translate() == (PROOF / name).read_text()


def test_multirow_revalidation_preserves_earlier_rows_and_original_objects():
    flags = Bits(False, False, False, False, False, True, False)
    words = {
        (1, 0): Link(At(2, 0)), (1, 8): Link(At(4, 0)), (1, 16): Link(At(5, 0)),
        (2, 0): Link(At(10, 0)), (2, 16): State(flags),
        (4, 0): Link(At(11, 0)), (4, 16): State(flags),
        (5, 0): Link(At(12, 0)), (5, 16): State(flags),
        (3, 0): Link(At(10, 0)), (3, 8): Count(nonneg(1)),
        (3, 16): Link(At(11, 0)), (3, 24): Count(nonneg(0)),
        (3, 32): Link(Null()), (3, 40): Count(nonneg(0)),
        (10, 0): Count(nonneg(7)), (11, 0): Count(nonneg(5)),
    }
    memory = Mem(lambda b: lambda o: words.get((b, o), Gone()), lambda _: Gone(), 13)
    rows = [Captured(10, 2, 2, 10, True, False), Captured(11, 4, 0, 0, False, False), EmptyRecord()]
    for i, row in enumerate(rows):
        memory = revalidate_write(memory, 1, 0, 3, i, row, i == 0, flags)
    assert [memory.heap(1)(i * 8) for i in range(3)] == [Link(At(2, 0)), Link(Null()), Link(Null())]
    assert [memory.heap(3)(i * 16) for i in range(3)] == [Link(At(10, 0)), Link(At(11, 0)), Link(Null())]
    assert memory.heap(2)(0) == Link(At(10, 0))
    assert memory.heap(2)(16) == State(Bits(False, False, False, True, False, True, False))
    assert memory.heap(3)(24) == Count(nonneg(2))
    assert memory.heap(10)(0) == Count(nonneg(7))
    assert memory.heap(11)(0) == Count(nonneg(5))


def test_independent_record_custody(tmp_path):
    certificate = tmp_path / "record-custody.cert"
    for command in (
        ["-m", "pcc.proof", "export", str(certificate), str(PROOF / "gc_callback_record_window_objects.py"),
         str(PROOF / "gc_callback_actual_post_revalidation.py"),str(PROOF / "gc_callback_entry_to_revalidation.py"),str(PROOF / "gc_callback_revalidation_physical_reads.py"),str(PROOF / "gc_callback_revalidation_early_input.py"),str(PROOF / "gc_record_word_frame.py")],
        ["-m", "pcc.proof.recheck", str(certificate)],
    ):
        result = subprocess.run([sys.executable, *command], capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0, (result.stdout, result.stderr)
