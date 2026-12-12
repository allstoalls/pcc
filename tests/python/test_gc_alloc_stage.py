"""Remaining allocation-stage retirement and thread-exit contracts."""
from pathlib import Path

from tests.python.runtime_body_model import load_functions


SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_gc_alloc_stage.py"


def ring_model():
    words, events = {}, []
    def read(base, offset):
        return words.get((base, offset), 0)
    def write(base, offset, value):
        words[base, offset] = value
    def add(op, base, offset, value, order):
        assert (op, order) == ("add", "relaxed")
        old = read(base, offset)
        write(base, offset, old + value)
        return old
    ns = dict(null=lambda: 0, ptr_is_null=lambda value: not value,
              int_to_ptr=int, ptr_add=lambda p, o: p + o, global_addr=lambda n: n,
              global_load_ptr=lambda n: read(n, 0), global_store_ptr=lambda n, v: write(n, 0, v),
              load_i32=read, load_i64=read, load_ptr=read, store_i32=write, store_i64=write,
              atomic_load_i64=lambda p, o, order: read(p, o),
              atomic_store_i64=lambda p, o, v, order: write(p, o, v), atomic_rmw_i64=add,
              pcc_py_gc_minor_graph_lock=lambda: events.append("lock"),
              pcc_py_gc_minor_graph_unlock=lambda: events.append("unlock"))
    load_functions(SOURCE, {"pcc_gc_alloc_stage_thread_exit", "pcc_gc_alloc_stage_drain_locked"}, ns)
    return ns, words, events


def test_thread_without_a_ring_leaves_without_graph_lock():
    ns, words, events = ring_model()
    ns["pcc_gc_alloc_stage_thread_exit"]()
    assert events == [] and not words


def test_exit_drains_current_and_foreign_rings_before_releasing_its_own():
    ns, words, events = ring_model()
    a, b = 4096, 32768
    words["pcc_gc_alloc_stage_local_ring", 0] = a
    words["pcc_gc_alloc_stage_rings", 0] = a
    words[a, ns["_RING_NEXT"]] = b
    for r, head, tail in ((a, 63, 67), (b, 90, 92)):
        words[r, ns["_RING_HEAD"]] = head
        words[r, ns["_RING_TAIL"]] = tail
        words[r, ns["_RING_OWNED"]] = 1
    ns["pcc_gc_alloc_stage_thread_exit"]()
    assert events == ["lock", "unlock"]
    assert words[a, ns["_RING_HEAD"]] == 67 and words[b, ns["_RING_HEAD"]] == 92
    assert words[a, ns["_RING_OWNED"]] == 0 and words[b, ns["_RING_OWNED"]] == 1
    assert words["pcc_gc_alloc_stage_published", 0] == 6
    assert words["pcc_gc_alloc_stage_local_ring", 0] == 0
    assert ns["pcc_gc_alloc_stage_drain_locked"]() == 0


def test_nested_drain_does_not_consume_an_outer_drain():
    ns, words, events = ring_model()
    words["pcc_gc_alloc_stage_draining", 0] = 1
    assert ns["pcc_gc_alloc_stage_drain_locked"]() == 0
    assert words == {("pcc_gc_alloc_stage_draining", 0): 1}
