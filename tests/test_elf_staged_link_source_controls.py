"""Keep every historical exact owner pin and reject drift in the new layer."""
from pathlib import Path
import hashlib
import pytest
from tests.elf_staged_link_preimage import (
    BASE_OWNER_SHA256, OWNER_SHA256, REVERSE_EDITS, without_staged_link_changes,
)
from tests.elf_scalar_validation_preimage import without_scalar_validation
from tests.elf_precise_stackmap_publication_preimage import OWNER_SHA256 as PUBLICATION_OWNER


def test_staged_link_inverse_authenticates_entire_owner():
    live = (Path(__file__).resolve().parents[1] / "pcc/backend/elf_x86_64.py").read_text()
    live = without_scalar_validation(live)
    assert hashlib.sha256(live.encode()).hexdigest() == OWNER_SHA256
    original = without_staged_link_changes(live)
    assert hashlib.sha256(original.encode()).hexdigest() == BASE_OWNER_SHA256 == PUBLICATION_OWNER
    assert without_staged_link_changes(original) == original
    assert without_staged_link_changes(live) == original
    for changed, prior in REVERSE_EDITS:
        assert live.count(changed) == 1
        with pytest.raises(AssertionError):
            without_staged_link_changes(live.replace(changed, changed + "# drift\n"))
    with pytest.raises(AssertionError):
        without_staged_link_changes(live + "\n# unrelated drift\n")
