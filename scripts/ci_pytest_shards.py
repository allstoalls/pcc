"""Divide the complete ordinary pytest selection between parallel CI jobs.

Collecting the whole tests tree takes about 800 MiB in each of the six
workers, and the tests need far more than one job's time limit. Each job
therefore collects and runs its own files. The division depends only on the
checkout, so every job computes the same one, and no file can belong to none.
"""
from __future__ import annotations

import fnmatch
import os
from pathlib import Path
import re

SHARD_COUNT = 6
FILE_PATTERNS = ("test_*.py", "*_test.py")  # pytest's python_files default
DEFAULT_SECONDS = 3

# Seconds of setup, call and teardown per file, from validation run 50995554003.
# They only balance the jobs. A missing or stale number cannot drop a test.
MEASURED_SECONDS = {
    "tests/c/test_errno_link_ownership.py": 147,
    "tests/c/test_self_backend.py": 1726,
    "tests/c/test_zlib.py": 2244,
    "tests/integration/test_postgres.py": 159,
    "tests/integration/test_readline.py": 611,
    "tests/python/gc_production_contract/test_vthread_io_waitset_runtime.py": 1773,
    "tests/python/test_boc_benchmarks.py": 120,
    "tests/python/test_bound_find_protocol.py": 158,
    "tests/python/test_dict_method_result_ownership.py": 93,
    "tests/python/test_exact_int_container_bitsets.py": 103,
    "tests/python/test_fallback_baseline.py": 2177,
    "tests/python/test_find_runtime_slot_adapters.py": 83,
    "tests/python/test_native_ordering_semantics.py": 78,
    "tests/python/test_owned_windows_exit.py": 127,
    "tests/python/test_runtime_abi_chunking.py": 65,
    "tests/python/test_runtime_oracle_diff.py": 467,
    "tests/python/test_self_host_oracle_diff.py": 1503,
    "tests/python/test_slot_call_exception_cleanup.py": 248,
    "tests/python/test_windows_direct_scalar_call_args.py": 90,
    "tests/python/test_windows_tar_attributes.py": 372,
    "tests/python/test_worker_size_prior_processes.py": 490,
    "tests/test_ci_worker_size_prior_gate.py": 101,
    "tests/test_xdist_cpu_budget.py": 100,
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse_shard(text):
    """``2/6`` is the second of six jobs."""
    match = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)", text or "")
    require(match is not None, "invalid pytest shard")
    index, count = int(match[1]), int(match[2])
    require(index <= count, "invalid pytest shard")
    return index, count


def is_test_file(name):
    return any(fnmatch.fnmatchcase(name, pattern) for pattern in FILE_PATTERNS)


def test_files(root):
    """Every file under tests that pytest could collect."""
    root = Path(root)
    rows = []
    for directory, _, names in os.walk(root / "tests"):
        for name in names:
            if is_test_file(name):
                rows.append((Path(directory) / name).relative_to(root).as_posix())
    return sorted(rows)


def assign(files, count):
    """Give the longest remaining file to the least loaded job."""
    require(count > 0 and len(set(files)) == len(files), "invalid pytest shard input")
    loads = [0] * count
    shards = [[] for _ in range(count)]
    for path in sorted(files, key=lambda path: (-MEASURED_SECONDS.get(path, DEFAULT_SECONDS), path)):
        target = min(range(count), key=lambda index: (loads[index], index))
        loads[target] += MEASURED_SECONDS.get(path, DEFAULT_SECONDS)
        shards[target].append(path)
    return [sorted(paths) for paths in shards]


def shard_files(root, shard):
    index, count = parse_shard(shard)
    return assign(test_files(root), count)[index - 1]


class ShardCollection:
    """Skip the files of other jobs before pytest imports them."""

    def __init__(self, root, shard):
        self.root = Path(root).resolve()
        self.shard = shard
        self.known = set(test_files(self.root))
        self.owned = set(shard_files(self.root, shard))

    def pytest_ignore_collect(self, collection_path):
        path = Path(collection_path)
        if not is_test_file(path.name) or path.is_dir():
            return None
        name = path.resolve().relative_to(self.root).as_posix()
        # A file that no job would own must stop collection, not disappear.
        require(name in self.known, "test file is outside the pytest shard inventory: " + name)
        return None if name in self.owned else True
