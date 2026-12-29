"""Do not change any historical reference hashes when adding scalar decoding."""
from pathlib import Path
import hashlib
import pytest
from tests.elf_direct_rela_preimage import (
    DIVISION_CALL, DIVISION_OWNER_SHA256, without_divisions,
    JUMP_CALL, JUMP_IMPORT, JUMP_OWNER_SHA256, without_jump_functions,
    ARCHIVE_OWNER_SHA256, ARCHIVE_PARAMETER, PREVIOUS_ARCHIVE_PARAMETER,
    LIBRARY_CALL, LIBRARY_COPIES, LIBRARY_OWNER_SHA256, PROPERTY_NOTE, without_library_copies,
    MERGE_CHECK, MERGE_CONSTANTS, MERGE_FLAGS,
    BLOCK_OWNER_SHA256, BLOCK_CHECK, BLOCK_IMPORT, without_bytearray_block_check,
    without_archive_sequence_annotations,
    BASE_SHA256 as DIRECT_BASE, OWNER_SHA256 as DIRECT_OWNER,
    GUARD, ROW_SENTINEL, CURSOR_SETUP, CURSOR_CLEANUP, without_direct_rela_span,
)
from tests.elf_scalar_validation_preimage import (
    BASE_OWNER_SHA256, OWNER_SHA256, REVERSE_EDITS, without_scalar_validation,
)
from tests.elf_staged_link_preimage import OWNER_SHA256 as STAGED_OWNER


def _live_owner():
    return (Path(__file__).resolve().parents[1] / "pcc/backend/elf_x86_64.py").read_text()


def test_divisions_restore_the_exact_previous_owner():
    live = _live_owner()
    assert hashlib.sha256(live.encode()).hexdigest() == DIVISION_OWNER_SHA256
    previous = without_divisions(live)
    assert hashlib.sha256(previous.encode()).hexdigest() == JUMP_OWNER_SHA256
    assert without_divisions(previous) == previous
    with pytest.raises(AssertionError):
        without_divisions(live + "# drift\n")


def test_jump_functions_restore_the_exact_previous_owner():
    live = without_divisions(_live_owner())
    assert hashlib.sha256(live.encode()).hexdigest() == JUMP_OWNER_SHA256
    previous = without_jump_functions(live)
    assert hashlib.sha256(previous.encode()).hexdigest() == LIBRARY_OWNER_SHA256
    assert without_jump_functions(previous) == previous
    for change in (JUMP_IMPORT, JUMP_CALL):
        with pytest.raises(AssertionError):
            without_jump_functions(live.replace(change, change + "# drift\n"))


def test_library_copies_restore_the_exact_previous_owner():
    live = without_jump_functions(_live_owner())
    assert hashlib.sha256(live.encode()).hexdigest() == LIBRARY_OWNER_SHA256
    previous = without_library_copies(live)
    assert hashlib.sha256(previous.encode()).hexdigest() == BLOCK_OWNER_SHA256
    assert without_library_copies(previous) == previous
    for change in (LIBRARY_COPIES, LIBRARY_CALL, PROPERTY_NOTE, MERGE_CONSTANTS, MERGE_CHECK, MERGE_FLAGS):
        with pytest.raises(AssertionError):
            without_library_copies(live.replace(change, change + "# drift\n"))


def test_bytearray_storage_check_restores_the_exact_previous_owner():
    live = without_library_copies(_live_owner())
    assert hashlib.sha256(live.encode()).hexdigest() == BLOCK_OWNER_SHA256
    previous = without_bytearray_block_check(live)
    assert hashlib.sha256(previous.encode()).hexdigest() == ARCHIVE_OWNER_SHA256
    assert without_bytearray_block_check(previous) == previous
    for change in (BLOCK_CHECK, BLOCK_IMPORT):
        with pytest.raises(AssertionError):
            without_bytearray_block_check(live.replace(change, change + "# drift\n"))


def test_archive_sequence_inverse_preserves_the_exact_rela_owner():
    live = without_bytearray_block_check(_live_owner())
    assert hashlib.sha256(live.encode()).hexdigest() == ARCHIVE_OWNER_SHA256
    original = without_archive_sequence_annotations(live)
    assert original.count(PREVIOUS_ARCHIVE_PARAMETER) == 2
    assert original.replace(PREVIOUS_ARCHIVE_PARAMETER, ARCHIVE_PARAMETER) == live
    assert without_archive_sequence_annotations(original) == original
    with pytest.raises(AssertionError):
        without_archive_sequence_annotations(live.replace(ARCHIVE_PARAMETER, PREVIOUS_ARCHIVE_PARAMETER, 1))


def test_direct_rela_inverse_exact():
    live = without_archive_sequence_annotations(_live_owner())
    assert hashlib.sha256(live.encode()).hexdigest() == DIRECT_OWNER
    prior = without_direct_rela_span(live)
    assert hashlib.sha256(prior.encode()).hexdigest() == DIRECT_BASE == OWNER_SHA256
    assert without_direct_rela_span(prior) == prior
    for changed in (GUARD, ROW_SENTINEL, CURSOR_SETUP, CURSOR_CLEANUP):
        assert live.count(changed) == 1
        with pytest.raises(AssertionError):
            without_direct_rela_span(live.replace(changed, changed + "\n# drift\n"))
    with pytest.raises(AssertionError):
        without_direct_rela_span(live + "\n# unrelated drift\n")


def test_scalar_validation_inverse_exact():
    live = without_direct_rela_span(_live_owner())
    assert hashlib.sha256(live.encode()).hexdigest() == OWNER_SHA256
    original = without_scalar_validation(live)
    assert hashlib.sha256(original.encode()).hexdigest() == BASE_OWNER_SHA256 == STAGED_OWNER
    assert without_scalar_validation(original) == original
    for changed, _ in REVERSE_EDITS:
        assert live.count(changed) == 1
        with pytest.raises(AssertionError):
            without_scalar_validation(live.replace(changed, changed + "# drift\n"))
    with pytest.raises(AssertionError):
        without_scalar_validation(live + "\n# unrelated drift\n")
