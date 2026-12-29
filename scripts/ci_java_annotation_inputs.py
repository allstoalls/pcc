"""Bind exact pinned annotation *metadata* inputs, never a JUnit test runner.

The current lock describes the partial official source/license/notice packet, not a full
dependency distribution. No source is fetched, generated or substituted here.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys

ROOT = Path(__file__).resolve().parents[1]
# The validation runner also supports direct script invocation.
if not __package__:
    sys.path.insert(0, str(ROOT))
from scripts.ci_source_frontier_support import input_path, sha256
from scripts.ci_java_primes_project import load_inputs, LOCK_SHA256 as PRIMES_LOCK

LOCK = "tests/java/annotation_metadata_inputs.json"
LOCK_SHA256 = "b40533c70fe047bc7a0b44854a1edbbd301ed371286d9b53c29bd365d0657bcf"
PACKET = "projects/java-annotation-metadata-pinned"
PRIMES = "projects/commons-numbers-1.2"
ANNOTATION_ENV = "PCC_JAVA_ANNOTATION_PACKET"
PRIMES_ENV = "PCC_JAVA_PRIMES_PACKET"
MAX_FILE = 32768
MAX_NOTICE = 196608
TOTAL_BYTES = 275193
ROLES = {"standard": 8, "declaration": 3, "inventory": 1, "license": 4, "notice": 2}
REVISIONS = {
    "jdk8u": ("openjdk/jdk8u", "b661ee6ff840d6922aa7424a4d8f24760b21cf26"),
    "junit": ("junit-team/junit-framework", "659137a9dfeeea7c44abd87039710190abbfd02b"),
    "apiguardian": ("apiguardian-team/apiguardian", "aa952a1b9d5b4e9cc0af853e2c140c2455b397be"),
}
# Preserve the two original notice files as opaque byte-locked inputs. The
# older 16-entry transport packet remains historical evidence, not admission
# for this revised source fixture. Nothing except the 18 payload paths belongs
# inside the fixture directory; provenance documentation lives beside the lock.
NOTICES = {"junit/LICENSE-notice.md", "jdk8u/THIRD_PARTY_README"}


def regular_bytes(path: Path, limit: int) -> bytes:
    """Reject nonregular files before reading; bound the actual read too."""
    status = path.lstat()
    if not stat.S_ISREG(status.st_mode) or status.st_size > limit:
        raise ValueError("not a bounded regular input: " + str(path))
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or opened.st_size > limit:
            raise ValueError("not a bounded regular input: " + str(path))
        value = stream.read(limit + 1)
        after = os.fstat(stream.fileno())
    # Reading may legitimately update atime; identity/size/content-change
    # metadata may not differ. Byte hashes below are the actual acceptance.
    def stable(value):
        return (value.st_dev, value.st_ino, value.st_mode, value.st_size,
                value.st_mtime_ns, value.st_ctime_ns)

    # Windows gives a path and an open handle different device and change times.
    same = (stable(status) == stable(opened) if os.name != "nt" else
            os.path.samestat(status, opened) and status.st_mtime_ns == opened.st_mtime_ns)
    if (len(value) != opened.st_size or len(value) > limit
            or not same or stable(opened) != stable(after)):
        raise ValueError("source input changed during bounded read: " + str(path))
    return value


def _canonical_name(name):
    return (isinstance(name, str) and name and not any(c in name for c in "\\:\0")
            and all(part not in {"", ".", ".."} for part in name.split("/")))


def lock_entries(root=ROOT):
    raw = regular_bytes(input_path(root, LOCK), 8192)
    if sha256(raw) != LOCK_SHA256:
        raise ValueError("annotation lock SHA256 mismatch")
    entries = json.loads(raw)
    if not isinstance(entries, list) or len(entries) != 18:
        raise ValueError("annotation lock inventory count differs")
    names = set()
    roles = Counter()
    notices = set()
    total = 0
    for row in entries:
        if not isinstance(row, dict) or set(row) != {"path", "kind", "repo", "ref", "size", "sha256", "blob"}:
            raise ValueError("annotation lock entry schema differs")
        name, kind = row["path"], row["kind"]
        if (not _canonical_name(name) or name in names or kind not in ROLES or
                REVISIONS.get(name.split("/")[0]) != (row["repo"], row["ref"]) or
                type(row["size"]) is not int or not 0 < row["size"] <= (MAX_NOTICE if kind == "notice" else MAX_FILE) or
                not re.fullmatch("[0-9a-f]{64}", row["sha256"]) or
                not re.fullmatch("[0-9a-f]{40}", row["blob"]) or
                (kind not in {"license", "notice"}) != name.endswith(".java")):
            raise ValueError("annotation lock path/role/revision/digest differs")
        names.add(name)
        roles[kind] += 1
        if kind == "notice":
            notices.add(name)
        total += row["size"]
    if roles != ROLES or notices != NOTICES or total != TOTAL_BYTES:
        raise ValueError("annotation lock roles/byte total differs")
    return entries


def _inventory(directory, names):
    """Visit only finite expected directory prefixes; reject extra entries."""
    expected_dirs = {"/".join(name.split("/")[:i]) for name in names
                     for i in range(1, len(name.split("/")))}
    actual = set()
    if not stat.S_ISDIR(directory.lstat().st_mode):
        raise ValueError("annotation packet must be a real directory")

    def visit(path, prefix):
        with os.scandir(path) as items:
            for item in items:
                name = prefix + item.name
                if item.is_symlink():
                    raise ValueError("annotation packet symlink: " + name)
                if item.is_dir(follow_symlinks=False) and name in expected_dirs:
                    visit(Path(item.path), name + "/")
                elif item.is_file(follow_symlinks=False) and name in names:
                    actual.add(name)
                else:
                    raise ValueError("unpinned annotation packet entry: " + name)

    visit(directory, "")
    return actual


def load_pinned_packet(directory: Path, root=ROOT):
    """Verify all original bytes including licenses/notices; return only source roles."""
    directory = directory.absolute()
    entries = lock_entries(root)
    names = {row["path"] for row in entries}
    if _inventory(directory, names) != names:
        raise ValueError("annotation packet missing exact inputs (including required notices)")
    standard, declarations = {}, {}
    for row in entries:
        name = row["path"]
        data = regular_bytes(input_path(directory, name), row["size"])
        blob = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
        if len(data) != row["size"] or sha256(data) != row["sha256"] or blob != row["blob"]:
            raise ValueError("annotation input checksum/size mismatch: " + name)
        # Only Java source roles are decoded. License/notice bytes are not
        # normalized, translated or required to be source text.
        if row["kind"] == "standard":
            standard[name] = data.decode("utf-8")
        elif row["kind"] == "declaration":
            declarations[name] = data.decode("utf-8")
    receipt = {"directory": str(directory), "status": "AVAILABLE", "lock_sha256": LOCK_SHA256,
               "count": len(entries), "total_bytes": TOTAL_BYTES, "roles": ROLES,
               "inputs": entries,
               "claim": "verified annotation metadata inputs only; no complete JUnit closure"}
    return standard, declarations, receipt


def _select(root, env, key, default):
    if key in env:
        if not env[key]:
            raise ValueError("empty explicit source input: " + key)
        return Path(env[key]).absolute()
    path = root / default
    try:
        path.lstat()
    except FileNotFoundError:
        return None
    return path.absolute()


def _primes_receipt(directory):
    # The existing Commons project loader remains the canonical semantic owner.
    # Preflight regular files before it reads the exact source lock/inputs.
    data = regular_bytes(input_path(directory, "pcc-source-lock.json"), 65536)
    if sha256(data) != PRIMES_LOCK:
        raise ValueError("Commons source lock SHA256 mismatch")
    lock = json.loads(data)
    for row in lock["files"]:
        raw = regular_bytes(input_path(directory, row["path"]), row["size"])
        if len(raw) != row["size"] or sha256(raw) != row["sha256"]:
            raise ValueError("Commons source input checksum/size mismatch: " + row["path"])
    _, files = load_inputs(directory)
    return {"directory": str(directory), "status": "AVAILABLE", "lock_sha256": PRIMES_LOCK,
            "count": len(files), "inputs": {name: sha256(value) for name, value in sorted(files.items())},
            "claim": "original Commons sources only; no complete JUnit closure"}


def bind_java_annotation_inputs(root, env):
    """Run before pytest collection; explicit bad input is not absent/UNRUN."""
    packet = _select(root, env, ANNOTATION_ENV, PACKET)
    primes = _select(root, env, PRIMES_ENV, PRIMES) if packet is not None or PRIMES_ENV in env else None
    annotation = (load_pinned_packet(packet, root)[2] if packet is not None else
                  {"status": "UNAVAILABLE", "reason": "no actual pinned annotation declaration packet"})
    commons = (_primes_receipt(primes) if primes is not None else
               {"status": "UNAVAILABLE", "reason": "no bound original Commons source packet"})
    if packet is not None:
        env[ANNOTATION_ENV] = str(packet)
    if primes is not None:
        env[PRIMES_ENV] = str(primes)
    return {"schema": 1, "annotation": annotation, "commons": commons,
            "claim": "annotation metadata prerequisite inventory only; not original project acceptance"}
