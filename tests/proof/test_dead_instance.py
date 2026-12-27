"""Freeing a dead instance in one step: the runtime's source against the three steps."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_frees, free_source
from pcc.proof.session import CheckError, Session

PROOF = Path(free_source.__file__).parent
FILES = (extract_frees.BACKEND, extract_frees.CLASSES)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "free_source.py").read_text("utf-8") == extract_frees.translate(), (
        "run python -m pcc.proof.extract_frees > pcc/proof/free_source.py and repair the proofs"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.dead_instance import Ending, FromUntracked, dealloc_ends_as_before, one_step_frees
from pcc.proof.free_source import Steps, end_of_dealloc, free_dead_instance, free_object_memory, note_object_freeing
from pcc.proof.prelude import Both, Eq
from pcc.proof.runtime import Type


def the_same_state[S: Type](r: Steps[S], s: S, last: S, yes: Eq[free_dead_instance(r, s), Both(True, last)]) -> Eq[
    free_object_memory(r, r.untrack(note_object_freeing(r, s))), last
]:
    return one_step_frees(r, s, last, yes)


def untracked[S: Type](r: Steps[S], s: S, e: Eq[
    end_of_dealloc(r, s), free_object_memory(r, r.untrack(note_object_freeing(r, r.untrack(s))))
]) -> Ending[S, r, s]:
    return FromUntracked(e)


def every_death[S: Type](r: Steps[S], s: S) -> Ending[S, r, s]:
    return dealloc_ends_as_before(r, s)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


QUIET = '    if load_i32(global_addr("pcc_gc_free_watch_used"), 0) != 0:\n        return 0\n'
PLAIN = "    if _gc0_terminal_free_has_no_metadata(o) == 0:\n        return 0\n"
RETIRE = "    if pcc_allocator_object_retire_live(o) == 0:\n        return 0\n    free(o)\n    return 1\n"
MUTANTS = {
    "a used free watch is not asked for": (QUIET + PLAIN + "    py_gc_untrack(o)\n", PLAIN + "    py_gc_untrack(o)\n"),
    "metadata is not asked for": (QUIET + PLAIN + "    py_gc_untrack(o)\n", QUIET + "    py_gc_untrack(o)\n"),
    "nothing is asked after the wait": ("asks at this place as well.\n" + QUIET + PLAIN, "asks at this place as well.\n"),
    "metadata is not asked for after the wait": ("asks at this place as well.\n" + QUIET + PLAIN, "asks at this place as well.\n" + QUIET),
    "the object stays tracked": (PLAIN + "    py_gc_untrack(o)\n", PLAIN),
    "the object is freed twice": (RETIRE, RETIRE.replace("return 1", "return 0")),
    "the storage stays live": (RETIRE, "    free(o)\n    return 1\n"),
    "the memory is kept": (RETIRE, RETIRE.replace("    free(o)\n", "")),
}


def proved_against(folder, name):
    session = Session()
    session.load("pcc.proof.collector_refinement")
    session._check_source("<mutant>", f"{name}_source", extract_frees.translate(str(folder)))
    session._check_source("<theorem>", name, (PROOF / "dead_instance.py").read_text("utf-8").replace("pcc.proof.free_source", f"{name}_source"))


@pytest.fixture
def runtime(tmp_path):
    for name in FILES:
        (tmp_path / name).write_text((Path(extract_frees.RUNTIME) / name).read_text("utf-8"), "utf-8")
    return tmp_path


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_source_has_no_proof(name, runtime):
    old, new = MUTANTS[name]
    path = runtime / extract_frees.BACKEND
    text = path.read_text("utf-8")
    start = text.index("def pcc_gc_free_dead_instance(")
    end = text.index("@c_abi_export", start)
    assert text[start:end].count(old) == 1, text[start:end].count(old)
    path.write_text(text[:start] + text[start:end].replace(old, new) + text[end:], "utf-8")
    with pytest.raises(CheckError, match="<theorem>"):
        proved_against(runtime, "wrong_frees")


def test_the_unchanged_source_passes_the_same_way(runtime):
    proved_against(runtime, "same_frees")


def test_the_translator_refuses_a_step_that_it_does_not_know(runtime):
    path = runtime / extract_frees.BACKEND
    text = path.read_text("utf-8")
    start = text.index("def pcc_gc_free_dead_instance(")
    path.write_text(text[:start] + text[start:].replace("    py_gc_untrack(o)\n    # Untracking", "    py_gc_untrack(o)\n    pcc_gc_collect()\n    # Untracking", 1), "utf-8")
    with pytest.raises(extract_frees.Unsupported, match="pcc_gc_collect"):
        extract_frees.translate(str(runtime))
