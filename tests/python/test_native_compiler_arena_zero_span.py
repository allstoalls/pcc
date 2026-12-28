"""Exercise the compiler arena's native scalar and record addressing."""

import subprocess
import os
from pathlib import Path

import pytest


PROGRAM = '''probe_backend = extern("pcc_gc_backend", (), c_int64)

def check_records():
    arena = CompilerIntArena(1)
    # Force growth, then read the same storage at three record widths.
    arena.append2(-1, 2)
    arena.append3(3, -4, 5)
    arena.append4(6, 7, 8, -9)
    arena.append3(10, 11, 12)
    assert len(arena) == 12
    a: CompilerInt2 = arena.get2_unchecked(1)
    b: CompilerInt3 = arena.get3_unchecked(2)
    c: CompilerInt4 = arena.get4_unchecked(2)
    assert a.first == 3 and a.second == -4
    assert b.first == 7 and b.second == 8 and b.third == -9
    assert c.first == -9 and c.second == 10 and c.third == 11 and c.fourth == 12
    # Setters take scalar offsets, including unaligned record starts.
    arena.set2_unchecked(1, 101, 102)
    arena.set3_unchecked(7, -107, 108, 109)
    assert arena.get(0) == -1 and arena.get(1) == 101 and arena.get(2) == 102
    assert arena.get(3) == -4 and arena.get(6) == 7 and arena.get(7) == -107
    assert arena.get(8) == 108 and arena.get(9) == 109 and arena.get(10) == 11
    assert c.first == -9 and c.second == 10
    arena.append(13)
    assert arena.get_unchecked(12) == 13
    arena.set_unchecked(12, -13)
    assert arena.get_unchecked(12) == -13
    arena.close()

def main():
    backend = probe_backend()
    check_records()
    pairs = CompilerIntArena(1)
    assert pairs.first_pair_value(0) == -1
    for i in range(256):
        pairs.append2(256 - i, 100 + i)
    pairs.append2(1, 5000)
    pairs.append(0)
    assert pairs.first_pair_value(256) == 100
    assert pairs.first_pair_value(0) == -1
    assert pairs.first_pair_value(1) == 355
    pairs.set(510, 2)
    assert pairs.first_pair_value(1) == 5000
    pairs.close()
    arena = CompilerIntArena(1)
    assert arena.uses_native_storage
    arena.append(13)
    arena.append_zeros(8193)
    arena.append(-7)
    assert len(arena) == 8195
    assert arena.get(0) == 13
    assert arena.get(1) == 0
    assert arena.get(4096) == 0
    assert arena.get(8193) == 0
    assert arena.get(8194) == -7
    arena.close()
    print('arena-zero-span-ok', backend)

main()
'''


def test_record_access_uses_one_native_base_per_operation(monkeypatch):
    from pcc.backend import self_backend_value_arena as storage

    arena = storage.CompilerIntArena()
    writes = []
    values = {}

    def store(base, offset, value):
        writes.append((base, offset))
        values[base + offset] = value

    monkeypatch.setattr(storage, "int_to_ptr", lambda address: address)
    monkeypatch.setattr(storage, "store_i64", store)
    reads = []

    def load(base, offset):
        reads.append((base, offset))
        return values[base + offset]

    monkeypatch.setattr(storage, "load_i64", load)
    arena._address = 4096
    arena._capacity = 9
    try:
        arena.append2(1, 2)
        arena.append3(3, 4, 5)
        arena.append4(6, 7, 8, 9)
        arena.set2_unchecked(1, -2, -3)
        arena.set3_unchecked(4, -5, -6, -7)
        assert arena.get2_unchecked(1) == storage.CompilerInt2(-3, 4)
        assert arena.get3_unchecked(2) == storage.CompilerInt3(-7, 8, 9)
        assert arena.get4_unchecked(1) == storage.CompilerInt4(-5, -6, -7, 8)
        assert writes == [
            (4096 + start * 8, lane * 8)
            for start, count in ((0, 2), (2, 3), (5, 4), (1, 2), (4, 3))
            for lane in range(count)
        ]
        assert reads == [
            (4096 + start * 8, lane * 8)
            for start, count in ((2, 2), (6, 3), (4, 4))
            for lane in range(count)
        ]
    finally:
        arena._address = 0
        arena.close()


def test_append_reloads_moved_storage_and_publishes_only_complete_records(monkeypatch):
    from pcc.backend import self_backend_value_arena as storage

    arena = storage.CompilerIntArena()
    writes = []

    def move(instance, required):
        assert instance is arena and required == 5
        instance._address = 8192
        instance._capacity = 5

    def fail_on_last(base, offset, value):
        assert len(arena) == 1
        writes.append((base, offset, value))
        if offset == 24:
            raise OverflowError("last lane")

    monkeypatch.setattr(storage.CompilerIntArena, "_grow", move)
    monkeypatch.setattr(storage, "store_i64", fail_on_last)
    arena._address = 4096
    arena._capacity = arena._length = 1
    try:
        with pytest.raises(OverflowError, match="last lane"):
            arena.append4(11, 12, 13, 14)
        assert writes == [(8200, lane * 8, 11 + lane) for lane in range(4)]
        assert len(arena) == 1
    finally:
        arena._address = 0
        arena.close()


def test_compiler_arena_zero_span_runs_natively(
    tmp_path, python_program_compiler, pcc_runtime_archive,
):
    source = tmp_path / 'arena_zero_span.py'
    # Compiler internals join the bootstrap closure, not the ordinary app
    # provider allow-list. Compile the actual class source into this probe.
    arena_source = (Path(__file__).absolute().parents[2]
                    / 'pcc/backend/self_backend_value_arena.py')
    source.write_text(arena_source.read_text() + '\n' + PROGRAM, encoding='utf-8')
    binary = tmp_path / 'arena_zero_span'
    python_program_compiler(
        str(source), str(binary), backend='self',
        runtime_archive=str(pcc_runtime_archive),
    )
    for backend in (0,):
        result = subprocess.run(
            [str(binary)], capture_output=True, text=True, timeout=30,
            env=dict(os.environ, PCC_GC_BACKEND=str(backend), PATH='/nonexistent',
                     PCC_HOST_PYTHON='/nonexistent/python', PCC_HOST_PCC='/nonexistent/pcc'),
        )
        assert result.returncode == 0, result.stderr
        assert result.stdout == f'arena-zero-span-ok {backend}\n'
