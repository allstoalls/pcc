"""Check the successful vacancy-to-hit composition against actual projections."""
from itertools import product
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_allocator_hash_probe as probe_extract
from pcc.proof import extract_allocator_radix_slab as bind_extract
from pcc.proof.allocator_hash_probe_source import Hit, Vacancy, probe
from pcc.proof.allocator_radix_slab_source import bind_table
from pcc.proof.prelude import Nothing
from pcc.proof.session import CheckError, Session

PROOF = Path(probe_extract.__file__).parent


def test_bind_probe_result_sources_current():
    assert probe_extract.translate() == (PROOF / "allocator_hash_probe_source.py").read_text()
    assert bind_extract.translate() == (PROOF / "allocator_radix_slab_source.py").read_text()


def test_bind_probe_result_kernel_and_independent_recheck(tmp_path):
    certificate = tmp_path / "bind-probe.cert"
    for args in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "allocator_bind_probe_result.py")],
                 ["-m", "pcc.proof.recheck", str(certificate)]):
        result = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (result.stdout, result.stderr)


@pytest.mark.parametrize("old,new", [
    ("key,Nothing()),Hit(slot)]]:", "key,Nothing()),Vacancy(slot)]]:"),
    ("target,new_first),Hit(index)]:", "target,new_first),Hit(slot)]:"),
])
def test_false_probe_preservation_rejected(old, new):
    source = (PROOF / "allocator_bind_probe_result.py").read_text()
    assert source.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<false probe preservation>", "pcc.proof.allocator_bind_probe_result",
                                source.replace(old, new))


def test_all_four_slot_rosters_successful_vacancy_and_existing_hits():
    cap, table, span = 4, 3, 100
    orders = [[(start+offset)%cap for offset in range(cap)] for start in range(cap)]
    fresh = reused = old_hits = 0
    for rows in product(range(5), repeat=cap):
        for key in (2, 3, 4):
            for order in orders:
                candidate = probe(order, rows.__getitem__, key, Nothing())
                if not isinstance(candidate, Vacancy):
                    continue
                slot = candidate.index
                assert rows[slot] in (0, 1)
                fresh += rows[slot] == 0
                reused += rows[slot] == 1
                read = lambda node: lambda offset: rows[(offset-64)//8] if node == table and 64<=offset<64+cap*8 else 0
                after = lambda i: bind_table(read, table, cap, slot, key, span, table, 64+i*8)
                assert probe(order, after, key, Nothing()) == Hit(slot)
                for resident in (2, 3, 4):
                    if resident == key:
                        continue
                    for old_order in orders:
                        old_result = probe(old_order, rows.__getitem__, resident, Nothing())
                        if isinstance(old_result, Hit):
                            assert probe(old_order, after, resident, Nothing()) == old_result
                            old_hits += 1
    assert fresh > 0 and reused > 0 and old_hits > 0
    print(f"fresh={fresh} reused={reused} resident_hits={old_hits}")
