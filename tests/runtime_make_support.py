"""Host interpreter command used by the POSIX-shell runtime Make recipes."""
from pathlib import Path, PurePath
import shlex
import sys


def python_make_assignment(executable: str | PurePath | None = None) -> str:
    # The recipes expand this value in a shell, including when Make itself
    # runs under Git for Windows/MSYS. Preserve a drive-qualified path
    # without backslashes being interpreted as shell escape characters.
    path = executable if isinstance(executable, PurePath) else Path(executable or sys.executable)
    return "PYTHON=" + shlex.quote(path.as_posix())
