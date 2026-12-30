"""Source-bound one-shot census, actual body projection and rejection controls."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_object_census as extract
from pcc.proof import object_census_source as source
from pcc.proof.session import CheckError, Session

PROOF = Path(extract.__file__).parent


def test_census_projection_is_current():
    assert (PROOF / "object_census_source.py").read_text() == extract.translate()


@pytest.mark.parametrize("owner,old,new", [
    ("allocator", "if total < capacity:", "if total <= capacity:"),
    ("allocator", "== key:", "!= key:"),
    ("allocator", "== GC_STATE_LIVE:", "!= GC_STATE_LIVE:"),
    ("allocator", "state_offset = COMPACT_STATE_OFFSET", "state_offset = GRANULE_STATE_OFFSET"),
    ("allocator", "SPAN_LIST_OFFSET = 88", "SPAN_LIST_OFFSET = 80"),
    ("allocator", "SPAN_LIST_OFFSET = 88", "SPAN_LIST_OFFSET = 88\nSPAN_LIST_OFFSET: i64 = 80"),
    ("allocator", "SPAN_LIST_OFFSET = 88", "SPAN_LIST_OFFSET = 88\nSPAN_LIST_OFFSET -= 8"),
    ("allocator", "SPAN_LIST_OFFSET = 88",
     "SPAN_LIST_OFFSET = 88\ndef change_offset():\n    global SPAN_LIST_OFFSET\n    SPAN_LIST_OFFSET = 80"),
    ("allocator", "from pcc import i64", "from pcc import i32 as i64"),
    ("index", "from pcc import i64", "from pcc import i32 as i64"),
    ("index", "if total < capacity:", "if total <= capacity:"),
    ("index", "if ptr_is_null(obj) == 0:", "if ptr_is_null(obj) != 0:"),
])
def test_changed_census_rejected(tmp_path, owner, old, new):
    text = (extract.ALLOCATOR if owner == "allocator" else extract.INDEX).read_text()
    assert old in text
    changed = tmp_path / "changed.py"
    changed.write_text(text.replace(old, new))
    with pytest.raises(ValueError):
        extract.translate(**{owner: changed})


def test_local_name_does_not_rebind_census_offset(tmp_path):
    changed = tmp_path / "local.py"
    changed.write_text(extract.ALLOCATOR.read_text() + "\ndef unrelated():\n    SPAN_LIST_OFFSET = 80\n")
    assert extract.translate(allocator=changed) == extract.translate()


def test_census_kernel_and_independent_certificate(tmp_path):
    certificate = tmp_path / "census.certificate"
    for args in (
        ["-m", "pcc.proof", "export", str(certificate), str(PROOF / "object_census.py")],
        ["-m", "pcc.proof.recheck", str(certificate)],
    ):
        run = subprocess.run([sys.executable, *args], cwd=PROOF.parents[1], capture_output=True,
                             text=True, timeout=600)
        assert run.returncode == 0, (run.stdout, run.stderr)
    assert certificate.stat().st_size > 0


def test_false_count_is_rejected():
    text = (PROOF / "object_census.py").read_text()
    old = "actual_count(cells,matches,total),total+length(kept(cells,matches))]"
    assert text.count(old) == 1
    with pytest.raises(CheckError) as error:
        Session()._check_source("<false census count>", "pcc.proof.object_census",
                                text.replace(old, old[:-1] + "+1]"))
    assert error.value.path == "<false census count>"


def load_body(path, name, bindings):
    node = extract.function(ast.parse(path.read_text()), name)
    node.decorator_list = []
    env = {"i64": int, **bindings}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(path), "exec"), env)
    return env[name]


@pytest.mark.parametrize("capacity", [0, 1, 2, 3, 4, 7])
@pytest.mark.parametrize("mask", [0, 2, 3])
def test_actual_small_census_body(capacity, mask):
    # Valid abstract descriptor and cell addresses; absent entries reject any
    # out-of-order read. Both layouts are tested, not assumed on native host.
    table = 1024
    cap = 7
    keys = table + 64
    spans = keys + cap * 8
    a, b = 0x10000, 0x20000
    ac, bc = 0x1000, 0x2000
    raw, discarded = 0x3000, 0x4000
    words = {table: cap}
    words.update({keys + 8*i: key for i, key in enumerate(
        [0, -1, a//4096, a//4096+1, b//4096, 0x30000//4096, 0x40000//4096])})
    words.update({spans + 8*i: span for i, span in enumerate([0, 0, ac, ac, bc, raw, discarded]) if span})
    words.update({ac: 1, ac+88: 0, ac+8: 80, ac+16: a, ac+24: 3, ac+120: 32,
                  bc: 1, bc+88: 2, bc+8: 96, bc+16: b, bc+24: 2, bc+120: 48,
                  raw: 0, discarded: 1, discarded+88: 4})
    live = extract.CONSTANTS["GC_STATE_LIVE"]
    cells = [a+32, a+112, a+192, b+48, b+144]
    states = [live, 0, live, live, 0]
    for obj,state,prefix in zip(cells, states, [32,32,32,48,48]):
        words[obj+(-8 if prefix==32 else -48)] = state
    flags = {cells[0]: 3, cells[2]: 2, cells[3]: 1}
    reads = []
    writes = {}
    def flag_read(obj, offset):
        assert offset == 12 and obj in flags
        reads.append(obj)
        return flags[obj]
    def store(out, offset, obj):
        assert out == 9999 and offset % 8 == 0 and offset//8 < capacity
        assert offset not in writes
        writes[offset] = obj
    fn = load_body(extract.ALLOCATOR, "pcc_allocator_object_cells_enumerate", {
        **extract.CONSTANTS, "global_load_ptr": lambda name: table,
        "ptr_is_null": lambda p: p == 0, "load_i64": lambda p,o: words[p+o],
        "ptr_add": lambda p,o: p+o, "atomic_load_i64": lambda p,o,order: words[p+o],
        "int_to_ptr": int, "load_ptr": lambda p,o: words[p+o],
        "logical_shift_right_i64": lambda a,n: a >> n,
        "ptr_diff": lambda a,b: a-b, "null": lambda: 0,
        "load_i32": flag_read, "store_ptr": store,
    })
    expected = [o for o in cells if o in flags and flags[o] & mask == mask]
    assert fn(9999 if capacity else 0, capacity, mask) == len(expected)
    assert reads == [cells[0], cells[2], cells[3]]
    assert list(writes.values()) == expected[:capacity]
    matching = lambda o: source.small_match(states[cells.index(o)], o in flags and flags[o]&mask==mask)
    assert source.actual_count(cells, matching, 0) == len(expected)
    assert source.actual_writes(cells, matching, 0, capacity) == expected[:capacity]
    for i in range(capacity+2):
        assert source.actual_output(cells,matching,0,capacity,i,123) == (
            expected[i] if i < min(capacity,len(expected)) else 123)


@pytest.mark.parametrize("capacity", [0, 1, 2, 4])
def test_actual_managed_census_body(capacity):
    slots = 2048
    objects = [111, 0, 222, 333]
    flags = {111: 2, 222: 0, 333: 3}
    output = {}
    reads = []
    def read_flag(obj, offset):
        assert offset == 12
        reads.append(obj)
        return flags[obj]
    def store(out, offset, obj):
        assert out == 9999 and offset % 8 == 0 and offset//8 < capacity
        output[offset] = obj
    fn = load_body(extract.INDEX, "pcc_gc_managed_pointer_index_enumerate", {
        "global_load_ptr": lambda name: slots, "ptr_is_null": lambda p: p==0,
        "global_addr": lambda name: 1024, "load_i64": lambda p,o: len(objects),
        "load_ptr": lambda p,o: objects[o//8], "load_i32": read_flag,
        "store_ptr": store,
    })
    assert fn(9999 if capacity else 0,capacity,2)==2
    assert reads == [111,222,333]
    assert list(output.values()) == [111,333][:capacity]


@pytest.mark.parametrize("path,name", [
    (extract.ALLOCATOR, "pcc_allocator_object_cells_enumerate"),
    (extract.INDEX, "pcc_gc_managed_pointer_index_enumerate"),
])
def test_absent_census_table_returns_zero(path, name):
    fn = load_body(path, name, {"global_load_ptr": lambda name: 0,
                                "ptr_is_null": lambda p: p == 0})
    assert fn(0, 0, 2) == 0
