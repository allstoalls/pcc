"""The raw-int ABI must not discard the native regex NEW-ref contract."""

import os
from pathlib import Path
import subprocess

import pytest


def _assert_match_object_ownership(output: str, expected: int):
    first, second, raw1, raw2, chunks0, chunks1, chunks2 = map(int, output.split())
    assert first == second == expected
    # Requested allocator bytes include the separately bounded young log
    # (freestanding_gc_tracking._YOUNG_CHUNK_BYTES/_YOUNG_LOG_MAX_CHUNKS).
    # Subtract only the *measured* delta of those live 8 KiB chunks; object
    # retention keeps its original strict 16 KiB budget. The existing native
    # young_log_bound.c gate tests the process-wide cap and no-net-growth
    # collection behavior independently.
    assert all(0 <= chunks <= 128 for chunks in (chunks0, chunks1, chunks2))
    log1 = 8192 * (chunks1 - chunks0)
    log2 = 8192 * (chunks2 - chunks1)
    objects1, objects2 = raw1 - log1, raw2 - log2
    evidence = {
        "raw_requested_growth": (raw1, raw2),
        "young_log_chunks": (chunks0, chunks1, chunks2),
        "young_log_requested_growth": (log1, log2),
        "object_requested_growth": (objects1, objects2),
    }
    assert raw1 < 16384 + 8192 * (128 - chunks0), evidence
    assert raw2 < 16384 + 8192 * (128 - chunks1), evidence
    assert objects1 < 16384 and objects2 < 16384, evidence


def test_match_ownership_accounting_still_rejects_object_growth_and_bad_counts():
    # Actual observed hit (four new log chunks each batch) and miss controls.
    _assert_match_object_ownership("2000 2000 32768 32768 2 6 10", 2000)
    _assert_match_object_ownership("0 0 0 0 2 2 2", 0)
    # A 16 KiB object leak still fails, including when log chunks shrink
    # enough to conceal the leak in the raw requested-byte delta.
    for invalid in (
        "2000 2000 49152 32768 2 6 10",
        "2000 2000 -16384 0 6 2 2",
        "2000 2000 32768 32768 125 129 133",
        "1999 2000 32768 32768 2 6 10",
    ):
        with pytest.raises(AssertionError):
            _assert_match_object_ownership(invalid, 2000)


@pytest.mark.parametrize("call,text,expected", [
    ("PATTERN.match(text)", "hello", 2000),
    ('re.match(r"([a-z]+)", text)', "hello", 2000),
    ('re.match(r"([a-z]+)", text)', "123", 0),
    ("OPCODE.match(text)", "%slot = alloca i64", 2000),
    ("HEADER.match(text)", "define", 2000),
])
def test_regex_results_are_owned_in_raw_scaffold_modules(
    tmp_path: Path, pcc_runtime_archive, call, text, expected,
):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "regex_owner.py"
    source.write_text(r'''import re
from pcc.extern import c_int64, extern
from pcc.unsafe import global_addr, atomic_load_i32
live_bytes = extern("pcc_os_heap_in_use_bytes", (), c_int64)
def young_log_chunks() -> int:
    return atomic_load_i32(global_addr("pcc_gc_young_log_chunk_count"), 0, "acquire")
PATTERN = re.compile(r"([a-z]+)")
OPCODE = re.compile(r"^\s*(?:%[\w\.]+\s*=\s*)?(\w+)")
HEADER = re.compile(r" (?P<name>\w+) ", re.VERBOSE)
def scan(text: str, count: int) -> int:
    index = 0
    hits = 0
    while index < count:
        match = CALL
        if match is not None:
            hits += match.start() + 1
        index += 1
    return hits
def main():
    scan(TEXT, 8)
    chunks0 = young_log_chunks()
    before = live_bytes()
    assert chunks0 == young_log_chunks()
    first = scan(TEXT, 2000)
    chunks1 = young_log_chunks()
    middle = live_bytes()
    assert chunks1 == young_log_chunks()
    second = scan(TEXT, 2000)
    chunks2 = young_log_chunks()
    after = live_bytes()
    assert chunks2 == young_log_chunks()
    print(first, second, middle - before, after - middle, chunks0, chunks1, chunks2)
main()
'''.replace("CALL", call).replace("TEXT", repr(text)))
    binary = tmp_path / "regex_owner"
    compile_python(str(source), str(binary), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], env=dict(os.environ, PCC_GC_BACKEND="0"),
                         capture_output=True, text=True, timeout=15)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    _assert_match_object_ownership(ran.stdout, expected)


def test_dynamic_regex_compile_releases_pattern_and_argument(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    source = tmp_path / "dynamic_compile_owner.py"
    source.write_text('''import re
from pcc.extern import extern, c_int64
from pcc.unsafe import global_addr, atomic_load_i32
live = extern("pcc_os_heap_in_use_bytes", (), c_int64)
def young_log_chunks() -> int:
    return atomic_load_i32(global_addr("pcc_gc_young_log_chunk_count"), 0, "acquire")
def scan(prefix: str, count: int):
    index = 0
    hits = 0
    while index < count:
        pattern = re.compile("^" + prefix + "$", 0)
        match = pattern.match(prefix)
        if match is not None:
            hits += 1
        index += 1
    return hits
def main():
    scan("alpha", 8)
    chunks0 = young_log_chunks()
    before = live()
    first = scan("alpha", 1000)
    chunks1 = young_log_chunks()
    middle = live()
    second = scan("alpha", 1000)
    chunks2 = young_log_chunks()
    after = live()
    print(first, second, middle - before, after - middle, chunks0, chunks1, chunks2)
main()
''')
    binary = tmp_path / "dynamic_compile_owner"
    compile_python(str(source), str(binary), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        ran = subprocess.run([str(binary)], env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
                             capture_output=True, text=True, timeout=20)
        assert ran.returncode == 0, ran.stdout + ran.stderr
        _assert_match_object_ownership(ran.stdout, 1000)


def test_regex_sub_consumes_temporary_operands(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    source = tmp_path / "regex_sub_owners.py"
    source.write_text('''import re
from pcc.extern import extern, c_int64
live = extern("pcc_os_heap_in_use_bytes", (), c_int64)
def scan(prefix: str, text: str, count: int):
    index = 0
    hits = 0
    while index < count:
        result = re.sub("^" + prefix.strip() + "$", prefix.strip(), text.strip())
        if result == "alpha":
            hits += 1
        index += 1
    return hits
def main():
    scan(" alpha ", " alpha ", 8)
    before = live()
    first = scan(" alpha ", " alpha ", 1000)
    middle = live()
    second = scan(" alpha ", " alpha ", 1000)
    print(first, second, middle - before, live() - middle)
main()
''')
    binary = tmp_path / "regex_sub_owners"
    compile_python(str(source), str(binary), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    ran = subprocess.run([str(binary)], env=dict(os.environ, PCC_GC_BACKEND="0"),
                         capture_output=True, text=True, timeout=20)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    first, second, growth1, growth2 = map(int, ran.stdout.split())
    assert first == second == 1000
    assert growth1 < 16384 and growth2 < 16384, (growth1, growth2)


def test_regex_sub_evaluation_order_and_argument_error_cleanup(tmp_path, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python
    source = tmp_path / "regex_sub_order.py"
    source.write_text('''import re
import gc
events = []
def part(index: int) -> str:
    events.append(index)
    gc.collect()
    if index == 2:
        return "b"
    return "a"
def count() -> int:
    events.append(4)
    gc.collect()
    return 1
def fail() -> str:
    gc.collect()
    raise ValueError("replacement failed")
def main():
    assert re.sub(part(1), part(2), part(3), count()) == "b"
    assert events == [1, 2, 3, 4]
    try:
        re.sub("a" * 256, fail(), "a")
    except ValueError:
        pass
    gc.collect()
    print("SUB_ORDER_OK")
main()
''')
    binary = tmp_path / "regex_sub_order"
    compile_python(str(source), str(binary), backend="self",
                   ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for backend in (0,):
        ran = subprocess.run([str(binary)], env=dict(os.environ, PCC_GC_BACKEND=str(backend)),
                             capture_output=True, text=True, timeout=20)
        assert ran.returncode == 0, f"GC{backend}: {ran.stdout}{ran.stderr}"
        assert ran.stdout.strip() == "SUB_ORDER_OK"
