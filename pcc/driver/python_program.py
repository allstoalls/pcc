"""Start a compiled Python program the way ``python3 program.py`` runs one.

The program runs for as long as it takes, and a signal that is sent to the
command reaches the program. A service manager knows only the command's process:
a program that ran as its child would outlive it.
"""
import os
import sys

_PASSED_ON = ("SIGINT", "SIGTERM", "SIGHUP", "SIGQUIT", "SIGUSR1", "SIGUSR2")
_PYTHON_ARGV0_MARKER = "--pcc-internal-python-argv0-v1"
_PYTHON_LAUNCHER_MARKER = "--pcc-internal-python-argv0-v2"


def script_command(executable: str, execution_mode: str, logical_argv0: str, program_args):
    """Build the private argv envelope consumed by ``py_set_program_args``.

    A native script can run another script using sys.executable. Keep the
    native launcher's path separate from the cache file and sys.argv[0].
    A host invocation must never publish CPython as a reusable interpreter.
    Direct execution of the compiled file consumes neither envelope.
    """
    launcher = sys.executable if sys.implementation.name == "pcc" else ""
    if launcher:
        command = [executable, _PYTHON_LAUNCHER_MARKER, execution_mode, launcher, logical_argv0]
    else:
        command = [executable, _PYTHON_ARGV0_MARKER, execution_mode, logical_argv0]
    i = 0
    while i < len(program_args):
        command.append(program_args[i])
        i += 1
    return command


def become(command) -> int:
    """Replace this process with ``command``.

    Windows cannot do that. There the command runs as a child, and its exit
    status is the result.
    """
    if sys.platform == "win32":
        return run(command)
    sys.stdout.flush()
    sys.stderr.flush()
    os.execv(command[0], command)
    raise AssertionError("execv returned")


def run(command) -> int:
    """Run ``command`` as a child that has files to clean up after it, and
    return its exit status: as in a shell, 128 more than the signal that
    ended it."""
    # A cache hit replaces the launcher on POSIX. Only the child process
    # path needs signal forwarding and process creation.
    import signal
    import subprocess

    children = []

    def pass_on(number, _frame):
        for child in children:
            child.send_signal(number)

    replaced = []
    for name in _PASSED_ON:
        number = getattr(signal, name, None)
        if number is not None:
            replaced.append((number, signal.signal(number, pass_on)))
    try:
        children.append(subprocess.Popen(command))
        status = children[0].wait()
    finally:
        for number, handler in replaced:
            signal.signal(number, signal.SIG_DFL if handler is None else handler)
    return status if status >= 0 else 128 - status
