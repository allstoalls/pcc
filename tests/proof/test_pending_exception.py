"""The checks of compiled code that read a word instead of calling ``py_err_occurred``."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_pending_exception, pending_exception_source
from pcc.proof.session import CheckError, Session

PROOF = Path(pending_exception_source.__file__).parent
SUBSTRATE = Path(extract_pending_exception.RUNTIME) / extract_pending_exception.FILE

CLAIMS = """
from __future__ import annotations

from pcc.proof.pending_exception import answers, answers_alike, asked, kept_by_set, kept_by_swap, quiet
from pcc.proof.pending_exception_source import number, py_err_occurred, py_tls_exc_set, py_tls_exc_swap_slot
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat


def unasked(pending: Bool) -> Eq[py_err_occurred(0, pending), 0]:
    return quiet(pending)


def alike(first: Nat, second: Nat, pending: Bool) -> Eq[
    asked(first, second, pending), py_err_occurred(first if first == 0 else second, pending),
]:
    return answers_alike(first, second, pending)


def exact(others: Nat, pending: Bool) -> Eq[py_err_occurred(others + number(pending), pending), number(pending)]:
    return answers(others, pending)


def after_a_set(others: Nat, pending: Bool, given: Bool) -> Eq[
    py_tls_exc_set(others + number(pending), pending, given), others + number(given),
]:
    return kept_by_set(others, pending, given)


def after_a_swap(others: Nat, pending: Bool, given: Bool, rooted: Bool) -> Eq[
    py_tls_exc_swap_slot(others + number(pending), pending, given, rooted), others + number(given),
]:
    return kept_by_swap(others, pending, given, rooted)
"""


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "pending_exception_source.py").read_text("utf-8") == extract_pending_exception.translate(), (
        "run python -m pcc.proof.extract_pending_exception > pcc/proof/pending_exception_source.py and repair the proof"
    )


def test_the_theorems_say_that_the_answer_is_the_same():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_another_function_is_not_proved():
    source = (PROOF / "pending_exception_source.py").read_text("utf-8")
    first = "    if count == 0:\n        return 0\n"
    assert source.count(first) == 1
    session = Session()
    session._check_source("<other>", "pcc.proof.pending_exception_source", source.replace(first, ""))
    with pytest.raises(CheckError):
        session._check_source("<proof>", "pcc.proof.pending_exception", (PROOF / "pending_exception.py").read_text("utf-8"))


@pytest.mark.parametrize("old, new", (
    # The word is asked at another place, after the slot, or after a call.
    ('global_addr("py_exc_pending_threads"), 192, "relaxed") == 0', 'global_addr("py_exc_pending_threads"), 128, "relaxed") == 0'),
    ('    if ptr_is_null(global_load_ptr("py_tls_current_exc_storage")):\n        return 0\n    return 1\n',
     '    if ptr_is_null(py_tls_exc_get()):\n        return 0\n    return 1\n'),
    # A change of the slot that is not counted, or counted as another one.
    ('        global_store_ptr("py_tls_current_exc_storage", exc)\n        _exc_pending_transition(was_set, 1)\n',
     '        global_store_ptr("py_tls_current_exc_storage", exc)\n'),
    ("    _exc_pending_transition(was_set, now_set)\n", "    _exc_pending_transition(now_set, was_set)\n"),
    ("192, now_set - was_set,", "192, was_set - now_set,"),
    ("    return global_load_ptr(\"py_tls_current_exc_storage\")\n",
     "    global_store_ptr(\"py_tls_current_exc_storage\", null())\n    return null()\n"),
))
def test_a_runtime_that_asks_otherwise_is_refused(tmp_path, old, new):
    text = SUBSTRATE.read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / SUBSTRATE.name).write_text(text.replace(old, new), "utf-8")
    with pytest.raises(extract_pending_exception.Unsupported):
        extract_pending_exception.translate(str(tmp_path))
