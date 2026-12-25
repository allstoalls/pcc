"""Installed ``pcc`` launcher.

The console script and ``python -m pcc`` share the same dispatcher. CPython
executes this entry; pcc1 executes the native build of the same command path.
"""
from __future__ import annotations

import sys


def _route_to_test_compiler(argv) -> None:
    """Exec ``PCC_TEST_COMPILER`` (the test suite's native-compiler switch).

    See tests/pcc1_route.py: the environment matches its native compiles.
    An exec attempt is not a native completion or a passing compile.
    """
    import os

    target = os.environ.get("PCC_TEST_COMPILER", "")
    if not target or os.environ.get("PCC_TEST_COMPILER_ROUTED"):
        return
    env = dict(os.environ)
    env.pop("LC_ALL", None)
    env.update(
        PCC_HOST_PYTHON="/usr/bin/false",
        PCC_RUNTIME_CC="/usr/bin/false",
        PCC_NO_AUTO_PCC1="1",
        PCC_TEST_COMPILER_ROUTED="1",
    )
    log_path = os.environ.get("PCC_TEST_COMPILER_LOG", "")
    if log_path:
        import json

        # Successful exec never returns here. Keep this distinct from the
        # Python API route's paired attempt/completion records; the caller's
        # original exit/output assertions still own completion evidence.
        record = {"route": "native", "event": "exec_attempt", "kind": "pcc",
                  "compiler": target, "runtime_archive": env.get("PCC_RUNTIME_ARCHIVE"),
                  "invocation": "exec:" + str(os.getpid()),
                  "test": os.environ.get("PYTEST_CURRENT_TEST", "")}
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
    if sys.platform == "win32":
        # An exec there starts a second process and ends this one at once, so
        # the caller would see neither the compiler's status nor its output.
        import subprocess

        raise SystemExit(subprocess.run([target] + list(argv), env=env).returncode)
    os.execve(target, [target] + list(argv), env)


def start_compiler_workers(argv) -> None:
    """Start the process that forks the workers of a compile.

    It takes as long to import the compiler as this process does, and a
    compile would wait for it later. ``pcc a.py`` runs the program that an
    earlier command left, if there is one, so the command itself starts the
    workers when it has to compile.
    """
    if (not argv or argv[0].startswith("--pcc-") or "-o" not in argv
            or not any(argument.endswith(".py") for argument in argv)):
        return
    from pcc.frontends.python.worker_process_fork_server import start_server

    start_server()


def main(argv=None) -> int:
    if argv is None:
        argv = sys.argv[1:]
    _route_to_test_compiler(argv)
    start_compiler_workers(argv)

    # Deferred on purpose: importing the 11.7k-line dispatcher at module scope
    # is host startup cost for anything that only imports this launcher, and
    # ``pcc/__main__.py`` anchors the stage1 closure on the dispatcher itself.
    from pcc.driver.cli_bootstrap import bootstrap_cli_main

    return bootstrap_cli_main(list(argv))


if __name__ == "__main__":
    raise SystemExit(main())
