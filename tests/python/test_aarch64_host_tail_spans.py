"""Private host tail-run ownership must preserve every published snapshot."""
import pytest

from pcc.backend.self_backend_value_arena import CompilerIntArena, CompilerRecordSpanArena

@pytest.mark.parametrize("enabled", [False, True])
def test_tail_run_snapshot_cursor_and_other_owner(enabled):
    spans = CompilerRecordSpanArena()
    cursor = CompilerIntArena()
    try:
        spans.host_tail_runs = enabled
        source = spans.new_span()
        copy = spans.new_span()
        for i in range(5000):
            spans.append(source, i)
        if enabled:
            assert spans.nodes._length == 3
            assert spans.runs._length == 5000
        spans.extend(copy, source)
        spans.append(source, 5000)
        assert spans.diagnostic_values(copy) == list(range(5000))
        spans.start_cursor(source, cursor)
        spans.append(source, 5001)
        current = []
        while True:
            record = spans.next_record(cursor)
            if record < 0:
                break
            current.append(record)
        assert current == list(range(5001))
        spans.extend(source, source)
        spans.append(copy, 99999)
        spans.append(source, 88888)
        spans.append(copy, 99998)
        assert spans.diagnostic_values(copy) == list(range(5000)) + [99999, 99998]
        assert spans.diagnostic_values(source) == list(range(5002)) * 2 + [88888]
        spans.reset()
        span = spans.new_span()
        spans.append(span, 2)
        assert spans.diagnostic_values(span) == [2]
    finally:
        cursor.close()
        spans.close()

@pytest.mark.parametrize("owner", ["runs", "nodes", "spans"])
def test_tail_run_growth_failure_rolls_back(monkeypatch, owner):
    arena = CompilerRecordSpanArena()
    try:
        arena.host_tail_runs = True
        span = arena.new_span()
        arena.append(span, 10)
        arena.append(span, 11)
        observed = getattr(arena, owner)
        name = "append" if owner == "runs" else "set_unchecked"
        original = getattr(CompilerIntArena, name)
        raised = RuntimeError("injected growth failure")
        fired = False
        def fail_after(self, *args):
            nonlocal fired
            result = original(self, *args)
            if self is observed and not fired:
                fired = True
                raise raised
            return result
        with monkeypatch.context() as patch:
            patch.setattr(CompilerIntArena, name, fail_after)
            with pytest.raises(RuntimeError) as failure:
                arena.append(span, 12)
            assert failure.value is raised
        assert arena.diagnostic_values(span) == [10, 11]
        arena.append(span, 13)
        assert arena.diagnostic_values(span) == [10, 11, 13]
    finally:
        arena.close()

def test_bulk_copy_seals_tail_before_append():
    arena = CompilerRecordSpanArena()
    out = CompilerIntArena()
    try:
        arena.host_tail_runs = True
        span = arena.new_span()
        for i in range(10):
            arena.append(span, i)
        arena.copy_ids(span, out)
        arena.append(span, 10)
        assert out._values == list(range(10))
        assert arena.diagnostic_values(span) == list(range(11))
    finally:
        out.close()
        arena.close()
