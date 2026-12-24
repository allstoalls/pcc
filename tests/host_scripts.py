"""Programs a test hands to the compiler in place of a real tool."""

import os
import sys
from pathlib import Path


def python_tool(path: Path, source: str) -> Path:
    """Make Python ``source`` a program at ``path`` and return its file.

    A system without ``#!`` lines gets a command file beside the script, so
    the returned name can carry a suffix.
    """
    if os.name != "nt":
        path.write_text("#!" + sys.executable + "\n" + source, encoding="utf-8")
        path.chmod(0o755)
        return path
    script = path.with_name(path.name + ".py")
    script.write_text(source, encoding="utf-8")
    command = path.with_name(path.name + ".cmd")
    command.write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    return command
