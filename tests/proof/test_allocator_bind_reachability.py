"""Check source binding and both live-key reachability cases."""
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_hash_probe as probe_extract
from pcc.proof import extract_allocator_radix_slab as bind_extract
from pcc.proof.allocator_hash_probe_source import Hit, Vacancy, clear, occupied, probe
from pcc.proof.allocator_radix_slab_source import bind_table
from pcc.proof.prelude import Nothing
from pcc.proof.session import CheckError, Session

PROOF = Path(probe_extract.__file__).parent


def test_reachability_projections_are_current():
    assert probe_extract.translate() == (PROOF / "allocator_hash_probe_source.py").read_text()
    assert bind_extract.translate() == (PROOF / "allocator_radix_slab_source.py").read_text()


def test_bind_reachability_kernel_and_independent_recheck(tmp_path):
    cert = tmp_path / "bind-reach.cert"
    for args in (["-m", "pcc.proof", "export", str(cert), str(PROOF / "allocator_bind_reachability.py")],
                 ["-m", "pcc.proof.recheck", str(cert)]):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (result.stdout, result.stderr)


@pytest.mark.parametrize("old,new", [
    ("target,first),Hit(index)]:", "target,first),Hit(slot)]:"),
    ("key,first),Hit(slot)]:", "key,first),Vacancy(slot)]:"),
])
def test_false_reachability_rejected(old, new):
    source = (PROOF / "allocator_bind_reachability.py").read_text()
    assert source.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<false reachability>", "pcc.proof.allocator_bind_reachability",
                                source.replace(old, new))


@pytest.mark.parametrize("rows,slot", [
    ((11, 19, 0, 0, 0, 0, 0, 0), 2),
    ((11, 1, 19, 0, 0, 0, 0, 0), 1),
])
def test_first_empty_or_tombstone_remains_reachable(rows, slot):
    table, cap, key, span = 3, len(rows), 29, 123
    roster = list(range(cap))
    old = rows.__getitem__
    assert occupied(roster[:slot], old, key)
    assert probe(roster, old, key, Nothing()) == Vacancy(slot)
    words = {64+i*8: value for i, value in enumerate(rows)}
    words.update({64+cap*8+i*8: 100+i for i in roster})
    read = lambda node: lambda offset: words.get(offset, 0) if node == table else 0
    after = lambda i: bind_table(read, table, cap, slot, key, span, table, 64+i*8)
    assert probe(roster, after, key, Nothing()) == Hit(slot)
    for i, value in enumerate(rows):
        if value > 1:
            assert clear(roster[:i], old, value)
            assert probe(roster, old, value, Nothing()) == Hit(i)
            assert clear(roster[:i], after, value)
            assert probe(roster, after, value, Nothing()) == Hit(i)
