"""Exact production-source census and independent atomic word proof."""
import subprocess
import sys
from pathlib import Path
import pytest
from pcc.proof import extract_allocator_cache_sync as extract

PROOF = Path(extract.__file__).parent


def test_cache_sync_source_current():
    assert (PROOF / "allocator_cache_sync_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("old,new", [
    ('atomic_cas_i64(span_cache, cache_slot, span_bits, 0, "acq_rel", "acquire")',
     'atomic_store_i64(span_cache, cache_slot, 0, "release")'),
    ('atomic_load_i64(cache, cache_slot, "acquire")',
     'atomic_load_i64(cache, cache_slot, "relaxed")'),
    ('atomic_store_i32(global_addr("pcc_allocator_granule_span_cache_fill"), 0, value, "release")',
     'store_i32(global_addr("pcc_allocator_granule_span_cache_fill"), 0, value)'),
    ('cached_offset < 65536 and load_i64(int_to_ptr(cached_bits), 0) == 1',
     'cached_offset < 65536'),
])
def test_membership_or_order_change_is_rejected(tmp_path, old, new):
    text = extract.SOURCE.read_text()
    assert old in text
    path = tmp_path / "allocator.py"
    path.write_text(text.replace(old, new, 1))
    with pytest.raises(ValueError, match="unsupported"):
        extract.translate(path)


def test_unaccounted_cache_reader_rejected(tmp_path):
    path = tmp_path / "allocator.py"
    path.write_text(extract.SOURCE.read_text() + """
def missing_reader() -> i64:
    return load_i64(global_addr("pcc_allocator_granule_span_cache"), 0)
""")
    with pytest.raises(ValueError, match="unaccounted"):
        extract.translate(path)


def test_certificate(tmp_path):
    cert = tmp_path / "span-cache-sync.cert"
    for args in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "allocator_cache_sync.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        output = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=600)
        assert output.returncode == 0, (output.stdout, output.stderr)


def test_actual_aarch64_cache_ordering(tmp_path):
    from pcc.frontends.python.pipeline import compile_python
    from pcc.backend.self_backend_dispatch import emit_self_asm
    from pcc.tools.ir_to_obj import emit_object
    triple = "aarch64-unknown-linux-gnu"
    ir = tmp_path / "cache.ll"
    compile_python(str(extract.SOURCE), str(ir), emit_llvm_only=True,
                   python_library=True, backend="self", target_triple=triple)
    text = ir.read_text()
    assembly = emit_self_asm(text)
    obj = emit_object(text, target_triple=triple)
    assert obj[:4] == b"\x7fELF" and int.from_bytes(obj[18:20], "little") == 183
    for name in ("pcc_allocator_granule_radix_span_probe",
                 "pcc_allocator_granule_radix_span_key",
                 "pcc_allocator_granule_span_locked",
                 "pcc_allocator_object_side_slot",
                 "pcc_allocator_granule_object_start_uncached",
                 "pcc_allocator_granule_retire_slab_locked"):
        fn = assembly.split("\n" + name + ":\n", 1)[1].split("\n.globl ", 1)[0]
        if name != "pcc_allocator_granule_retire_slab_locked":
            assert "ldar " in fn or "ldar\t" in fn, name
        if name in ("pcc_allocator_granule_radix_span_key",
                    "pcc_allocator_granule_span_locked",
                    "pcc_allocator_granule_object_start_uncached"):
            assert "stlr " in fn, name
        if name == "pcc_allocator_granule_retire_slab_locked":
            assert "stlr " in fn, name
            assert "casal" in fn or ("ldaxr " in fn and "stlxr " in fn), name
