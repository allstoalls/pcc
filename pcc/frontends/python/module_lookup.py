"""Look for each module once while a compile finds out what it compiles.

Every pass over the program asks where a module lives and which provider tree
owns a file. A program with 39 modules made 62,000 ``stat`` calls that way,
nearly all of them for answers it already had. One compile sees one state of
the files, so it keeps what it found until its modules are known.

Nothing outlives that stretch, and a caller outside of it always looks.
"""

from __future__ import annotations

from typing import Optional

_found: Optional[dict] = None


def hold() -> bool:
    """Start to keep answers. False when a caller further out already does."""
    global _found
    if _found is not None:
        return False
    _found = {}
    return True


def forget() -> None:
    """The compile wrote files that a module name could now find."""
    global _found
    if _found is not None:
        _found = {}


def release() -> None:
    global _found
    _found = None


def look(kind: str, name: str, find):
    """``find(name)``, asked once per ``kind`` and name while answers are kept."""
    found = _found
    if found is None:
        return find(name)
    key = kind + "\n" + name
    if key in found:
        return found[key]
    answer = find(name)
    found[key] = answer
    return answer
