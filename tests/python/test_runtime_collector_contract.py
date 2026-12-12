"""Configuration contract of the one collector (item 2 (d)).

The GC3/GC4 iterator and tuple park cases were removed with those
collectors."""
import pytest

from tests.python.runtime_collector_contract_model import (
    CollectorConfiguration,
)


@pytest.mark.parametrize("provenance", (0, 2))
def test_collector_configuration_freezes_the_counted_collector(provenance):
    policy = CollectorConfiguration(0, provenance)
    assert policy.cells["pcc_gc_backend4_no_refcounts"] == 0
    assert policy.cells.get("pcc_gc_nonmoving_count_free", 0) == 0
