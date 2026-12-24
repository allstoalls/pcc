"""Keep what the text of a source says about its imports.

Before anything is compiled, the passes that find a program's modules mask
and scan every source, and parse some of them, only to learn what it imports.
The answers follow from the text, the compiler and its settings alone, and
the library modules of a program do not change from one compile to the next.

All programs share one file of answers beside the kept objects of
``module_object_cache``, which owns the directory, its switch and its size.
An answer is a JSON value under the kind of question and a digest of the text.
"""

from __future__ import annotations

import json
import os
from typing import Optional

_SCHEMA = "pcc.source-answers.v1"
_NAME = "answers.pca"
# A program of 40 modules asks about 300 questions.
_KEPT = 4096


class _Answers:
    """The answers of one compile, and the file they come from."""

    def __init__(self, path: str):
        self.path = path
        self.known: dict = _read(path)
        self.used: dict = {}
        self.digests: dict = {}
        self.has_new = False


_open: Optional[_Answers] = None


def open_answers(ir_scaffold_mode: str, executable: str) -> None:
    """Read the kept answers of this compiler, if it keeps any."""
    from pcc.frontends.python.module_object_cache import _digest, program_settings

    global _open
    _open = None
    directory, settings = program_settings(str(ir_scaffold_mode), executable)
    if directory:
        key = _digest("source answers\n" + settings)
        _open = _Answers(os.path.join(directory, key[:2], key, _NAME))


def _read(path: str) -> dict:
    from pcc.frontends.python.module_object_cache import _bytes_digest

    try:
        with open(path, "rb") as stream:
            data = stream.read()
        end = data.find(b"\n")
        if end > 0 and data[:end].decode("ascii") == _SCHEMA + "\t" + _bytes_digest(data[end + 1:]):
            answers = json.loads(data[end + 1:].decode("ascii"))
            if isinstance(answers, dict):
                # What was used last is removed last.
                os.utime(path)
                return answers
        # A crash can leave a file without all of its bytes.
        os.unlink(path)
    except (OSError, ValueError):
        pass
    return {}


def answer(kind: str, text: str, make):
    """``make()``, or what it returned for this text before. The value is
    shared: callers do not change it."""
    answers = _open
    if answers is None or type(text) is not str:
        return make()
    digest = answers.digests.get(text)
    if digest is None:
        from pcc.frontends.python.module_object_cache import _digest

        try:
            digest = _digest(text)
        except UnicodeError:
            return make()
        answers.digests[text] = digest
    key = kind + " " + digest
    if key in answers.known:
        value = answers.known[key]
    else:
        value = make()
        answers.known[key] = value
        answers.has_new = True
    answers.used[key] = True
    return value


def close_answers() -> None:
    """Write the answers if there are new ones, and stop to keep them."""
    global _open
    answers = _open
    _open = None
    if answers is not None and answers.has_new:
        _write(answers)


def _write(answers: _Answers) -> None:
    from pcc.frontends.python.module_object_cache import _bytes_digest

    # What another compile added since this one began is asked again.
    unused = [key for key in answers.known if key not in answers.used]
    room = max(_KEPT - len(answers.used), 0)
    kept = {}
    for key in unused[max(len(unused) - room, 0):]:
        kept[key] = answers.known[key]
    for key in answers.used:
        kept[key] = answers.known[key]
    contents = json.dumps(kept).encode("ascii")
    temporary = answers.path + "." + str(os.getpid()) + ".tmp"
    try:
        os.makedirs(os.path.dirname(answers.path), exist_ok=True)
        with open(temporary, "wb") as stream:
            stream.write((_SCHEMA + "\t" + _bytes_digest(contents) + "\n").encode("ascii"))
            stream.write(contents)
        os.replace(temporary, answers.path)
    except OSError:
        if os.path.exists(temporary):
            os.unlink(temporary)
