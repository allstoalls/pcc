"""Keep what the text of a source says about its imports.

Before anything is compiled, the passes that find a program's modules mask
and scan every source, and parse some of them, only to learn what it imports.
The answers follow from the text, the compiler and its settings alone, and
the library modules of a program do not change from one compile to the next.

Each compile keeps its answers until discovery finishes, including cold
builds that do not keep objects. When enabled, programs also share one file
of answers beside the kept objects of ``module_object_cache``, which owns
the directory, its switch and its size. An answer is a JSON value under the
kind of question and a digest of the text.
"""

from __future__ import annotations

import json
import os
from typing import Optional

from pcc.frontends.python import source_question

_SCHEMA = "pcc.source-answers.v1"
_NAME = "answers.pca"
# A program that imports asyncio asks about 1,400 questions.
_KEPT = 12288
# A cold compile must not hold an unlimited answer or source-text graph.
# Keep the answer keys by digest; a small separate text memo only saves
# repeated hashing while the same source is being asked about. These are
# charged byte ceilings, not a claim about process RSS.
_COLD_ANSWER_LIMIT = 32768
_COLD_ANSWER_BYTES = 128 * 1024 * 1024
_COLD_DIGEST_LIMIT = 64
_COLD_DIGEST_BYTES = 16 * 1024 * 1024
_COLD_DEPTH = 16


class _Answers:
    """The answers of one compile, and the file they come from."""

    def __init__(self, path: str):
        self.path = path
        self.known: dict = _read(path) if path else {}
        self.used: dict = {}
        # Questions that only the making of another answer has asked. Once
        # that answer is kept nobody asks them again.
        self.inner: dict = {}
        self.depth = 0
        self.digests: dict = {}
        self.has_new = False
        self.cold_answer_bytes = 0
        self.cold_digest_bytes = 0
        self.cold_skips = 0


_open: Optional[_Answers] = None


def open_answers(ir_scaffold_mode: str, executable: str) -> None:
    """Start one compile's answers; read a persistent file only if enabled."""
    from pcc.frontends.python.module_object_cache import _digest, program_settings

    global _open
    _open = None
    directory, settings = program_settings(str(ir_scaffold_mode), executable)
    if directory:
        key = _digest("source answers\n" + settings)
        _open = _Answers(os.path.join(directory, key[:2], key, _NAME))
    else:
        # Cold builds can still ask the same question twice while discovering
        # one graph. This table never reads or writes persistent answers.
        _open = _Answers("")
    source_question.keep_answers(answer)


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


def _cold_text_charge(text: str) -> int:
    # Four bytes per code point covers the string's content representation;
    # the fixed allowance also accounts for its digest and table entry.
    return 384 + 4 * len(text)


def _cold_value_charge(value, remaining: int, depth: int = 0) -> int:
    """Conservatively charge the immutable/read-only answers we can retain.

    Stop before traversing an oversized or cyclic/custom value. Such an
    answer is still returned to its caller, just not kept. The persistent
    JSON path retains its original admission and storage contract.
    """
    if depth > _COLD_DEPTH or remaining < 128:
        return -1
    if type(value) is str:
        charge = 128 + 4 * len(value)
    elif type(value) is list or type(value) is tuple:
        charge = 128 + 16 * len(value)
        if charge > remaining:
            return -1
        for item in value:
            item_charge = _cold_value_charge(item, remaining - charge, depth + 1)
            if item_charge < 0:
                return -1
            charge += item_charge
    elif value is None or type(value) is bool:
        charge = 128
    elif type(value) is int and -9223372036854775808 <= value <= 9223372036854775807:
        charge = 128
    else:
        return -1
    return charge if charge <= remaining else -1


def _remember_cold_digest(answers: _Answers, text: str, digest: str) -> None:
    charge = _cold_text_charge(text)
    if (len(answers.digests) >= _COLD_DIGEST_LIMIT
            or answers.cold_digest_bytes + charge > _COLD_DIGEST_BYTES):
        # Only forget recent text-to-digest answers, never the digest-keyed
        # discoveries themselves. A later question hashes the source again.
        answers.digests.clear()
        answers.cold_digest_bytes = 0
    answers.digests[text] = digest
    answers.cold_digest_bytes += charge


def _remember_cold_answer(answers: _Answers, key: str, value) -> None:
    entry = 256 + 4 * len(key)
    if len(answers.known) >= _COLD_ANSWER_LIMIT:
        answers.cold_skips += 1
        return
    remaining = _COLD_ANSWER_BYTES - answers.cold_answer_bytes - entry
    charge = _cold_value_charge(value, remaining)
    if charge < 0:
        answers.cold_skips += 1
        return
    answers.known[key] = value
    answers.cold_answer_bytes += entry + charge


def answer(kind: str, text: str, make):
    """``make()``, or what it returned for this text before. The value is
    shared: callers do not change it."""
    answers = _open
    if answers is None or type(text) is not str:
        return make()
    if not answers.path and _cold_text_charge(text) > _COLD_DIGEST_BYTES:
        # Do not hash or retain arbitrarily large one-off input text.
        answers.cold_skips += 1
        return make()
    digest = answers.digests.get(text)
    if digest is None:
        from pcc.frontends.python.module_object_cache import _digest

        try:
            digest = _digest(text)
        except UnicodeError:
            return make()
        if answers.path:
            answers.digests[text] = digest
        else:
            _remember_cold_digest(answers, text, digest)
    key = kind + " " + digest
    if key in answers.known:
        value = answers.known[key]
    else:
        answers.depth += 1
        try:
            value = make()
        finally:
            answers.depth -= 1
        if answers.path:
            answers.known[key] = value
            answers.inner[key] = True
        else:
            _remember_cold_answer(answers, key, value)
    if answers.path and not answers.depth and key not in answers.used:
        answers.used[key] = True
        if key in answers.inner:
            answers.has_new = True
    return value


def close_answers() -> None:
    """Write the answers if there are new ones, and stop to keep them."""
    global _open
    answers = _open
    _open = None
    source_question.keep_answers(None)
    if answers is not None and answers.path and answers.has_new:
        _write(answers)


def _write(answers: _Answers) -> None:
    from pcc.frontends.python.module_object_cache import _bytes_digest

    # What another compile added since this one began is asked again.
    unused = [key for key in answers.known if key not in answers.used and key not in answers.inner]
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
