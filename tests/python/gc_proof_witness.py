"""Run the live function and tracked-index observations with ordinary runtime defaults."""
import os
import platform
import subprocess
import sys

from tests.owned_runtime_c_fixture import link_c_harness_bounded


_machine = platform.machine().lower()
NATIVE_PROOF_UNAVAILABLE = None if (
    sys.platform == "linux" and _machine in ("x86_64", "amd64")
    or sys.platform == "darwin" and _machine == "arm64"
) else "requires native Linux x86-64 or macOS arm64"


def run_witness(directory, name, program, runtime_archive):
    source = directory / (name + ".c")
    executable = directory / name
    source.write_bytes(program.encode("utf-8"))
    built = link_c_harness_bounded(source, executable, runtime_archive=runtime_archive)
    assert built.returncode == 0, (built.stdout, built.stderr)

    # The observed paths depend on the ordinary refcount and logging policy.
    # Keep the caller's locale and isolate both runtime settings and tools.
    env = {key: os.environ[key] for key in ("LANG", "LC_ALL") if key in os.environ}
    env["PATH"] = "/nonexistent"
    run = subprocess.run([str(executable)], env=env, cwd=directory, capture_output=True, timeout=30)
    assert (run.returncode, run.stderr) == (42, b""), (run.returncode, run.stdout, run.stderr)
    return run.stdout
