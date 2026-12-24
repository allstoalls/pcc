"""Divide each complete pytest marker group between parallel CI jobs.

Collecting the whole tests tree takes about 800 MiB in each of the six
workers, and each group needs far more than one job's time limit. Each job
therefore collects and runs its own files. The division depends only on the
checkout, so every job computes the same one, and no file can belong to none.
"""
from __future__ import annotations

import fnmatch
import json
import os
from pathlib import Path
import re

SHARD_COUNTS = {"not integration": 20, "integration": 16}
# pyproject.toml starts six workers. Each holds about 300 MiB after collection,
# so on a hosted macOS runner, which has three cores and leaves the tests less
# than 3 GiB, six of them leave no room for the programs they start.
WORKERS = {"macos-arm64": 3}
DEFAULT_WORKERS = 6
FILE_PATTERNS = ("test_*.py", "*_test.py")  # pytest's python_files default

# Worker seconds of setup, call and teardown per file, averaged over the
# platforms of validation run 51515681022, and the average of all shorter
# files. They only balance the jobs. A missing or stale number cannot drop a
# test. No file counts for more than one job's share.
SECONDS = Path(__file__).resolve().parent / "data/ci_pytest_seconds.json"
MEASURED = {marker: (row["files"], row["default"])
            for marker, row in json.loads(SECONDS.read_text(encoding="utf-8")).items()}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def parse_shard(text, marker):
    """``2/20`` is the second of twenty jobs."""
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
