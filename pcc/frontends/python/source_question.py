"""Ask what the text of a source says about its imports.

A compile of a program keeps the answers (``source_answers``) and names the
function that looks for one here. Any other compile, such as that of a
runtime module, makes each answer when it is asked and loads no cache.
"""

from __future__ import annotations

_kept_answer = None


def keep_answers(kept_answer) -> None:
    """Ask ``kept_answer`` from now on; None makes every answer anew."""
    global _kept_answer
    _kept_answer = kept_answer


def answers_are_kept() -> bool:
    return _kept_answer is not None


def answer(kind: str, text: str, make):
    """``make()``, or what it returned for this text before. The value is
    shared: callers do not change it."""
    kept_answer = _kept_answer
    if kept_answer is None:
        return make()
    return kept_answer(kind, text, make)
