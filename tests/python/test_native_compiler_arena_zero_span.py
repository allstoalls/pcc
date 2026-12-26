"""Exercise the compiler arena's native scalar and record addressing."""

import subprocess
import os
from pathlib import Path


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
    bases = []
    values = {}

    def offset(base, delta):
        bases.append((base, delta))
        return base + delta

    monkeypatch.setattr(storage, "int_to_ptr", lambda address: address)
    monkeypatch.setattr(storage, "ptr_add", offset)
    monkeypatch.setattr(storage, "store_i64", lambda p, i, v: values.__setitem__(p + i, v))
    monkeypatch.setattr(storage, "load_i64", lambda p, i: values[p + i])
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
        assert bases == [(4096, i * 8) for i in (0, 2, 5, 1, 4, 2, 6, 4)]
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
