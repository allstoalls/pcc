#!/usr/bin/env python3
"""Compare every translation in pcc/proof with the source that it was made from.

A theorem of pcc/proof speaks of a translation (`*_source.py`) that an
`extract_*.py` reads out of the compiler or the runtime. When that source
changes and the translation does not, the theorem speaks of code that is gone,
and the checker still accepts it. This runs every translator and names those
that refuse the source or give another text than the one checked in.

    python scripts/check_proof_sources.py              # this working tree
    python scripts/check_proof_sources.py --install    # before every push

The hook compares the commit that is pushed and not the working tree, and runs
the translators that the pushed commits reach. It stops a push that makes a
translation stale. What was stale on the remote before is named and does not
stop it. Translators whose inputs are as they were at the last comparison do
not run again.

The digests in the translators are of Python's own syntax trees, so this needs
the exact version in `.python-version`.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import inspect
import json
import multiprocessing
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

PROOF = "pcc/proof"
# What the translators read: a commit is laid out with these alone.
PARTS = ("pcc", "tests/go/upstream/go1.27.3")
# A translator that only other translators call, and a `*_source.py` written by hand.
HELPERS = {"extract_allocator_layout"}
BY_HAND = {"func_capture_reached_source.py"}
MARK = "# Installed by scripts/check_proof_sources.py --install"
NONE = "0" * 40

_seen = None


def _watch(event: str, arguments: tuple) -> None:
    """Note each file that is opened and each folder that is listed, but not the import system's own."""
    if _seen is None or event not in ("open", "os.listdir", "os.scandir"):
        return
    path = arguments[0]
    if isinstance(path, (str, os.PathLike)) and not sys._getframe(1).f_code.co_filename.startswith("<frozen importlib"):
        _seen.add((event == "open", os.path.abspath(path)))


def _entries(module) -> list:
    """The functions that compare: those that translate, or those that only validate."""
    if hasattr(module, "TRANSLATIONS"):
        return list(module.TRANSLATIONS.items())
    for starts in (("translate",), ("validate", "verify")):
        found = [
            (name, function) for name, function in vars(module).items()
            if name.startswith(starts) and inspect.isfunction(function) and function.__module__ == module.__name__
            and all(one.default is not one.empty for one in inspect.signature(function).parameters.values())
        ]
        if found:
            return found
    return []


def _digest(text: bytes) -> str:
    return hashlib.sha256(text).hexdigest()


def _content(root: Path, path: str, is_file: bool) -> str:
    place = root / path
    if is_file:
        return _digest(place.read_bytes()) if place.is_file() else ""
    return _digest("\n".join(sorted(set(os.listdir(place)) - {"__pycache__"})).encode()) if place.is_dir() else ""


def _run(task: tuple) -> tuple:
    """Run one translator in a process of its own, so that the modules it needs are those it has loaded."""
    global _seen
    root, name = task
    sys.path.insert(0, root)
    sys.addaudithook(_watch)
    _seen = set()
    gives, errors = {}, {}
    try:
        entries = _entries(importlib.import_module("pcc.proof." + name))
        if not entries and name not in HELPERS:
            errors[""] = "has no translate() or validate() to call"
    except Exception as error:
        entries = []
        errors[""] = type(error).__name__ + ": " + str(error)
    for entry, function in entries:
        try:
            made = function()
            gives[entry] = _digest(made.strip().encode()) if isinstance(made, str) else ""
        except Exception as error:
            errors[entry] = type(error).__name__ + ": " + str(error)
    seen, _seen = _seen, None
    seen |= {(True, module.__file__) for module in list(sys.modules.values()) if getattr(module, "__file__", None)}
    inputs = {}
    for is_file, path in seen:
        if path.startswith(root + os.sep) and "__pycache__" not in path:
            inputs[os.path.relpath(path, root) + ("" if is_file else "/")] = ""
    for path in inputs:
        inputs[path] = _content(Path(root), path, not path.endswith("/"))
    return name, {"inputs": inputs, "gives": gives, "errors": errors}


def _moved(root: Path, record: dict, known: dict) -> set:
    """The inputs that are not as they were when the translator ran."""
    for path in record["inputs"]:
        if path not in known:
            known[path] = _content(root, path, not path.endswith("/"))
    return {path for path, digest in record["inputs"].items() if known[path] != digest}


def compare(root: Path, jobs: int, records: dict, touched=None) -> tuple:
    """Each stale translation with its reason, and a record of each translator for the next time.

    With `touched`, the files and folders that a push changes, a translator that
    it does not reach is left out. Which files a translator reads is known from
    its last run, and holds as long as the code that it runs is the same.
    """
    root = root.resolve()
    proof = root / PROOF
    known: dict = {}
    names = sorted(path.stem for path in proof.glob("extract*.py"))
    kept, others = {}, {}
    for name in names:
        if name in records:
            moved = _moved(root, records[name], known)
            if not moved:
                kept[name] = records[name]
            elif touched is not None and not any(path.startswith(PROOF) for path in moved) and touched.isdisjoint(
                    [*records[name]["inputs"], *records[name]["files"]]):
                others[name] = records[name]
    tasks = [(str(root), name) for name in names if name not in kept and name not in others]
    if tasks:
        print("Comparing " + str(len(tasks)) + " translators with their sources", flush=True)
        with multiprocessing.get_context("fork").Pool(jobs, maxtasksperchild=1) as pool:
            kept.update(pool.imap_unordered(_run, tasks))
    checked_in = {_digest(path.read_text(encoding="utf-8").strip().encode()): path.name for path in proof.glob("*.py")}
    stale, written = {}, set()
    for name in sorted(kept):
        for entry, error in kept[name]["errors"].items():
            stale[name + ("." + entry if entry else "")] = error
        for entry, digest in kept[name]["gives"].items():
            if digest in checked_in:
                written.add(checked_in[digest])
            elif digest:
                stale[name + "." + entry] = "gives a text that no file in " + PROOF + " has"
        kept[name]["files"] = [PROOF + "/" + checked_in[one] for one in kept[name]["gives"].values() if one in checked_in]
    for path in sorted(proof.glob("*_source.py")):
        if path.name not in written and path.name not in BY_HAND and (
                touched is None or PROOF + "/" + path.name in touched):
            stale[path.name] = "no translator gives this text"
    return stale, {name: record for name, record in {**kept, **others}.items() if not record["errors"]}


def _touched(old: str, commit: str) -> set:
    """The files that differ between two commits, and the folders with a file more or less."""
    touched = set()
    for row in _git("diff", "--name-status", "--no-renames", old, commit).splitlines():
        status, path = row.split("\t")
        touched.add(path)
        while status != "M" and "/" in path:
            path = path.rpartition("/")[0]
            touched.add(path + "/")
    return touched


def _git(*arguments: str) -> str:
    return subprocess.run(["git", *arguments], check=True, capture_output=True, text=True).stdout.strip()


def _has(commit: str, path: str) -> bool:
    return subprocess.run(["git", "cat-file", "-e", commit + ":" + path], capture_output=True).returncode == 0


@contextlib.contextmanager
def _laid_out(commit: str):
    """The parts of a commit that the translators read, in a folder that goes away again."""
    with tempfile.TemporaryDirectory(prefix="pcc-proof-sources-") as folder:
        parts = [part for part in PARTS if _has(commit, part)]
        with subprocess.Popen(["git", "archive", commit, "--", *parts], stdout=subprocess.PIPE) as archive:
            subprocess.run(["tar", "-x", "-C", folder], stdin=archive.stdout, check=True)
        if archive.returncode:
            raise SystemExit("git archive failed for " + commit)
        yield Path(folder)


def _records_file() -> Path:
    return Path(_git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "pcc-proof-sources.json"


def _tool() -> str:
    return sys.version + _digest(Path(__file__).read_bytes())


def _read_records() -> dict:
    try:
        saved = json.loads(_records_file().read_text(encoding="utf-8"))
        return saved["records"] if saved["tool"] == _tool() else {}
    except (OSError, ValueError, KeyError):
        return {}


def _save_records(records: dict) -> None:
    """In one step, since several worktrees share the file."""
    place = _records_file()
    handle, name = tempfile.mkstemp(dir=place.parent, prefix=place.name)
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump({"tool": _tool(), "records": records}, out)
    os.replace(name, place)


def _show(stale: dict) -> None:
    for name, reason in sorted(stale.items()):
        print("  " + name + ": " + reason)


def before_push(lines: list, jobs: int) -> int:
    """The pre-push hook: git gives `local-ref commit remote-ref remote-commit` for each ref."""
    records = _read_records()
    stopped = told = False
    for line in lines:
        _local, commit, _remote, old = line.split()
        if commit == NONE or not _has(commit, PROOF):
            continue
        if old != NONE and not _has(old, ""):
            print("The remote has commits that this clone does not know. Fetch and integrate them first.")
            stopped = True
            continue
        touched = None if old == NONE else _touched(old, commit)
        with _laid_out(commit) as root:
            stale, records = compare(root, jobs, records, touched)
        _save_records(records)
        if not stale:
            continue
        before = {}
        if old != NONE and _has(old, PROOF):
            with _laid_out(old) as root:
                before, _ = compare(root, jobs, records, touched)
        new = {name: reason for name, reason in stale.items() if name not in before}
        if before:
            print("These proofs were stale on the remote before this push:")
            _show({name: reason for name, reason in stale.items() if name in before})
        if new:
            stopped = told = True
            print("This push leaves proofs about code that is gone:")
            _show(new)
    if told:
        print(
            "Read what changed in the source and whether the theorem still holds for it. Then correct the\n"
            "source, or renew the translation and check its proof: python -m pcc.proof check FILE"
        )
    return 1 if stopped else 0


def install() -> None:
    if subprocess.run(["git", "config", "--get", "core.hooksPath"], capture_output=True).returncode == 0:
        raise SystemExit("core.hooksPath is set here. Call scripts/check_proof_sources.py --push from its pre-push.")
    hook = Path(_git("rev-parse", "--path-format=absolute", "--git-common-dir")) / "hooks" / "pre-push"
    if hook.exists() and MARK not in hook.read_text(encoding="utf-8"):
        raise SystemExit(str(hook) + " is there already. Call scripts/check_proof_sources.py --push from it.")
    # The interpreter itself and not that of a virtual environment, which goes away with its worktree.
    python = os.path.realpath(getattr(sys, "_base_executable", None) or sys.executable)
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(
        "#!/bin/sh\n" + MARK + "\n"
        "script=$(git rev-parse --show-toplevel)/scripts/check_proof_sources.py\n"
        "[ -f \"$script\" ] || exit 0\n"
        "exec " + shlex.quote(python) + " \"$script\" --push\n", encoding="utf-8",
    )
    hook.chmod(0o755)
    print("Installed " + str(hook))


def main(argv=None) -> int:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    does = parser.add_mutually_exclusive_group()
    does.add_argument("--install", action="store_true", help="compare before every push from this clone")
    does.add_argument("--push", action="store_true", help="what the hook calls: read the pushed refs from stdin")
    args = parser.parse_args(argv)
    wanted = (root / ".python-version").read_text(encoding="utf-8").strip()
    if sys.version.split()[0] != wanted:
        raise SystemExit("This needs Python " + wanted + " and runs on " + sys.version.split()[0] + ".")
    if args.install:
        install()
        return 0
    if args.push:
        return before_push(sys.stdin.read().splitlines(), args.jobs)
    stale, records = compare(root, args.jobs, _read_records())
    _save_records(records)
    _show(stale)
    print(str(len(list((root / PROOF).glob("extract*.py")))) + " translators compared, " + str(len(stale)) + " stale")
    return 1 if stale else 0


if __name__ == "__main__":
    raise SystemExit(main())
