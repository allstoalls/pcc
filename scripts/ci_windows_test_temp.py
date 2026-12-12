"""Windows CI fixture temp ownership with an actual atomic-reader capability witness.

No runtime replacement fallback. The existing controller still owns its guard,
watchdog budget, inventory and workspace reports. Only pytest's fixture tree
moves to a fresh process-system temp directory selected before the guard.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
TEMP_ENV = "PCC_CI_WINDOWS_TEST_TEMP_ROOT"
SCOPES = {"prior": ("single",), "marker": ("single",),
          "remainder": ("pressure", "ordinary")}
MARKER_REPORTS = {"receipt.json", "command.json", "result.json", "samples.tsv",
                  "target.stdout", "target.stderr", "live.jsonl", "pcc1-routing.jsonl",
                  "junit.xml", "configuration.json"}
PRIOR_EXTENSIONS = {".json", ".jsonl", ".log", ".stdout", ".stderr", ".tsv", ".xml"}


def _plain(path, *, directory):
    info = path.lstat()
    if (stat.S_ISLNK(info.st_mode) or
            getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
            or not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode))):
        raise ValueError("unexpected reparse or nonregular fixture entry: " + str(path))


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        json.dump(value, stream, sort_keys=True, indent=2)
        stream.write("\n")


def _fixture_path(owner, scope):
    if scope not in ("single", "pressure", "ordinary"):
        raise ValueError("unknown Windows fixture scope")
    return owner / scope / "tmp"


def _probe(directory):
    # These are the production CPython reader and same-directory publisher,
    # not os.replace or a filesystem-name assumption. Keep the old reader
    # live across publication, then verify both old and newly opened streams.
    from pcc.frontends.python.worker_resource_host_windows import (
        open_worker_resource, replace_worker_resource,
    )
    _plain(directory, directory=True)
    old = directory / "positive-held-reader.json"
    new = directory / "positive-held-reader.json.tmp"
    primary = None
    try:
        old.write_text("old snapshot\n", encoding="utf-8")
        new.write_text("new snapshot\n", encoding="utf-8")
        with open_worker_resource(str(old)) as held:
            replace_worker_resource(str(new), str(old))
            if held.read() != "old snapshot\n":
                raise ValueError("Windows held reader did not retain old snapshot")
            with open_worker_resource(str(old)) as fresh:
                if fresh.read() != "new snapshot\n":
                    raise ValueError("Windows fresh reader did not see new snapshot")
        if new.exists():
            raise ValueError("Windows atomic publication retained temporary snapshot")
    except BaseException as error:
        primary = error
        raise
    finally:
        cleanup_error = None
        for path in (old, new):
            try:
                if path.exists():
                    path.unlink()
            except BaseException as error:
                if primary is not None:
                    primary.add_note("Windows capability probe cleanup failed: " + str(error))
                elif cleanup_error is None:
                    cleanup_error = error
                else:
                    cleanup_error.add_note("Additional capability probe cleanup failed: " + str(error))
        if cleanup_error is not None:
            raise cleanup_error


def _replace_basetemp(command, path):
    if command.count("--basetemp") != 1:
        raise ValueError("Windows fixture owner requires exact pytest basetemp")
    command = list(command)
    index = command.index("--basetemp") + 1
    if index >= len(command) or not path.is_absolute():
        raise ValueError("invalid Windows fixture basetemp")
    command[index] = str(path)
    return command


def phase_command(command, phase):
    """Only a guarded remainder owner may supply a phase fixture root."""
    if TEMP_ENV not in os.environ:
        return command
    if sys.platform != "win32" or phase not in ("pressure", "ordinary"):
        raise ValueError("unexpected Windows fixture owner environment")
    owner = Path(os.environ[TEMP_ENV])
    if not owner.is_absolute():
        raise ValueError("Windows fixture owner must be absolute")
    _plain(owner, directory=True)
    _plain(owner / phase, directory=True)
    return _replace_basetemp(command, _fixture_path(owner, phase))


def _retained(relative, policy):
    if policy == "prior":
        return relative.suffix in PRIOR_EXTENSIONS
    name = relative.name
    return (name in MARKER_REPORTS or name.endswith((".resources.jsonl", ".windows-job.json"))
            or (name.startswith("inventory-") and name.endswith(".json"))
            or "weakset-owners" in relative.parts[:-1])


def _copy_receipts(source, target, policy):
    # Revalidate the actual private owner and scope after the Job returns.
    # A fixture cannot turn an ancestor into a reparse point and cause us to
    # traverse foreign paths even when the final tmp leaf itself is plain.
    _plain(source.parent.parent, directory=True)
    try:
        _plain(source.parent, directory=True)
        _plain(source, directory=True)
    except FileNotFoundError:
        return {}
    _plain(target.parent, directory=True)
    if target.exists() or target.is_symlink():
        raise ValueError("stale Windows fixture receipt destination")
    files = {}
    # Explicit descent, never follow a reparse point (including a junction).
    def visit(directory):
        _plain(directory, directory=True)
        for item in sorted(directory.iterdir()):
            info = item.lstat()
            relative = item.relative_to(source)
            reparse = (stat.S_ISLNK(info.st_mode) or
                       getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
            if reparse:
                # Some original fixture tests deliberately create links. Never
                # traverse them; reject any link whose bytes are a declared receipt.
                if _retained(relative, policy) or "weakset-owners" in relative.parts:
                    raise ValueError("declared Windows fixture receipt is a reparse point")
                continue
            if stat.S_ISDIR(info.st_mode):
                visit(item)
            else:
                _plain(item, directory=False)
                if not _retained(relative, policy):
                    continue
                dest = target / relative
                dest.parent.mkdir(parents=True, exist_ok=True)
                # The target tree is fresh and only created by this controller.
                source_hash = _digest(item)
                shutil.copyfile(item, dest)
                if _digest(dest) != source_hash or _digest(item) != source_hash:
                    raise ValueError("Windows fixture receipt bytes changed")
                files[relative.as_posix()] = source_hash
    visit(source)
    return files


@contextmanager
def owner(directory, policy, command):
    """Keep temp alive until the existing Job guard has returned/cleaned up."""
    if policy not in SCOPES:
        raise ValueError("unknown Windows fixture owner policy")
    directory = directory.resolve()
    evidence = directory / "windows-test-temp"
    # No guessed drive, no reuse: standard process temp selection only.
    temporary = tempfile.TemporaryDirectory(prefix="pcc-ci-fixtures-")
    first_error = None
    try:
        root = Path(temporary.name).resolve(strict=True)
        _plain(root, directory=True)
        actual = (_replace_basetemp(command, _fixture_path(root, "single"))
                  if policy != "remainder" else list(command))
        wrapped = [sys.executable, str(ROOT / "scripts/ci_windows_test_temp.py"),
                   policy, str(root), str(evidence / "receipt.json"), "--", *actual]
        primary = None
        try:
            yield wrapped
        except BaseException as error:
            primary = error
            raise
        finally:
            # Only after the guard returns/cleans its entire Job. Never rely on
            # finally in a killed child to retain diagnostic reports.
            try:
                retained = {}
                for scope in SCOPES[policy]:
                    target = (directory / "tests" if policy == "prior" else
                              directory / "tmp" if policy == "marker" else directory / scope / "tmp")
                    retained[scope] = _copy_receipts(_fixture_path(root, scope), target, policy)
                _json(evidence / "result.json", {"policy": policy, "original_command": command,
                      "guarded_command": wrapped, "retained_sha256": retained})
                if primary is None:
                    proof = json.loads((evidence / "receipt.json").read_text(encoding="utf-8"))
                    if proof != {"status": "PASS", "policy": policy,
                                 "scopes": list(SCOPES[policy])}:
                        raise ValueError("Windows fixture capability proof missing or changed")
            except BaseException as retention_error:
                if primary is None:
                    raise
                primary.add_note("Windows fixture receipt retention failed: " + str(retention_error))
    except BaseException as error:
        first_error = error
        raise
    finally:
        try:
            temporary.cleanup()
        except BaseException as cleanup_error:
            if first_error is None:
                raise
            first_error.add_note("Windows fixture temp cleanup failed: " + str(cleanup_error))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if (sys.platform != "win32" or len(argv) < 6 or argv[0] not in SCOPES or argv[3] != "--"
            or TEMP_ENV in os.environ or argv[4] != sys.executable):
        raise ValueError("invalid Windows fixture guard wrapper invocation")
    policy, root, receipt = argv[0], Path(argv[1]), Path(argv[2])
    if not root.is_absolute() or not receipt.is_absolute():
        raise ValueError("Windows fixture guard requires absolute paths")
    _plain(root, directory=True)
    if list(root.iterdir()):
        raise ValueError("Windows fixture guard requires fresh owner")
    try:
        for scope in SCOPES[policy]:
            directory = root / scope
            directory.mkdir()
            _probe(directory)
        _json(receipt, {"status": "PASS", "policy": policy, "scopes": list(SCOPES[policy])})
    except BaseException as error:
        try:
            _json(receipt, {"status": "FAIL", "policy": policy,
                            "error": type(error).__name__ + ": " + str(error),
                            "notes": getattr(error, "__notes__", [])})
        except BaseException as receipt_error:
            error.add_note("Windows capability failure receipt write failed: " + str(receipt_error))
        raise
    env = dict(os.environ)
    if policy == "remainder":
        env[TEMP_ENV] = str(root)
    else:
        command = argv[4:]
        if command != _replace_basetemp(command, _fixture_path(root, "single")):
            raise ValueError("guarded pytest fixture path differs from proven owner")
    return subprocess.run(argv[4:], cwd=Path.cwd(), env=env, check=False).returncode


if __name__ == "__main__":
    # Direct script execution must import the checkout's production reader.
    sys.path.insert(0, str(ROOT))
    raise SystemExit(main())
