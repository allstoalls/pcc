"""Dispatch a compiled program's multiprocessing child command.

This startup provider must not import the named-semaphore port. Merely linking
that port in a program does not initialize it: on a static Linux image the
shared-library loader intentionally rejects every dynamic-library request.
"""

import sys as _sys


# How the sources of spawn, resource_tracker and forkserver begin.
_COMMANDS = ("from multiprocessing.", "import sys; from multiprocessing.")


def _run_command():
    """Do what multiprocessing started this process for. Its processes are
    the interpreter with ``-c`` and a source that imports one of its modules;
    here the interpreter is the program itself, whose ``main`` calls this
    before the program's own module runs."""
    words = _sys.argv
    at = 1
    while at < len(words) and words[at][:1] == "-" and words[at] != "-c":
        at += 2 if words[at] == "-X" else 1
    if at + 1 >= len(words) or words[at] != "-c" or not words[at + 1].startswith(_COMMANDS):
        return
    # The native Windows semaphore provider still rejects multiprocessing.
    # Ordinary compiled programs need not import it merely to inspect argv.
    if _sys.platform == "win32":
        raise ImportError("_multiprocessing is not implemented for Windows")
    from types import ModuleType

    main = _sys.modules["__main__"] = ModuleType("__main__")
    _sys.argv = ["-c"] + words[at + 2:]
    exec(words[at + 1], main.__dict__)
    _sys.exit()
