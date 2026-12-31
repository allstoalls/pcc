"""The ``__init__`` of the builtin exception classes called with slots or with a tuple: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import exception_init_source, extract_exception_init
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

RUNTIME = Path(extract_exception_init.RUNTIME)
PROOF = Path(exception_init_source.__file__).parent
OWN, KEEP, STORE, ORDINARY = "py_inherited_members.py", "py_exc_objects.py", "py_obj_ops_dispatch.py", "py_class_members.py"


def runtime_with(folder, file, function, old, new):
    for name in extract_exception_init.FILES:
        text = (RUNTIME / name).read_text("utf-8")
        if name == file:
            start = text.index(f"def {function}(")
            end = text.find("\n\n\n", start) if "\n\n\n" in text[start:] else len(text)
            body = text[start:end]
            assert body.count(old) == 1, body.count(old)
            text = text[:start] + body.replace(old, new) + text[end:]
        (folder / name).write_text(text, "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "exception_init_source.py").read_text("utf-8") == extract_exception_init.translate(), (
        "run python -m pcc.proof.extract_exception_init > pcc/proof/exception_init_source.py and repair the proof"
    )


#: The theorem as it is to be read. It states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.exception_init import as_called, right, roots_as_called
from pcc.proof.exception_init_source import (
    Event, Hold, Init, InitNamed, KeepAll, KeepNone, KeepOne, LetGo, Raise, Several, Single, own_called, plain_called, quick, quick_roots)
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool


def made(done: list[Event], whole: And[Bool, list[Event]], same: right(Both(True, done), whole)) -> Eq[whole, Both(True, done)]:
    return same


def left(done: list[Event], whole: And[Bool, list[Event]], same: right(Both(False, done), whole)) -> Eq[done, []]:
    return same


def one_argument(alone: Bool, kin: Bool, failed: Bool) -> Eq[
    quick_roots(False, False, True, True, False, kin, False, alone, False, False, False, failed), Both(True, [Hold(), KeepOne(), Single(), LetGo()])
]:
    match alone:
        case True:
            return Refl()
        case False:
            return Refl()


def two_arguments(alone: Bool, kin: Bool, failed: Bool) -> Eq[
    quick_roots(False, False, True, False, False, kin, False, alone, False, False, False, failed), Both(True, [Hold(), KeepAll(), Several(), LetGo()])
]:
    match alone:
        case True:
            return Refl()
        case False:
            return Refl()


def no_argument(tupled: Bool, kin: Bool, failed: Bool) -> Eq[
    quick(True, tupled, True, False, False, False, False, True, True, True, kin, False, True, False, False, False, failed),
    Both(True, [Hold(), KeepNone(), Single(), LetGo()])
]:
    return Refl()


def the_same_argument(few: Bool, none: Bool, kin: Bool, failed: Bool) -> Eq[
    quick_roots(False, False, True, few, none, kin, False, True, False, False, True, failed), Both(True, [])
]:
    match few:
        case True:
            return Refl()
        case False:
            return Refl()


def base_exception(within: Bool, few: Bool, none: Bool, kin: Bool, alone: Bool, unicode: Bool, system: Bool, failed: Bool) -> right(
    quick(True, True, within, False, False, False, False, True, few, none, kin, False, alone, unicode, system, False, failed),
    plain_called(False, few, none, False, unicode, system, True),
):
    match alone:
        case True:
            return as_called(True, True, within, False, False, False, False, True, few, none, kin, False, True, unicode, system, False, failed)
        case False:
            return as_called(True, True, within, False, False, False, False, True, few, none, kin, False, False, unicode, system, False, failed)


def with_members(within: Bool, named: Bool, few: Bool, none: Bool, itself: Bool, alone: Bool, unicode: Bool, system: Bool, settled: Bool, failed: Bool) -> right(
    quick(True, True, within, False, named, False, False, False, few, none, True, itself, alone, unicode, system, settled, failed),
    own_called(named, True, failed),
):
    return as_called(True, True, within, False, named, False, False, False, few, none, True, itself, alone, unicode, system, settled, failed)


def keywords(within: Bool, few: Bool, none: Bool, itself: Bool, alone: Bool, unicode: Bool, system: Bool, settled: Bool) -> Eq[
    quick(True, True, within, False, True, False, False, False, few, none, True, itself, alone, unicode, system, settled, True),
    Both(True, [InitNamed(), Raise()])
]:
    match within:
        case True:
            return Refl()
        case False:
            return Refl()


def another_class(few: Bool, none: Bool, itself: Bool, alone: Bool, unicode: Bool, system: Bool, settled: Bool, failed: Bool) -> Eq[
    quick_roots(False, False, False, few, none, False, itself, alone, unicode, system, settled, failed), Both(False, [])
]:
    return Refl()
'''


def test_the_theorem_says_that_the_short_call_is_the_ordinary_one():
    Session()._check_source("<claims>", "claims", CLAIMS)


def checked_with(source):
    session = Session()
    session._check_source("<exception_init_source>", "pcc.proof.exception_init_source", source)
    session._check_source(str(PROOF / "exception_init.py"), "pcc.proof.exception_init", (PROOF / "exception_init.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_exception_init.translate())


CALL, GIVEN, ROOTS, KEPT = "_exception_init_call", "_exception_init_given", "_exception_init_roots", "_exception_keep"
ALONE_ONLY = "        if (flags & (PY_FLAG_EXC_UNICODE_PAYLOAD | PY_FLAG_EXC_OS_PAYLOAD)) != 0:\n            return 1\n"


@pytest.mark.parametrize("file, function, old, new", [
    # The tuple of a call that has the receiver in it, as the arguments of the exception.
    (OWN, GIVEN, "        args = null()\n", ""),
    # Another exception class, keywords that BaseException does not take, and an exception that is lost.
    (OWN, CALL, "    elif py_exc_member_family(receiver) != family:\n        return 1\n", ""),
    (OWN, CALL, "        if ptr_is_null(keywords) == 0:\n            return 1\n", ""),
    (OWN, CALL, "    if status != 0:\n        return status\n", ""),
    # An exception whose record keeps the arguments, and a builtin exception itself, whose members come from them.
    (KEEP, KEPT, ALONE_ONLY, ""),
    (KEEP, KEPT, " or ptr_eq(state, exc) != 0", ""),
    # A reference that is not counted, one that is not let go, and the old value let go before the new one is there.
    (KEEP, KEPT, "        py_incref(value)\n", ""),
    (KEEP, KEPT, "        py_decref(old)\n", ""),
    (KEEP, KEPT, "        py_incref(value)\n        store_ptr(state, 24, value)\n", "        py_decref(old)\n        py_incref(value)\n        store_ptr(state, 24, value)\n"),
    # A flag that does not change with the value.
    (KEEP, KEPT, "        store_i32(state, 12, (flags & ~PY_FLAG_EXC_ARGS_TUPLE) | kept)\n", ""),
    (KEEP, KEPT, '            atomic_rmw_i32("and", state, 12, ~PY_FLAG_EXC_ARGS_TUPLE, "relaxed")\n', "            pass\n"),
    (KEEP, KEPT, "    if (load_i32(state, 12) & (PY_FLAG_EXC_UNICODE_PAYLOAD | PY_FLAG_EXC_OS_PAYLOAD)) == 0:\n", "    if status != 0:\n"),
])
def test_a_call_that_does_something_else_does_not_check(tmp_path, file, function, old, new):
    folder = runtime_with(tmp_path, file, function, old, new)
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_exception_init.translate(folder))


@pytest.mark.parametrize("file, function, old, new", [
    (OWN, GIVEN, "        receiver = load_ptr(values, 0)\n", "        receiver = load_ptr(values, C_POINTER_SIZE)\n"),
    (OWN, GIVEN, "        count = count - 1\n", ""),
    (OWN, GIVEN, "!= PY_TYPE_DICT or", "== PY_TYPE_DICT or"),
    (OWN, ROOTS, "load_ptr(load_ptr(sources, index * C_POINTER_SIZE), 0)", "load_ptr(sources, index * C_POINTER_SIZE)"),
    (OWN, ROOTS, "        index = index + 1\n", "        index = index + 2\n"),
    (OWN, ROOTS, "    if count > _EXCEPTION_VALUES:\n        return 1\n", ""),
    (OWN, CALL, "load_ptr(values, 0) if count != 0 else null(), 0)", "load_ptr(values, 0) if count != 0 else null(), 1)"),
    (OWN, CALL, "pcc_exception_keep(receiver, args, 1)", "pcc_exception_keep(receiver, args, 0)"),
    (OWN, CALL, "        if count < 2:\n", "        if count < 3:\n"),
    (OWN, CALL, "py_exc_init(receiver, family, args, keywords)", "py_exc_init(receiver, 0, args, keywords)"),
    (OWN, CALL, "py_exc_init(receiver, family, args, keywords)", "py_exc_init(receiver, family, args, null())"),
    (KEEP, KEPT, "if several != 0 else 0", "if several == 0 else 0"),
    (KEEP, KEPT, "store_ptr(state, 24, value)", "store_ptr(state, 72, value)"),
    (KEEP, KEPT, "if ptr_eq(old, value) != 0 and (flags & PY_FLAG_EXC_ARGS_TUPLE) == kept:", "if ptr_eq(old, value) != 0:"),
    (KEEP, "py_exc_set_args", "        elif count > 1:\n", "        elif count > 2:\n"),
    (KEEP, "py_exc_set_args", '        if count > 1:\n            atomic_rmw_i32("or"', '        if count == 1:\n            atomic_rmw_i32("or"'),
    (STORE, "_exc_init_slots", 'cstr("args")', 'cstr("__context__")'),
    (STORE, "py_exc_init", "    if _exc_check_keywords(family, _obj_type_name_cstr(exc), kwargs) != 0:\n        return -1\n", ""),
    (ORDINARY, CALL, "        if status == 0:\n", "        if status != 0:\n"),
])
def test_another_operand_or_question_is_refused(tmp_path, file, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_exception_init.translate(runtime_with(tmp_path, file, function, old, new)))
