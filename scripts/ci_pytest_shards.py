"""Divide each complete pytest marker group between parallel CI jobs.

Collecting the whole tests tree takes about 800 MiB in each of the six
workers, and each group needs far more than one job's time limit. Each job
therefore collects and runs its own files. The division depends only on the
checkout, so every job computes the same one, and no file can belong to none.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
from pathlib import Path
import re

# The named oversized integration file is owned by two dedicated jobs.
# Exclude it before balancing the 16 regular file owners so its historical
# weight does not reserve capacity in a numbered job that will not execute it.
SHARD_COUNTS = {"not integration": 24, "integration": 16}
TORTURE_FILE = "tests/c/test_gcc_torture_self.py"
TORTURE_SHARDS = ("gcc-torture-1/2", "gcc-torture-2/2")
# pyproject.toml starts six workers. Each holds about 300 MiB after collection,
# so on a hosted macOS runner, which has three cores and leaves the tests less
# than 3 GiB, six of them leave no room for the programs they start.
WORKERS = {"macos-arm64": 3}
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
ORDINARY_WORKERS = {"linux-x86_64": 2}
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


def shard_names(marker):
    count = SHARD_COUNTS[marker]
    names = [f"{index}/{count}" for index in range(1, count + 1)]
    return names + (list(TORTURE_SHARDS) if marker == "integration" else [])


def torture_shard(text, marker):
    return marker == "integration" and text in TORTURE_SHARDS


def parse_shard(text, marker):
    """Numbered file owners and two explicit integration program owners."""
    if torture_shard(text, marker):
        return SHARD_COUNTS[marker] + TORTURE_SHARDS.index(text) + 1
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


def file_plan(files, marker):
    names = shard_names(marker)
    if marker == "integration":
        require(files.count(TORTURE_FILE) == 1, "missing or duplicate torture source file")
        files = [path for path in files if path != TORTURE_FILE]
    owners = dict(zip(names, assign(files, marker)))
    if marker == "integration":
        owners.update({name: [TORTURE_FILE] for name in TORTURE_SHARDS})
    return owners


def files_for_shard(files, shard, marker):
    parse_shard(shard, marker)
    return file_plan(files, marker)[shard]


def shard_files(root, shard, marker):
    return files_for_shard(test_files(root), shard, marker)


def torture_partition_nodes(nodes, shard):
    """Assign complete original xdist program groups, never individual cases.

    Called after the loadgroup hook has added the concrete group suffix to
    the original collected node. Preserve original collection order and fail
    if the named file ceases to declare an unambiguous program group.
    """
    require(shard in TORTURE_SHARDS, "invalid torture shard")
    require(isinstance(nodes, list) and all(isinstance(node, str) for node in nodes),
            "invalid torture node inventory")
    result, canonical = [], set()
    for node in nodes:
        name, separator, group = node.rpartition("@")
        require(separator and name.startswith(TORTURE_FILE + "::")
                and group.startswith("gcc_torture:") and group != "gcc_torture:"
                and "]" not in group, "torture node lacks its exact program group")
        require(name not in canonical, "duplicate canonical torture node")
        canonical.add(name)
        owner = int(hashlib.sha256(group.encode("utf-8")).hexdigest()[:16], 16) % len(TORTURE_SHARDS)
        if shard == TORTURE_SHARDS[owner]:
            result.append(node)
    return result


def torture_partition_inventory(expected, selected, shard):
    owned = torture_partition_nodes(expected, shard)
    ran = torture_partition_nodes(selected, shard)
    require(set(selected) <= set(expected), "unexpected selected torture node")
    require(owned and ran, "empty torture program owner")
    return owned, ran


def validate_torture_inventory(inventory, shard):
    require(inventory.get("marker") == "integration" and inventory.get("partition") == "remainder"
            and inventory.get("shard") == shard and inventory.get("files") == [TORTURE_FILE]
            and inventory.get("transferred") == [] and inventory.get("unexpected") == [],
            "invalid torture owner inventory")
    expected, selected = torture_partition_inventory(inventory.get("original_expected"),
                                                     inventory.get("torture_full_selected"), shard)
    require(inventory.get("expected") == expected and inventory.get("selected") == selected
            and inventory.get("gated_out") == sorted(set(expected) - set(selected)),
            "torture program partition changed")
    return expected, selected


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
