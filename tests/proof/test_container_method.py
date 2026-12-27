"""A bound container method called with roots or with a tuple: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import container_method_source, extract_container_method
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

SOURCE = Path(extract_container_method.RUNTIME) / extract_container_method.FILE
PROOF = Path(container_method_source.__file__).parent


def runtime_with(folder, function, old, new):
    text = SOURCE.read_text("utf-8")
    start = text.index(f"def {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    (folder / SOURCE.name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "container_method_source.py").read_text("utf-8") == extract_container_method.translate(), (
        "run python -m pcc.proof.extract_container_method > pcc/proof/container_method_source.py and repair the proof"
    )


#: The theorem as it is to be read. It states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.container_method import as_called, right
from pcc.proof.container_method_source import Event, add_called, append_called, get_called, quick, setdefault_called
from pcc.proof.prelude import And, Both, Eq
from pcc.proof.runtime import Bool


def made(done: list[Event], whole: And[Bool, list[Event]], same: right(Both(True, done), whole)) -> Eq[whole, Both(True, done)]:
    return same


def left(done: list[Event], whole: And[Bool, list[Event]], same: right(Both(False, done), whole)) -> Eq[done, []]:
    return same


def appended(puts: Bool, one: Bool, failed: Bool) -> right(quick(True, False, True, False, False, False, puts, one, True, failed), append_called(failed)):
    return as_called(True, False, True, False, False, False, puts, one, True, failed)


def the_rest(function: Bool, none: Bool, bound: Bool, adds: Bool, gets: Bool, puts: Bool, one: Bool, few: Bool, failed: Bool) -> right(
    quick(function, none, False, bound, adds, gets, puts, one, few, failed),
    add_called(failed) if adds else get_called(one, failed) if gets else setdefault_called(one, failed),
):
    return as_called(function, none, False, bound, adds, gets, puts, one, few, failed)
'''


def test_the_theorem_says_that_the_short_call_is_the_ordinary_one():
    Session()._check_source("<claims>", "claims", CLAIMS)


def checked_with(source):
    session = Session()
    session._check_source("<container_method_source>", "pcc.proof.container_method_source", source)
    session._check_source(str(PROOF / "container_method.py"), "pcc.proof.container_method", (PROOF / "container_method.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_container_method.translate())


QUICK = extract_container_method.QUICK


@pytest.mark.parametrize("function, old, new", [
    (QUICK, "            if operation == 1:\n", "            if operation == 5:\n"),
    (QUICK, "            if count != 1:\n                return 1\n            py_set_add(", "            py_set_add("),
])
def test_a_call_that_does_something_else_does_not_check(tmp_path, function, old, new):
    source = extract_container_method.translate(runtime_with(tmp_path, function, old, new))
    with pytest.raises(CheckError):
        checked_with(source)


@pytest.mark.parametrize("function, old, new", [
    (QUICK, "py_set_add(load_ptr(receiver, 0), load_ptr(load_ptr(sources, 0), 0))", "py_set_add(load_ptr(receiver, 0), load_ptr(receiver, 0))"),
    (QUICK, "load_ptr(method, 64)", "load_ptr(method, 72)"),
    (QUICK, "        elif (operation == 1 or operation == 5) and count <= 2:", "        elif operation == 1 or operation == 5:"),
    (QUICK, "            if count == 1:\n", "            if count != 1:\n"),
    (QUICK, "    if py_err_occurred() != 0:\n        return -1\n", ""),
    ("_bound_method_arity", "return 212", "return 213"),
    ("_py_bound_method_entry", "    if status == 0:\n", "    if status != 0:\n"),
])
def test_another_operand_question_or_number_of_arguments_is_refused(tmp_path, function, old, new):
    with pytest.raises(Unsupported):
        extract_container_method.translate(runtime_with(tmp_path, function, old, new))
