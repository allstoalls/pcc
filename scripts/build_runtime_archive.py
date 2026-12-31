"""Build this checkout's runtime archive once, guarded, under the shared performance lock.

    uv run python scripts/build_runtime_archive.py --out DIR [--target TRIPLE]

Native test and probe runs need an archive that matches the compiler and runtime
sources of their checkout. This does nothing when the archive is current. Otherwise it
checks the host's vnodes, waits for the lock that heavy jobs share, and runs the
ordinary owned build inside the process-tree watchdog. Modules that another checkout
compiled from the same sources with the same compiler are copied from the shared store
(``runtime_step_store``). ``DIR`` receives the logs and the time and memory samples; it
belongs outside the repository.

The last line names the archive. Pass it on as ``PCC_RUNTIME_ARCHIVE``.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pcc.frontends.python.runtime_step_store import DIRECTORY_ENV, default_directory  # noqa: E402
from scripts.file_lock import exclusive_file_lock, performance_lock_path  # noqa: E402

LOGS = ("result.json", "samples.tsv", "stdout.log", "stderr.log", "result.json.worker-rss.tsv")
VNODE_NAMES = ("kern.num_vnodes", "kern.free_vnodes", "kern.maxvnodes")

# The build chooses its own path and checks what it produced. Java, Scala and Go
# programs also link the object of the managed runtime beside the archive.
BUILD = """
import sys
from pcc.driver.cli_program_link import is_program_target
from pcc.frontends.python.owned_runtime_build import ensure_target_runtime
from pcc.frontends.python.pipeline_targets import host_target_triple
from pcc.runtime.shared_managed_build import managed_runtime_inputs
target = sys.argv[2] or host_target_triple()
archive = ensure_target_runtime(sys.argv[1], target)
if is_program_target(target):
    managed_runtime_inputs(sys.argv[1], archive, target)
print(archive)
"""


def build_environment(environ=None, *, allow_build: bool) -> dict[str, str]:
    """The environment of the build, or of a lookup that must not start one."""
    env = dict(os.environ if environ is None else environ)
    for name in ("PCC_RUNTIME_ARCHIVE", "PCC_RUNTIME_DIR", "PCC_TEST_NO_NATIVE_PROVISIONING"):
        env.pop(name, None)
    env["PYTHONPATH"] = str(ROOT)
    if not allow_build:
        env["PCC_TEST_NO_NATIVE_PROVISIONING"] = "1"
    elif default_directory():
        # The watchdog's processes share finished modules only when told where.
        env.setdefault(DIRECTORY_ENV, default_directory())
    return env


def build_command(target: str = "") -> list[str]:
    """Build for ``target``, or for this host when it is empty."""
    return [sys.executable, "-c", BUILD, str(ROOT / "pcc" / "runtime"), target]


def current_archive(target: str = "") -> str:
    """The archive that matches this checkout, or an empty string."""
    found = subprocess.run(build_command(target), cwd=ROOT, env=build_environment(allow_build=False),
                           capture_output=True, text=True, timeout=300)
    return found.stdout.strip() if found.returncode == 0 else ""


def vnode_shortage(output: str) -> str:
    """Say why a heavy job must not start, given the three ``sysctl -n`` values."""
    total, free, limit = (int(value) for value in output.split())
    used = total - free
    if used * 4 < limit * 3:
        return ""
    return (f"{used} of {limit} vnodes are in use, three quarters or more. "
            "Report the largest holder instead of starting a heavy job.")


def host_shortage() -> str:
    if sys.platform != "darwin":
        return ""
    values = subprocess.run(["sysctl", "-n", *VNODE_NAMES], capture_output=True, text=True,
                            timeout=30, check=True)
    return vnode_shortage(values.stdout)


def guarded_command(out: Path, timeout: float, max_rss_gib: float, target: str = "") -> list[str]:
    if sys.platform == "win32":
        # The watchdog tells processes apart by what only Unix systems report.
        return build_command(target)
    return [
        sys.executable, str(ROOT / "scripts" / "run_process_tree_sample.py"),
        "--no-performance-lock", "--cwd", str(ROOT), "--timeout", str(timeout),
        "--max-tree-rss-bytes", str(int(max_rss_gib * 1024**3)),
        "--result", str(out / LOGS[0]), "--samples", str(out / LOGS[1]),
        "--stdout", str(out / LOGS[2]), "--stderr", str(out / LOGS[3]),
        "--", *build_command(target),
    ]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("--out", type=Path, required=True, help="directory for the logs, outside the repository")
    parser.add_argument("--target", default="", help="target triple of the archive; this host's by default")
    parser.add_argument("--timeout", type=float, default=5400.0, help="seconds for the build itself")
    parser.add_argument("--max-rss-gib", type=float, default=12.0, help="memory cap of the build's process tree")
    args = parser.parse_args(argv)
    out = args.out.resolve()
    if out.is_relative_to(ROOT):
        parser.error("--out must be outside the repository")
    archive = current_archive(args.target)
    if archive:
        print(f"already current\n{archive}")
        return 0
    shortage = host_shortage()
    if shortage:
        print(shortage, file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    lock = performance_lock_path(ROOT)
    print(f"waiting for {lock}", flush=True)
    asked = time.monotonic()
    with exclusive_file_lock(lock):
        started = time.monotonic()
        print(f"lock acquired after {started - asked:.0f} s", flush=True)
        for name in LOGS:
            (out / name).unlink(missing_ok=True)
        code = subprocess.call(guarded_command(out, args.timeout, args.max_rss_gib, args.target), cwd=ROOT,
                               env=build_environment(allow_build=True), timeout=args.timeout + 300)
    print(f"build exit {code} after {time.monotonic() - started:.0f} s", flush=True)
    archive = current_archive(args.target) if code == 0 else ""
    if not archive:
        print(f"no current archive; read {out / LOGS[3]}", file=sys.stderr)
        return code or 1
    print(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
