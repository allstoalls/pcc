"""The ``__init__`` of list, dict and set called with slots or with a tuple: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import container_init_source, extract_container_init
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

RUNTIME = Path(extract_container_init.RUNTIME)
PROOF = Path(container_init_source.__file__).parent
OWN, FILL, ORDINARY = "py_inherited_members.py", "py_class_builtin_types.py", "py_class_members.py"


def runtime_with(folder, file, function, old, new):
    for name in extract_container_init.FILES:
        text = (RUNTIME / name).read_text("utf-8")
        if name == file:
            start = text.index(f"def {function}(")
            end = text.index("\n\n\n", start)
            body = text[start:end]
            assert body.count(old) == 1, body.count(old)
            text = text[:start] + body.replace(old, new) + text[end:]
        (folder / name).write_text(text, "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "container_init_source.py").read_text("utf-8") == extract_container_init.translate(), (
        "run python -m pcc.proof.extract_container_init > pcc/proof/container_init_source.py and repair the proof"
    )


#: The theorem as it is to be read. It states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.container_init import as_called, right
from pcc.proof.container_init_source import Clear, Event, Fill, Raise, Twice, container_called, dict_called, quick
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool


def made(done: list[Event], whole: And[Bool, list[Event]], same: right(Both(True, done), whole)) -> Eq[whole, Both(True, done)]:
    return same


def left(done: list[Event], whole: And[Bool, list[Event]], same: right(Both(False, done), whole)) -> Eq[done, []]:
    return same


def a_list_with_items(within: Bool, frozen: Bool, itself: Bool, failed: Bool) -> right(
    quick(True, within, False, True, False, True, False, True, frozen, True, True, itself, failed),
    container_called(True, False, False, True, True, itself, failed),
):
    return as_called(True, within, False, True, False, False, True, False, True, frozen, True, True, itself, failed)


def a_list_from_itself(within: Bool) -> Eq[
    quick(True, within, False, True, False, True, False, True, False, True, True, True, False), Both(True, [Clear(), Twice()])
]:
    match within:
        case True:
            return Refl()
        case False:
            return Refl()


def a_dict(within: Bool, named: Bool, frozen: Bool, itself: Bool, failed: Bool) -> right(
    quick(True, within, False, True, named, False, True, True, frozen, True, True, itself, failed), dict_called(True, named, True, failed),
):
    return as_called(True, within, False, True, named, False, False, True, True, frozen, True, True, itself, failed)


def keywords_that_new_takes(few: Bool, listed: Bool, one: Bool, itself: Bool, failed: Bool) -> Eq[
    container_called(few, True, True, listed, one, itself, failed), container_called(few, False, False, listed, one, itself, failed)
]:
    return Refl()


def a_new_set(within: Bool) -> Eq[quick(True, within, False, True, False, False, False, True, False, False, True, False, False), Both(True, [Fill()])]:
    match within:
        case True:
            return Refl()
        case False:
            return Refl()


def a_filled_set(within: Bool) -> Eq[
    quick(True, within, False, True, False, False, False, True, False, True, True, False, True), Both(True, [Clear(), Fill(), Raise()])
]:
    match within:
        case True:
            return Refl()
        case False:
            return Refl()
'''


def test_the_theorem_says_that_the_short_call_is_the_ordinary_one():
    Session()._check_source("<claims>", "claims", CLAIMS)


def checked_with(source):
    session = Session()
    session._check_source("<container_init_source>", "pcc.proof.container_init_source", source)
    session._check_source(str(PROOF / "container_init.py"), "pcc.proof.container_init", (PROOF / "container_init.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_container_init.translate())


INIT, CALL, RULE = "_init_call", extract_container_init.QUICK, "_container_subclass_init"


@pytest.mark.parametrize("file, function, old, new", [
    # A list or set that keeps its items, and a frozenset that loses them.
    (FILL, RULE, "        if py_list_len(value) != 0:\n            py_list_clear(value)\n", "        pass\n"),
    (FILL, RULE, "        if py_set_len(value) != 0:\n            py_set_clear(value)\n", "        pass\n"),
    (OWN, INIT, "        if ptr_is_null(value) == 0 and py_set_is_frozen(value) != 0:\n            return 1\n", ""),
    # A list whose own __iter__ would be asked for the items of the list itself.
    (FILL, RULE, "ptr_eq(load_ptr(argument, 0), receiver) != 0", "ptr_eq(load_ptr(argument, 0), receiver) == 0"),
    # An argument, keywords or an exception that is lost.
    (FILL, "_container_subclass_fill", "    if ptr_is_null(argument) == 0:\n", "    if ptr_is_null(argument) == 0 and ptr_is_null(keywords) != 0:\n"),
    (FILL, "_container_subclass_fill", "        py_dict_update_object(value, keywords)\n", "        pass\n"),
    (OWN, INIT, "keywords) != 0:\n        return -1\n", "keywords) != 0:\n        return 0\n"),
    # Keywords that list and set refuse, and a second argument.
    (OWN, CALL, "    elif number < _OF_DICT or number >= _OF_SET:\n        return 1\n", ""),
])
def test_a_call_that_does_something_else_does_not_check(tmp_path, file, function, old, new):
    folder = runtime_with(tmp_path, file, function, old, new)
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_container_init.translate(folder))


@pytest.mark.parametrize("file, function, old, new", [
    (OWN, CALL, "        receiver = load_ptr(items, 0)\n", "        receiver = load_ptr(items, C_POINTER_SIZE)\n"),
    (OWN, CALL, "items if count != 0 else null()", "items if count > 1 else null()"),
    (OWN, CALL, "number % _OWNER_BLOCK != _INIT", "number % _OWNER_BLOCK == _INIT"),
    (FILL, RULE, "        py_list_extend(value, value)\n", "        py_list_extend(value, receiver)\n"),
    (OWN, INIT, "value = py_dict_payload(receiver)", "value = py_set_payload(receiver)"),
    (OWN, INIT, "value, argument, null(), 0, keywords)", "value, argument, null(), 0, null())"),
    (FILL, "_container_subclass_fill", "py_list_extend(value, load_ptr(argument, 0))", "py_list_extend(value, argument)"),
    (FILL, "_container_subclass_fill", "    return -1 if py_err_occurred() != 0 else 0", "    return 0"),
    (ORDINARY, "_container_init", "    if given > 1:\n", "    if given > 2:\n"),
    (ORDINARY, "_container_init", "_new_takes_keywords(slots, tag) == 0", "_new_takes_keywords(slots, tag) != 0"),
    (ORDINARY, "_container_mutation", "            py_list_extend(storage, storage)\n", "            py_list_extend(storage, first)\n"),
    (ORDINARY, "_dict_update_call", "py_dict_update(storage, load_ptr(slots, 2 * C_POINTER_SIZE))", "py_dict_update(storage, storage)"),
])
def test_another_operand_or_question_is_refused(tmp_path, file, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_container_init.translate(runtime_with(tmp_path, file, function, old, new)))
