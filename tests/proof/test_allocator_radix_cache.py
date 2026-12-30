"""Source-bound cache projection and independent proof checks."""
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.proof import extract_allocator_radix_cache as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_projection_is_current():
    assert (PROOF / "allocator_radix_cache_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("name,old,new", [
    ("_granule_radix_span_probe", "cached_page >= 0", "cached_page >= -1"),
    ("_granule_radix_span_key", "cached_page < 16", "cached_page < 17"),
    ("_granule_radix_span_probe", "& 4095", "& 127"),
    ("_granule_radix_span_key", "load_i64(span, 0) == 1", "load_i64(span, 0) == 2"),
    ("_granule_radix_span_key", "store_i64(cache, cache_slot,", "store_i64(cache, cache_slot + 8,"),
])
def test_changed_cache_body_is_refused(tmp_path, name, old, new):
    text = extract.SOURCE.read_text()
    start = text.index("def " + name + "(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1
    path = tmp_path / "allocator.py"
    path.write_text(text[:start] + body.replace(old, new) + text[end:])
    with pytest.raises(ValueError, match="actual radix cache"):
        extract.translate(path)


def test_changed_cache_storage_is_refused(tmp_path):
    text = extract.SOURCE.read_text()
    old = 'define_global_i32("pcc_allocator_granule_span_cache_fill", 1)'
    assert text.count(old) == 1
    path = tmp_path / "allocator.py"
    path.write_text(text.replace(old, old.replace(", 1)", ", 0)")))
    with pytest.raises(ValueError, match="radix cache storage"):
        extract.translate(path)


def test_kernel_and_independent_certificate(tmp_path):
    cert = tmp_path / "cache.certificate"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "allocator_radix_cache.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (result.stdout, result.stderr)
    assert cert.stat().st_size


def test_false_below_base_hit_is_not_provable():
    source = (PROOF / "allocator_radix_cache.py").read_text()
    old = "Eq[page_in_slab(key,base),False]:"
    assert source.count(old) == 2
    with pytest.raises(CheckError):
        Session()._check_source("<false cache hit>", "pcc.proof.allocator_radix_cache",
                                source.replace(old, "Eq[page_in_slab(key,base),True]:", 1))
