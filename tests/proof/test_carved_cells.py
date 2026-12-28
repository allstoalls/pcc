"""A slab whose cells are put back at once: the allocator against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import carved_cells_source, extract_carved_cells
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(carved_cells_source.__file__).parent
SOURCE = Path(extract_carved_cells.SOURCE)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "carved_cells_source.py").read_text("utf-8") == extract_carved_cells.translate(), (
        "run python -m pcc.proof.extract_carved_cells > pcc/proof/carved_cells_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.carved_cells import same_list, same_queue
from pcc.proof.carved_cells_source import list_after, list_at_once, queued_after, queued_at_once
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat


def the_slab_is_in_the_same_list(cells: Nat, puts: Nat, positive: Eq[0 < cells, True]) -> Eq[list_after(cells, puts), list_at_once(cells, puts)]:
    return same_list(cells, puts, positive)


def the_slab_is_in_the_trim_queue_or_not_alike(cells: Nat, queued: Bool, puts: Nat, below: Eq[puts < cells, True]) -> Eq[
    queued_after(cells, queued, puts), queued_at_once(cells, queued, puts)
]:
    return same_queue(cells, queued, puts, below)
'''


def test_the_theorems_say_that_the_slab_is_placed_alike():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_a_slab_that_queues_only_at_the_last_cell_is_not_proved():
    source = (PROOF / "carved_cells_source.py").read_text("utf-8")
    old = "return (True if (False if same else True) else mark) if sparse else False"
    assert source.count(old) == 1
    session = Session()
    session._check_source("<carved_cells_source>", "pcc.proof.carved_cells_source", source.replace(old, "return mark if sparse else False"))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "carved_cells.py"), "pcc.proof.carved_cells", (PROOF / "carved_cells.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("        store_ptr(cursor, 0, head)\n        head = cursor\n        index = index + 1\n    return head", "        store_ptr(cursor, 0, first)\n        head = cursor\n        index = index + 1\n    return head"),
    ("    store_i64(span, SPAN_FREE_CELLS_OFFSET, cells)\n", "    store_i64(span, SPAN_FREE_CELLS_OFFSET, cells + 1)\n"),
    ("    elif free_cells * 2 >= cells:\n        wanted = SPAN_LIST_SPARSE", "    elif free_cells * 2 > cells:\n        wanted = SPAN_LIST_SPARSE"),
    ("SPAN_LIST_DENSE = 1", "SPAN_LIST_DENSE = 2"),
])
def test_another_allocator_is_not_read(tmp_path, old, new):
    text = SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / "allocator.py").write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_carved_cells.translate(tmp_path / "allocator.py")
