"""Source-bound prefix proof for the successful slab registration loop."""
import ast
import subprocess
import sys
from pathlib import Path

import pytest

from pcc.proof import extract_allocator_radix_slab as extract
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_slab_projection_is_current():
    assert (PROOF / "allocator_radix_slab_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("old,new", [
    ("while page_index < 16:", "while page_index < 15:"),
    ("_granule_bind_new_locked(base_key + page_index, span)",
     "_granule_bind_new_locked(base_key, span)"),
    ('leaf_slot, 0, ptr_diff(span, null()), "release"',
     'leaf_slot, 8, ptr_diff(span, null()), "release"'),
])
def test_changed_registration_loop_is_refused(tmp_path, old, new):
    original = extract.SOURCE.read_text()
    start = original.index("def _granule_register_slab_layout_locked(")
    end = original.index("def _granule_register_slab_locked(")
    fragment = original[start:end]
    assert old in fragment
    path = tmp_path / "allocator.py"
    path.write_text(original[:start] + fragment.replace(old,new) + original[end:])
    with pytest.raises(ValueError, match="actual radix publication"):
        extract.translate(path)


def test_slab_kernel_and_independent_certificate(tmp_path):
    cert = tmp_path / "slab.certificate"
    for command in (
        ["-m", "pcc.proof", "export", str(cert), str(PROOF / "allocator_radix_slab.py")],
        ["-m", "pcc.proof.recheck", str(cert)],
    ):
        result = subprocess.run([sys.executable, *command], cwd=PROOF.parents[1],
                                capture_output=True, text=True, timeout=600)
        assert result.returncode == 0, (result.stdout, result.stderr)
    assert cert.stat().st_size


def test_false_alias_proposition_is_rejected():
    source = (PROOF / "allocator_radix_slab.py").read_text()
    old = "Eq[offset(x,1)==offset(y,1),False]:"
    assert source.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false slab alias>", "pcc.proof.allocator_radix_slab",
                                source.replace(old, "Eq[offset(x,1)==offset(y,1),True]:"))
    assert error.value.path == "<false slab alias>"


def _registered_pages(path, base, tombstone=False):
    """Run the writer, hash probes and final reader on disjoint, preallocated regions."""
    from tests.python.runtime_body_model import load_functions

    table, span, root = 1 << 16, 2 << 16, 3 << 16
    globals_ = {"pcc_allocator_granule_table": 8, "pcc_allocator_granule_count": 16,
                "pcc_allocator_granule_radix_root": 24}
    words = {8: table, 16: 0, 24: root, table: 256}
    next_node = root + 32768
    for key in range(base, base + 16):
        node = root
        for shift in (36, 24, 12):
            cell = node + ((key >> shift) & 4095) * 8
            if cell not in words:
                words[cell] = next_node
                next_node += 32768
            node = words[cell]

    def load(node, offset, *args):
        return words.get(node + offset, 0)

    def store(node, offset, value, *args):
        words[node + offset] = value

    scope = dict(
        global_addr=globals_.__getitem__, global_load_ptr=lambda name: words[globals_[name]],
        null=lambda: 0, ptr_is_null=lambda p: int(p == 0), ptr_add=lambda p, n: p + n,
        int_to_ptr=lambda p: p, ptr_diff=lambda p, q: p - q,
        load_i64=load, atomic_load_i64=load, store_i64=store, atomic_store_i64=store,
        logical_shift_right_i64=lambda a, n: (a % 2**64) >> n,
        wrapping_mul_i64=lambda x, y: (x * y) % 2**64,
        _granule_reserve_locked=lambda count: 0, _span_new_layout=lambda *args: span,
    )
    load_functions(path, {"_granule_register_slab_layout_locked", "_granule_radix_walk"}, scope)
    if tombstone:
        first = scope["_granule_hash"](base) & 255
        words[table + 64 + first * 8] = -1
        words[16] = 1
    assert scope["_granule_register_slab_layout_locked"](base << 12, 2, 0, 48) == 1
    assert words[16] == 16
    keys = table + 64
    assert {load(keys, i * 8): load(keys + 256 * 8, i * 8)
            for i in range(256) if load(keys, i * 8)} == dict.fromkeys(range(base, base + 16), span)
    return [scope["_granule_radix_walk"](base + i) == span for i in range(16)]


@pytest.mark.parametrize("boundary", [4096, 2**24, 2**36, 2**48])
@pytest.mark.parametrize("tombstone", [False, True])
def test_registration_retains_all_sixteen_entries(boundary, tombstone):
    start = boundary - (16 if boundary == 2**48 else 6)
    assert all(_registered_pages(extract.SOURCE, start, tombstone))


@pytest.mark.parametrize("owner,anchor", [
    ("_granule_bind_new_locked", "    return 1"),
    ("_granule_find_slot", "    mask: i64"),
    ("_granule_hash", "    value: i64"),
    ("_granule_radix_walk", "(key & 4095) * 8"),
])
def test_successful_hash_bind_alone_cannot_prove_the_walk(tmp_path, owner, anchor):
    text = extract.SOURCE.read_text()
    node, = [n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == owner]
    original = ast.get_source_segment(text, node)
    assert text.count(original) == original.count(anchor) == 1
    if owner == "_granule_radix_walk":
        changed = "(key & 2047) * 8"
    else:
        changed = ("    if key > 4090:\n"
                   "        atomic_store_i64(_granule_radix_leaf_slot_locked(key - 1), 0, 0, \"release\")\n"
                   + anchor)
    source = tmp_path / "allocator.py"
    source.write_text(text.replace(original, original.replace(anchor, changed)))
    # Registration still returned success and bound all 16 keys. A changed
    # reader misses six pages. The extra writer loses all but the last page.
    pages = _registered_pages(source, 4090)
    assert sum(pages) == (10 if owner == "_granule_radix_walk" else 1)
    with pytest.raises(ValueError, match="actual radix"):
        extract.translate(source)


@pytest.mark.parametrize("change", [
    "wrapping_mul_i64 = other",
    "def replace():\n    global wrapping_mul_i64\n    wrapping_mul_i64 = other",
])
def test_changed_hash_binding_is_not_assumed_pure(tmp_path, change):
    path = tmp_path / "allocator.py"
    path.write_text(extract.SOURCE.read_text() + "\n" + change + "\n")
    with pytest.raises(ValueError, match="wrapping_mul_i64"):
        extract.translate(path)


def test_writing_a_radix_node_instead_of_the_counter_breaks_the_projection():
    model = extract.translate()
    original = "counter, 0, bind_table("
    assert model.count(original) == 1
    changed = model.replace(original, "node, 0, bind_table(")
    session = Session()
    session._check_source("<aliased hash>", "pcc.proof.allocator_radix_slab_source", changed)
    with pytest.raises(CheckError) as error:
        session._check_source("<slab>", "pcc.proof.allocator_radix_slab",
                              (PROOF / "allocator_radix_slab.py").read_text())
    assert error.value.path == "<slab>"
