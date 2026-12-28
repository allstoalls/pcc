"""An address that computes its index is the address of the computed index: the x86-64 back end against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import address_sum_source, extract_address_sum
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(address_sum_source.__file__).parent
SOURCE = extract_address_sum.SOURCE


def checked_with(source):
    session = Session()
    session._check_source("<address_sum_source>", "pcc.proof.address_sum_source", source)
    session._check_source(str(PROOF / "address_sum.py"), "pcc.proof.address_sum", (PROOF / "address_sum.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "address_sum_source.py").read_text("utf-8") == extract_address_sum.translate(), (
        "run python -m pcc.proof.extract_address_sum > pcc/proof/address_sum_source.py and repair the proof"
    )


#: The theorem as it is to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.address_sum import same_address
from pcc.proof.address_sum_source import Shl3, Sum
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def plus(base: Nat, x: Nat, n: Nat, scale: Nat, displacement: Nat) -> Eq[
    (base + (x + n) % 18446744073709551616 * scale + displacement) % 18446744073709551616,
    (base + x * (scale * 1) + (displacement + n * scale)) % 18446744073709551616,
]:
    return same_address(Sum(n), base, x, scale, displacement)


def times_eight(base: Nat, x: Nat, displacement: Nat) -> Eq[
    (base + x * 8 % 18446744073709551616 * 1 + displacement) % 18446744073709551616,
    (base + x * (1 * 8) + (displacement + 0 * 1)) % 18446744073709551616,
]:
    return same_address(Shl3(), base, x, 1, displacement)
'''


def test_the_theorem_says_that_the_two_are_one_address():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("old", "new"), [
    # The sum is multiplied with the index.
    ("displacement += added * scale", "displacement += added"),
    # A shift by n multiplies by 2 ** n, and only up to 8.
    ("return 1 << number, 0", "return 2 * number, 0"),
    ("return 1, number if op == \"add\" else -number", "return 1, number"),
    ("if op == \"mul\" and number in (2, 4, 8):", "if op in (\"mul\", \"udiv\") and number in (2, 4, 8):"),
])
def test_another_step_does_not_check(tmp_path, old, new):
    text = (Path(extract_address_sum.BACKEND) / SOURCE).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (tmp_path / SOURCE).write_text(text.replace(old, new), "utf-8")
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_address_sum.translate(str(tmp_path)))
