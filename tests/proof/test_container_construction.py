"""Which methods make an instance of a builtin container's subclass: the runtime against the proof."""

from __future__ import annotations

from itertools import product
from pathlib import Path

import pytest

from pcc.proof import container_construction as proof
from pcc.proof import container_construction_source as source
from pcc.proof import extract_container_construction
from pcc.proof.session import CheckError, Session

PROOF = Path(source.__file__).parent

#: The theorems as they are to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.container_construction import as_looked_up, claimed, first_init, first_new, known, of_program, still_inherited
from pcc.proof.container_construction_source import Owner, program_initializes, scan
from pcc.proof.prelude import Eq


def chosen(order: list[Owner]) -> Eq[claimed(scan(order, False, False), first_new(order), first_init(order)), True]:
    return as_looked_up(order)


def asked_again(order: list[Owner], all_known: Eq[known(order), True]) -> Eq[program_initializes(order), of_program(first_init(order))]:
    return still_inherited(order, all_known)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "container_construction_source.py").read_text("utf-8") == extract_container_construction.translate(), (
        "run python -m pcc.proof.extract_container_construction > pcc/proof/container_construction_source.py and repair the proof"
    )


def test_the_theorems_say_what_the_lookups_find():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    # A __new__ or an __init__ that the scan forgets.
    ("return scan(later, allocates or new, initializes or init)", "return scan(later, allocates, initializes or init)"),
    ("return scan(later, allocates or new, initializes or init)", "return scan(later, allocates or new, init)"),
    # One behind a list, which hides it, or behind a tuple, which does not.
    ("initializes or (not has_init and init))", "initializes or init)"),
    ("initializes or (not has_init and init))", "initializes)"),
    ("return OwnNew(tag, initializes)", "return OwnNew(tag, False)"),
    ("    if not initializes:\n        return Inherits(tag)\n", "    if not allocates:\n        return Inherits(tag)\n"),
    # The arguments of a tuple go to its __new__.
    ("return OwnInit() if has_init else General()", "return OwnInit()"),
    ("return False if has_init else program_initializes(later)", "return False"),
    ("return False if has_init else program_initializes(later)", "return program_initializes(later)"),
    ("return True if init else program_initializes(later)", "return init"),
])
def test_another_rule_is_not_proved(old, new):
    text = (PROOF / "container_construction_source.py").read_text("utf-8")
    assert text.count(old) == 1
    session = Session()
    session._check_source("<source>", "pcc.proof.container_construction_source", text.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "container_construction.py"), "pcc.proof.container_construction",
                              (PROOF / "container_construction.py").read_text("utf-8"))


def test_the_lookups_are_those_of_host_classes():
    """``first_new`` and ``first_init`` say what an order of real classes finds."""
    number = 0
    for container, before, behind in product((list, dict, set, tuple), product((0, 1, 2, 3), repeat=2), (0, 1, 2, 3)):
        owned = [{name: lambda self, *arguments: None for bit, name in ((1, "__new__"), (2, "__init__")) if methods & bit}
                 for methods in (*before, behind)]
        first, second, last = (type("Mixin", (), methods) for methods in owned)
        made = type("Made", (first, second, container, last), {})
        order = [source.Program("__new__" in base.__dict__, "__init__" in base.__dict__) if base not in (list, dict, set, tuple)
                 else source.Container(7, base is not tuple) for base in made.__mro__[:-1]]
        for name, found in (("__new__", proof.first_new(order)), ("__init__", proof.first_init(order))):
            owner = next(base for base in made.__mro__ if name in base.__dict__)
            expected = proof.OfObject if owner is object else proof.OfContainer if owner is container else proof.OfProgram
            assert type(found) is expected, (container, before, behind, name)
        number += 1
    assert number == 256


def test_another_runtime_is_not_read():
    special = extract_container_construction.SOURCE.read_text("utf-8")
    members = extract_container_construction.MEMBERS.read_text("utf-8")
    for old, new in (
        ("        elif container == 0 or container == PY_TYPE_TUPLE:\n", "        else:\n"),
        ("            if container == 0 and _inherits_container_method(owner, cstr(\"__new__\")) == 0:\n",
         "            if _inherits_container_method(owner, cstr(\"__new__\")) == 0:\n"),
        ("    return 0 if container == PY_TYPE_TUPLE else 2\n", "    return 2\n"),
        ("        if tag == container and container != PY_TYPE_TUPLE:\n", "        if tag == container:\n"),
    ):
        assert special.count(old) == 1, old
        with pytest.raises(extract_container_construction.Unsupported):
            extract_container_construction.translate(special.replace(old, new), members)
    old = "    return 1 if status == 0 else 0\n"
    start = members.index("def _inherits_container_method(")
    changed = members[:start] + members[start:].replace(old, "    return 1 if status <= 0 else 0\n", 1)
    assert changed != members
    with pytest.raises(extract_container_construction.Unsupported):
        extract_container_construction.translate(special, changed)
