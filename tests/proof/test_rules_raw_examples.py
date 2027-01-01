"""Both former search misses have closed witnesses in the proof language."""
from __future__ import annotations

from pcc.proof import rules_raw_examples as example
from pcc.proof.prelude import Nil, Nothing, Yes
from pcc.proof.rules_mutual import prepare
from pcc.proof.rules_typing import Empty_
from pcc.proof.session import Session
from tests.proof.test_rules import kernel_with_numbers
from tests.proof.test_rules_extraction import declare


def test_closed_reductions():
    Session().check_file(example.__file__)


def test_the_same_inputs_reach_live_admission():
    for i, (group, short, run) in enumerate([
        (example.BETA, 0, example.beta),
        (example.ITERATED, 3, example.iteration),
    ]):
        assert prepare(short, Nil(), Empty_(), group) == Nothing()
        assert isinstance(run().decision, Yes)
        assert declare(kernel_with_numbers(), [], group, i) == [f"G{i}_0"]
