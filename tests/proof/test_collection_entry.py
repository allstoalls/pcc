"""Two collections never run at once: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import collection_entry_source, extract_collection_entry
from pcc.proof.session import CheckError, Session

RUNTIME = Path(extract_collection_entry.RUNTIME)
PROOF = Path(collection_entry_source.__file__).parent
COLLECTOR = extract_collection_entry.SOURCE
GIVES_WAY = """    if atomic_load_i32(collecting_slot, 0, "acquire") != 0:
        # This thread asked for the stop while another collection had the
        # world stopped, and got it where that one lets its finalizers run.
        # The table and its batch belong to that collection until it ends.
        pcc_resume_world()
        return 0
"""


def runtime_with(folder, name, old, new):
    """The runtime's files, with one change."""
    for path in RUNTIME.glob("*.py"):
        if path.name != name:
            (folder / path.name).symlink_to(path)
    text = (RUNTIME / name).read_text("utf-8")
    marker = '@c_abi_export("pcc_gc_backend0_collect_impl")'
    if name == COLLECTOR and text.count(old) != 1 and marker in text:
        prefix, body = text.split(marker, 1)
        assert body.count(old) == 1, body.count(old)
        text = prefix + marker + body.replace(old, new)
    else:
        assert text.count(old) == 1, text.count(old)
        text = text.replace(old, new)
    (folder / name).write_text(text, "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "collection_entry_source.py").read_text("utf-8") == extract_collection_entry.translate(), (
        "run python -m pcc.proof.extract_collection_entry > pcc/proof/collection_entry_source.py and repair the proof"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.collection_entry import Process, Run, State, one_at_a_time, the_batch_is_kept
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def start() -> Process:
    return State(False, 0, False, 0, lambda _: False, lambda _: False)


def one(v: Process, run: Run[start(), v], t: Nat, u: Nat, here: Eq[v.judges(t) or v.finalizes(t), True], there: Eq[
    v.judges(u) or v.finalizes(u), True
]) -> Eq[t, u]:
    return one_at_a_time(v, run, t, u, here, there)


def kept(v: Process, run: Run[start(), v], t: Nat, here: Eq[v.finalizes(t), True], u: Nat) -> Eq[v.judges(u), False]:
    return the_batch_is_kept(v, run, t, here, u)
'''


#: Thread 1 collects and lets the world run, and thread 2 gets its stop then.
#: The moves are possible, so the theorems are not about runs that cannot be.
SECOND_THREAD = '''
from pcc.proof.collection_entry import Close, End, Enter, Halt, Open, Process, Run, Stop, Then, started
from pcc.proof.prelude import And, Both, Eq, Refl


def seen(v: Process) -> And[Eq[v.judges(2), False], Eq[v.finalizes(1), True]]:
    return SEEN


def second_stop(v: Process, rest: Run[MOVED, v]) -> Run[started(), v]:
    return Then(Stop(1), Refl(), Then(Enter(1), Both(Refl(), Both(Refl(), Both(Refl(), Refl()))), Then(Open(1), Refl(), Then(
        Stop(2), Refl(), Then(Enter(2), Both(Refl(), Both(Refl(), Both(Refl(), Refl()))), rest)
    ))))


def ends() -> And[Eq[LAST.stopped, False], Eq[LAST.collecting, False]]:
    return Both(Refl(), Refl())


def whole() -> Run[started(), LAST]:
    return second_stop(LAST, Then(Stop(1), Refl(), Then(Close(1), Both(Refl(), Both(Refl(), Refl())), Then(End(1), Refl(), Halt()))))
'''


def second_thread():
    def after(state, *moves):
        for move in moves:
            state = f"after({state}, {move})"
        return state

    moved = after("started()", "Stop(1)", "Enter(1)", "Open(1)", "Stop(2)", "Enter(2)")
    last = after(moved, "Stop(1)", "Close(1)", "End(1)")
    text = SECOND_THREAD.replace("Then, started", "Then, after, started")
    text = text.replace("def seen(v: Process) -> And[Eq[v.judges(2), False], Eq[v.finalizes(1), True]]:\n    return SEEN",
                        f"def seen() -> And[Eq[({moved}).judges(2), False], Eq[({moved}).finalizes(1), True]]:\n    return Both(Refl(), Refl())")
    return text.replace("MOVED", moved).replace("LAST", f"({last})")


def test_the_theorems_say_that_collections_do_not_overlap():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_a_second_thread_gives_way():
    Session()._check_source("<second>", "second", second_thread())


def test_without_the_second_look_the_proof_fails(tmp_path):
    source = extract_collection_entry.translate(runtime_with(tmp_path, COLLECTOR, GIVES_WAY, ""))
    enters = source.split("def enters")[1].split("\n\n\n")[0]
    assert enters.endswith("return True")
    with pytest.raises(CheckError, match=r"has type Good\(State\(false, owner, true, .* but Good\(State\(true, owner, true, t"):
        check_with_facts(source)


def check_with_facts(source):
    proof = (PROOF / "collection_entry.py").read_text("utf-8")
    start = proof.index("from pcc.proof.collection_entry_source import (")
    end = proof.index(")\n", start) + 2
    facts = source.split("from pcc.proof.runtime import Bool\n")[1]
    changed = proof[:start] + proof[end:].replace("\n\nclass Process(Data):", facts + "\n\nclass Process(Data):", 1)
    Session()._check_source("<changed>", "changed", changed)


@pytest.mark.parametrize("name, old, new, fact", [
    (COLLECTOR, "    collection_stw_start: i64 = pcc_platform_monotonic_us()\n",
     "    pcc_resume_world()\n    pcc_stop_the_world()\n    collection_stw_start: i64 = pcc_platform_monotonic_us()\n",
     "begins_with_the_world_stopped"),
    (COLLECTOR, "    atomic_store_i32(collecting_slot, 0, 1, \"release\")\n", "", "begins_with_the_world_stopped"),
    (COLLECTOR, "        depth: i64 = pcc_thread_world_release_held()\n",
     "        atomic_store_i32(collecting_slot, 0, 0, \"release\")\n        depth: i64 = pcc_thread_world_release_held()\n", "ends_before_the_world_runs"),
    (COLLECTOR, "    pcc_thread_world_reacquire_held(depth)\n",
     "    atomic_store_i32(collecting_slot, 0, 1, \"release\")\n        pcc_thread_world_reacquire_held(depth)\n", "keeps_it_while_finalizers_run"),
    (COLLECTOR, '@c_abi_export("pcc_gc_backend0_collect_impl")',
     'def again():\n    other = global_addr("py_gc_collecting")\n    store_i32(other, 0, 0)\n\n'
     '@c_abi_export("pcc_gc_backend0_collect_impl")', "nobody_else_writes"),
    (COLLECTOR, "    atomic_store_i32(collecting_slot, 0, 1, \"release\")\n",
     "    atomic_store_i32(collecting_slot, 0, 1, \"release\")\n    pcc_resume_world()\n", "ends_before_the_world_runs"),
    (COLLECTOR, "    atomic_store_i32(collecting_slot, 0, 1, \"release\")\n",
     "    atomic_store_i32(collecting_slot, 0, 1, \"release\")\n    slot = collecting_slot\n    store_i32(slot, 0, 0)\n",
     "ends_before_the_world_runs"),
    (COLLECTOR, "    pcc_resume_world()\n    # Private metadata",
     "    # Private metadata", "ends_before_the_world_runs"),
    (COLLECTOR, "        pcc_thread_world_reacquire_held(depth)\n",
     "        if user_code:\n            pcc_thread_world_reacquire_held(depth)\n", "keeps_it_while_finalizers_run"),
    ("freestanding_gc_state.py", 'define_global_i32("py_gc_collecting", 0)', "", "nobody_else_writes"),
    ("py_gc_backend.py", "__pcc_runtime_port__ = True\n",
     '__pcc_runtime_port__ = True\n\n\ndef again():\n    store_i32(global_addr("py_gc_collecting"), 0, 0)\n', "nobody_else_writes"),
])
def test_a_runtime_that_breaks_the_rules_is_not_modelled(tmp_path, name, old, new, fact):
    text = extract_collection_entry.translate(runtime_with(tmp_path, name, old, new))
    body = text.split(f"def {fact}() -> Bool:")[1].split("def ")[0]
    assert body.rstrip().endswith("return False")
    with pytest.raises(CheckError):
        check_with_facts(text)


def test_late_retry_cannot_skip_world_reacquisition(tmp_path):
    source=extract_collection_entry.translate(runtime_with(tmp_path,COLLECTOR,
        "        _maybe_finalize_unreachable(record, 1)\n        pcc_thread_world_reacquire_held(depth)",
        "        _maybe_finalize_unreachable(record, 1)"))
    body=source.split("def keeps_it_while_finalizers_run() -> Bool:")[1].split("def ")[0]
    assert body.rstrip().endswith("return False")
    with pytest.raises(CheckError):
        check_with_facts(source)
