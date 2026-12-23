"""Divide each complete pytest marker group between parallel CI jobs.

Collecting the whole tests tree takes about 800 MiB in each of the six
workers, and each group needs far more than one job's time limit. Each job
therefore collects and runs its own files. The division depends only on the
checkout, so every job computes the same one, and no file can belong to none.
"""
from __future__ import annotations

import fnmatch
import os
from pathlib import Path
import re

SHARD_COUNTS = {"not integration": 6, "integration": 8}
FILE_PATTERNS = ("test_*.py", "*_test.py")  # pytest's python_files default

# Seconds of setup, call and teardown per file. They only balance the jobs. A
# missing or stale number cannot drop a test.
ORDINARY_SECONDS = {  # validation run 50995554003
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
    "tests/python/test_closure_contextual_codegen.py": 1200,  # estimate
    "tests/python/test_closure_standalone_codegen.py": 1175,
    "tests/python/test_fallback_baseline.py": 600,
    "tests/python/test_find_runtime_slot_adapters.py": 83,
    "tests/python/test_native_ordering_semantics.py": 78,
    "tests/python/test_owned_windows_exit.py": 127,
    "tests/python/test_runtime_abi_chunking.py": 65,
    "tests/python/test_runtime_oracle_diff.py": 467,
    "tests/python/test_self_host_oracle_diff.py": 300,  # estimate without its Stage2 build
    "tests/python/test_slot_call_exception_cleanup.py": 248,
    "tests/python/test_windows_direct_scalar_call_args.py": 90,
    "tests/python/test_windows_tar_attributes.py": 372,
    "tests/python/test_worker_size_prior_processes.py": 490,
    "tests/test_ci_worker_size_prior_gate.py": 101,
    "tests/test_xdist_cpu_budget.py": 100,
}
INTEGRATION_SECONDS = {  # validation run 51160011679; the two torture files are estimates
    "tests/c/test_gcc_torture_execute.py": 1500,
    "tests/c/test_gcc_torture_self.py": 1500,
    "tests/integration/test_nginx.py": 68,
    "tests/integration/test_sqlite.py": 98,
    "tests/python/test_bound_find_protocol.py": 79,
    "tests/python/test_boxed_int_return_owners.py": 2045,
    "tests/python/test_ci_weakset_owners.py": 100,
    "tests/python/test_dict_method_result_ownership.py": 79,
    "tests/python/test_direct_boxed_int_accessor_owner_audit.py": 1009,
    "tests/python/test_exact_int_container_bitsets.py": 74,
    "tests/python/test_linux_aarch64_worker_transport.py": 79,
    "tests/python/test_native_object_fastpath.py": 283,
    "tests/python/test_runtime_abi_chunking.py": 52,
    "tests/python/test_slot_call_exception_cleanup.py": 422,
    "tests/python/test_threading_mixed_waiters.py": 1802,
    "tests/python/test_worker_size_prior_processes.py": 448,
}
MEASURED = {"not integration": (ORDINARY_SECONDS, 3), "integration": (INTEGRATION_SECONDS, 15)}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse_shard(text, marker):
    """``2/6`` is the second of six jobs."""
    match = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)", text or "")
    require(match is not None and int(match[2]) == SHARD_COUNTS[marker]
            and int(match[1]) <= SHARD_COUNTS[marker], "invalid pytest shard")
    return int(match[1])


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


def assign(files, marker):
    """Give the longest remaining file to the least loaded job."""
    require(len(set(files)) == len(files), "invalid pytest shard input")
    measured, default = MEASURED[marker]
    loads = [0] * SHARD_COUNTS[marker]
    shards = [[] for _ in loads]
    for path in sorted(files, key=lambda path: (-measured.get(path, default), path)):
        target = min(range(len(loads)), key=lambda index: (loads[index], index))
        loads[target] += measured.get(path, default)
        shards[target].append(path)
    return [sorted(paths) for paths in shards]


def shard_files(root, shard, marker):
    return assign(test_files(root), marker)[parse_shard(shard, marker) - 1]


class ShardCollection:
    """Skip the files of other jobs before pytest imports them."""

    def __init__(self, root, shard, marker):
        self.root = Path(root).resolve()
        self.known = set(test_files(self.root))
        self.owned = set(shard_files(self.root, shard, marker))

    def pytest_ignore_collect(self, collection_path):
        path = Path(collection_path)
        if not is_test_file(path.name) or path.is_dir():
            return None
        name = path.resolve().relative_to(self.root).as_posix()
        # A file that no job would own must stop collection, not disappear.
        require(name in self.known, "test file is outside the pytest shard inventory: " + name)
        return None if name in self.owned else True
