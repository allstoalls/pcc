"""isinstance answers from what it knows of the class as after all its questions: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import class_check_source, extract_class_check
from pcc.proof.session import CheckError, Session

RUNTIME = Path(extract_class_check.RUNTIME)
PROOF = Path(class_check_source.__file__).parent
NAMES = (extract_class_check.SOURCE, extract_class_check.MEMBERS, extract_class_check.STRINGS, extract_class_check.CONSTANTS, extract_class_check.CLASSES)


def runtime_with(folder, name, function, old, new):
    text = (RUNTIME / name).read_text("utf-8")
    start = text.index(f"\ndef {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    for other in NAMES:
        if other != name:
            (folder / other).symlink_to(RUNTIME / other)
    (folder / name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "class_check_source.py").read_text("utf-8") == extract_class_check.translate(), (
        "run python -m pcc.proof.extract_class_check > pcc/proof/class_check_source.py and repair the proof"
    )


#: The theorem as it is to be read: a yes and a no are the answer of the whole look.
CLAIMS = '''
from pcc.proof.class_check import same_answer, same_claim
from pcc.proof.class_check_source import No, Tag, Yes, answers, gathers, known, ladder, noted
from pcc.proof.collector_refinement import look
from pcc.proof.prelude import Eq, Refl, subst, sym
from pcc.proof.class_check import right
from pcc.proof.runtime import Bool, Pi


def yes(of: Tag, tag: Tag, simple: Bool, exact: Bool, inside: Bool, claims: Bool, text: Bool, derives: Pi[Eq[exact or inside, False], lambda _: Eq[text, False]], said: Eq[
    known(noted(of), tag, simple, exact, inside, claims), Yes()
]) -> Eq[ladder(of, tag, exact, inside, text), True]:
    return subst(lambda a: right(a, ladder(of, tag, exact, inside, text)), said, same_answer(of, tag, simple, exact, inside, claims, text, derives))


def no(of: Tag, tag: Tag, simple: Bool, exact: Bool, inside: Bool, claims: Bool, text: Bool, derives: Pi[Eq[exact or inside, False], lambda _: Eq[text, False]], said: Eq[
    known(noted(of), tag, simple, exact, inside, claims), No()
]) -> Eq[ladder(of, tag, exact, inside, text), False]:
    return subst(lambda a: right(a, ladder(of, tag, exact, inside, text)), said, same_answer(of, tag, simple, exact, inside, claims, text, derives))


def no_class_claims(marks: list[Bool], none: Eq[gathers(marks, False), False]) -> Eq[answers(marks), False]:
    return subst(lambda b: Eq[b, False], same_claim(marks), none)
'''


def test_the_theorem_says_that_an_answer_is_the_whole_answer():
    Session()._check_source("<claims>", "claims", CLAIMS)


def checked_with(source):
    session = Session()
    session._check_source("<class_check_source>", "pcc.proof.class_check_source", source)
    session._check_source(str(PROOF / "class_check.py"), "pcc.proof.class_check", (PROOF / "class_check.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_class_check.translate())


@pytest.mark.parametrize("old, new", [
    ("(tag == PY_TYPE_BOOL and kind == PY_TYPE_INT + 1)", "(tag == PY_TYPE_BOOL and kind == 63)"),  # True is an int
    ("            return member\n        hooks = hooks", "            return 0\n        hooks = hooks"),  # refused: another loop
    ("return 0 if (hooks & 128) == 0 else -1", "return 1"),
    ("return 0 if (hooks & 128) == 0 else -1", "return 0 if (hooks & 64) == 0 else -1"),
    ("        hooks = hooks | load_i32(owner, PYCLASSOBJECT_STORE_HOOKS_OFFSET)\n", ""),
    ("        if kind == 63:\n            return 0\n", "        if kind == 63:\n            return 1\n"),
    ("    if ptr_eq(own, cls) != 0:\n        return member\n", "    if ptr_eq(own, cls) != 0:\n        return 0\n"),
    ("member: int = -1 if kind <= PY_TYPE_BOOL + 1 or", "member: int = -1 if kind <= PY_TYPE_NONE + 1 or"),
])
def test_another_quick_look_does_not_check(tmp_path, old, new):
    folder = runtime_with(tmp_path, extract_class_check.SOURCE, "_isinstance_known", old, new)
    with pytest.raises((CheckError, extract_class_check.Unsupported)):
        checked_with(extract_class_check.translate(folder))


@pytest.mark.parametrize("name, function, old, new", [
    # The whole look asks for a class that the note does not know.
    (extract_class_check.SOURCE, "py_builtin_type_class_tag",
     '    if ptr_eq(value, global_load_ptr("pcc_type_cls_property")) != 0:\n        return PY_TYPE_PROPERTY\n', ""),
    (extract_class_check.SOURCE, "_note_class_check", "tag <= PY_TYPE_TUPLE", "tag <= PY_TYPE_SET"),
    (extract_class_check.MEMBERS, "py_isinstance", "    if ptr_is_null(obj_cls) != 0:\n        return 0\n", ""),
    # Another class than one in the MRO answers for the object.
    (extract_class_check.CLASSES, "_answers_dunder_class", "    index: int = 0\n", "    index: int = 1\n"),
    # The word would say that some class has the mark before one has it.
    (extract_class_check.CLASSES, "_note_class_store_hook", '        store_i32(global_addr("pcc_class_answers_class"), 0, 1)\n', ""),
])
def test_another_whole_look_is_refused(tmp_path, name, function, old, new):
    folder = runtime_with(tmp_path, name, function, old, new)
    with pytest.raises((KeyError, extract_class_check.Unsupported)):
        extract_class_check.translate(folder)
