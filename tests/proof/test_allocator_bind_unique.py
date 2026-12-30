"""Source binding, counterexamples and independent checking of bind uniqueness."""
import ast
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


def test_bind_unique_projection_is_current():
    assert probe_extract.translate() == (PROOF / "allocator_hash_probe_source.py").read_text()
    assert bind_extract.translate() == (PROOF / "allocator_radix_slab_source.py").read_text()


def test_binding_must_reject_even_a_hit_at_physical_zero(tmp_path):
    text = probe_extract.SOURCE.read_text()
    owner, = [node for node in ast.parse(text).body if isinstance(node, ast.FunctionDef)
              and node.name == "_granule_bind_new_locked"]
    original = ast.get_source_segment(text, owner)
    assert original.count("if slot >= 0:") == 1
    modified = tmp_path / "allocator.py"
    modified.write_text(text.replace(original, original.replace("if slot >= 0:", "if slot > 0:")))
    with pytest.raises(ValueError):
        probe_extract.translate(modified)
    with pytest.raises(ValueError):
        bind_extract.translate(modified)


def test_bind_unique_kernel_and_independent_recheck(tmp_path):
    certificate = tmp_path / "bind.cert"
    for args in (["-m", "pcc.proof", "export", str(certificate), str(PROOF / "allocator_bind_unique.py")],
                 ["-m", "pcc.proof.recheck", str(certificate)]):
        run = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                             capture_output=True, text=True, timeout=600)
        assert run.returncode == 0, (run.stdout, run.stderr)


@pytest.mark.parametrize("old,new", [
    ("-> Eq[read(index)==key,False]:", "-> Eq[read(index)==key,True]:"),
    ("64+j*8),False]:", "64+j*8),True]:"),
])
def test_false_bind_claim_rejected(old, new):
    text = (PROOF / "allocator_bind_unique.py").read_text()
    assert text.count(old) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<false bind claim>", "pcc.proof.allocator_bind_unique", text.replace(old, new))


@pytest.mark.parametrize("rows,slot", [
    ((12, 17, 0, 0, 0, 0, 0, 9), 2),
    ((12, 17, 0, 0, 0, 0, 0, 1), 7),
])
def test_binding_new_key_preserves_existing_live_pairs(rows, slot):
    roster = [7, 0, 1, 2, 3, 4, 5, 6]
    table, cap, target, span = 3, 8, 23, 48
    assert probe(roster, rows.__getitem__, target, Nothing()) == Vacancy(slot)
    words = {64+i*8:key for i, key in enumerate(rows)}
    words.update({64+cap*8+i*8:110+i for i in range(cap)})
    read = lambda node: lambda off: words.get(off, 0) if node == table else 0
    after = lambda i: bind_table(read, table, cap, slot, target, span, table, 64+i*8)
    assert probe(roster, after, target, Nothing()) == Hit(slot)
    for i, key in enumerate(rows):
        if key > 1:
            assert after(i) == key and probe(roster, after, key, Nothing()) == Hit(i)
            assert bind_table(read, table, cap, slot, target, span, table, 64+cap*8+i*8) == 110+i
    live = [after(i) for i in range(cap) if after(i) > 1]
    assert len(live) == len(set(live))


def test_vacancy_alone_is_not_a_global_absence_proof():
    # This is solely an abstract counterexample to dropping the premise:
    # a key behind an empty slot is not reachable by this finite search.
    rows = (0, 9, 0, 0)
    assert probe([0, 1, 2, 3], rows.__getitem__, 9, Nothing()) == Vacancy(0)
    assert rows[1] == 9
