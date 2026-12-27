"""A root whose use is over keeps objects and loses none."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import stale_root
from pcc.proof.session import CheckError, Session

SOURCE = Path(stale_root.__file__).read_text("utf-8")

CLAIMS = """
from __future__ import annotations

from pcc.proof.collection import Edge, reclaimed
from pcc.proof.collector_safety import Marked
from pcc.proof.heap_safety import Sound, State, retire
from pcc.proof.prelude import List
from pcc.proof.runtime import Bool, Fn, Nat
from pcc.proof.stale_root import still_safe


def one_word_more(
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    edges: List[Edge], batch: Fn[Nat, Bool], finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool], left: Nat,
    good: Sound[State(live, owners, counts, held, rooted, edges)],
    done: Marked[batch, edges, counts, held, lambda v: rooted(v) or v == left, finalized, marked],
) -> Sound[retire(State(live, owners, counts, held, rooted, edges), lambda v: reclaimed(batch, marked, v))]:
    return still_safe(live, owners, counts, held, rooted, lambda v: v == left, edges, batch, finalized, marked, good, done)
"""


def test_a_frame_may_still_name_what_it_is_done_with():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_marks_from_fewer_roots_are_not_enough():
    more = "    return lambda v: rooted(v) or stale(v)\n"
    assert SOURCE.count(more) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<fewer>", "fewer", SOURCE.replace(more, "    return lambda v: rooted(v) and stale(v)\n"))
