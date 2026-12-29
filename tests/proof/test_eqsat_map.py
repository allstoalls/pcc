"""Pointwise i32 map equivalence and launch geometry."""

from pathlib import Path

import pytest

from pcc.proof import eqsat_map
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively


PROOF = Path(eqsat_map.__file__)


def test_pointwise_equivalence_and_the_last_threadgroup():
    Session().check_file(str(PROOF))
    confirm_natively(str(PROOF))
    for count in (1, 31, 32, 33, (1 << 32) - 1):
        assert count <= eqsat_map.threads(count) <= min(1 << 32, count + 31)


def test_rounding_down_drops_a_lane():
    source = PROOF.read_text()
    spec = "return 32 * ((count + 31) // 32)"
    assert source.count(spec) == 1
    with pytest.raises(CheckError) as failure:
        Session()._check_source(str(PROOF), "pcc.proof.eqsat_map", source.replace(spec, "return 32 * (count // 32)"))
    assert failure.value.line > source[:source.index("def covers(")].count("\n")
