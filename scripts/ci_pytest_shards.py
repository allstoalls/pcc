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

SHARD_COUNTS = {"not integration": 24, "integration": 16}
# GitHub starts only a few macOS jobs at a time and cancels one that waits six
# hours. Of 43 pytest jobs in run 52462164398, 25 never started, while the
# others ran for 24 minutes on average.
PLATFORM_SHARD_COUNTS = {"macos-arm64": {"not integration": 12, "integration": 10}}
# pyproject.toml starts six workers. A hosted macOS runner has three cores and
# leaves the tests less than 3 GiB, so six workers leave no room for the
# programs they start. Linux runners have four cores: in run 52614910612 six
# workers with a compiler each ran 43 native compiles into their deadlines.
WORKERS = {"macos-arm64": 3, "linux-x86_64": 3, "linux-aarch64": 3}
# #61 linux-x86_64 ordinary shard 1 ran six simultaneous pcc1 compiles
# into their 900 s deadline. The exact old compiler and asyncio source
# passed alone in 97.97 s with automatic inner width, but 570.77 s with
# PCC_OUTER_PARALLELISM=6, even with no other pytest compiler running.
# Two original failed cases run concurrently with actual xdist -n2 passed
# in 179.63 s on the same nine-core Linux host under an 8 GiB tree guard.
# This is a scheduling control, not a hosted runner performance result.
# Leave inner width to the existing per-worker CPU budget; fewer outer
# workers reduce the latency of native compiles without changing test
# selection, compiler options, runtime, memory or time acceptance limits.
# On macOS three workers with a compiler each held up to 2.5 GiB of the 3 GiB in
# run 52462164398, and 48 compiles of this group found no room to finish.
# In run 52614910612 the asyncio compiles passed with two workers on x86-64 and
# met their deadline 13 times with six on arm64, and six proofs did on Windows.
ORDINARY_WORKERS = {"linux-x86_64": 2, "linux-aarch64": 2, "macos-arm64": 2, "windows-x86_64": 3}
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


def shard_count(marker, platform):
    return PLATFORM_SHARD_COUNTS.get(platform, SHARD_COUNTS)[marker]


def shard_names(marker, platform):
    count = shard_count(marker, platform)
    return [f"{index}/{count}" for index in range(1, count + 1)]


def parse_shard(text, marker, platform=None):
    """The number of jobs that share the group. Without a platform any platform's number will do."""
    match = re.fullmatch(r"([1-9][0-9]*)/([1-9][0-9]*)", text or "")
    platforms = [platform] if platform else [None, *PLATFORM_SHARD_COUNTS]
    require(match is not None and int(match[2]) in {shard_count(marker, name) for name in platforms}
            and int(match[1]) <= int(match[2]), "invalid pytest shard")
    return int(match[2])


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


def assign(files, marker, count):
    """Give the longest remaining file to the least loaded job."""
    require(len(set(files)) == len(files), "invalid pytest shard input")
    measured, default = MEASURED[marker]
    loads = [0] * count
    shards = [[] for _ in loads]
    for path in sorted(files, key=lambda path: (-measured.get(path, default), path)):
        target = min(range(len(loads)), key=lambda index: (loads[index], index))
        loads[target] += measured.get(path, default)
        shards[target].append(path)
    return [sorted(paths) for paths in shards]


def file_plan(files, marker, platform):
    return dict(zip(shard_names(marker, platform), assign(files, marker, shard_count(marker, platform))))


def files_for_shard(files, shard, marker):
    count = parse_shard(shard, marker)
    return assign(files, marker, count)[int(shard.split("/")[0]) - 1]


def shard_files(root, shard, marker):
    return files_for_shard(test_files(root), shard, marker)


class ShardCollection:
    """Skip the files of other jobs before pytest imports them."""

    def __init__(self, root, shard, marker):
        self.root = Path(root).resolve()
        # Each pytest process takes its own single checkout snapshot. Keep
        # the unknown-file guard and the recorded ordered ownership list on
        # that same snapshot rather than recomputing against another walk.
        files = test_files(self.root)
        self.known = set(files)
        self.files = files_for_shard(files, shard, marker)
        self.owned = set(self.files)

    def pytest_ignore_collect(self, collection_path):
        path = Path(collection_path)
        if not is_test_file(path.name) or path.is_dir():
            return None
        name = path.resolve().relative_to(self.root).as_posix()
        # A file that no job would own must stop collection, not disappear.
        require(name in self.known, "test file is outside the pytest shard inventory: " + name)
        return None if name in self.owned else True
