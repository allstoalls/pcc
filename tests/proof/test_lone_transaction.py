"""A process with one thread leaves the container locks alone: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_lone_transaction, lone_transaction_source
from pcc.proof.session import CheckError, Session

RUNTIME = Path(extract_lone_transaction.RUNTIME)
PROOF = Path(lone_transaction_source.__file__).parent
SOURCE = extract_lone_transaction.SOURCE


def gate(sign):
    return (
        '    if load_i32(global_addr("pcc_one_runs"), 0) != 0:\n'
        f'        holds: int = load_i32(global_addr("pcc_one_runs_holds"), 0) {sign} 1\n'
        '        store_i32(global_addr("pcc_one_runs_holds"), 0, holds)\n        return\n'
    )


def runtime_with(folder, function, old, new):
    text = (RUNTIME / SOURCE).read_text("utf-8")
    start = text.index(f"def {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    (folder / SOURCE).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "lone_transaction_source.py").read_text("utf-8") == extract_lone_transaction.translate(), (
        "run python -m pcc.proof.extract_lone_transaction > pcc/proof/lone_transaction_source.py and repair the proof"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.lone_transaction import begins, left_as_left, no_other, nothing_to_wait_for, released_as_taken
from pcc.proof.lone_transaction_source import releases, takes
from pcc.proof.prelude import And, Eq
from pcc.proof.runtime import Bool, Nat
from pcc.proof.sole_thread import Process, Run, State, Test, after


def start(cell: Nat) -> Process:
    return State(1, True, lambda _: False, lambda _: False, lambda _: False, lambda _: 0, cell)


def model(s: Process, t: Nat) -> And[Eq[after(s, Test(t)).locked(t), takes(s.alone)], Eq[after(s, Test(t)).plain(t), s.alone]]:
    return begins(s, t)


def released(cell: Nat, v: Process, run: Run[start(cell), v], t: Nat, locked: Eq[v.locked(t), True]) -> Eq[releases(v.alone), True]:
    return released_as_taken(cell, v, run, t, locked)


def left(cell: Nat, v: Process, run: Run[start(cell), v], t: Nat, plain: Eq[v.plain(t), True]) -> Eq[releases(v.alone), False]:
    return left_as_left(cell, v, run, t, plain)


def other(cell: Nat, v: Process, run: Run[start(cell), v], t: Nat, plain: Eq[v.plain(t), True], u: Nat, exists: Eq[u < v.threads, True]) -> Eq[u, t]:
    return no_other(cell, v, run, t, plain, u, exists)


def drained(cell: Nat, v: Process, run: Run[start(cell), v], t: Nat, mine: Eq[t < v.threads, True], alone: Eq[v.alone, True], u: Nat, exists: Eq[
    u < v.threads, True
]) -> Eq[u, t]:
    return nothing_to_wait_for(cell, v, run, t, mine, alone, u, exists)
'''


def test_the_theorems_say_that_the_unlock_answers_as_the_lock():
    Session()._check_source("<claims>", "claims", CLAIMS)


def checked_with(source):
    session = Session()
    session._check_source("<lone_transaction_source>", "pcc.proof.lone_transaction_source", source)
    session._check_source(str(PROOF / "lone_transaction.py"), "pcc.proof.lone_transaction", (PROOF / "lone_transaction.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_lone_transaction.translate())


@pytest.mark.parametrize("function", ["pcc_container_lock", "pcc_container_unlock", "pcc_container_lock_pair", "pcc_container_unlock_pair"])
def test_a_lock_that_asks_otherwise_than_its_unlock_does_not_check(tmp_path, function):
    source = extract_lone_transaction.translate(runtime_with(tmp_path, function, gate("-" if "unlock" in function else "+"), ""))
    with pytest.raises(CheckError):
        checked_with(source)


@pytest.mark.parametrize("function", ["pcc_container_lock", "pcc_container_unlock", "pcc_container_lock_pair", "pcc_container_unlock_pair"])
def test_a_lock_that_is_not_counted_is_refused(tmp_path, function):
    sign = "-" if "unlock" in function else "+"
    with pytest.raises(extract_lone_transaction.Unsupported):
        extract_lone_transaction.translate(runtime_with(tmp_path, function, f' {sign} 1\n        store_i32(', '\n        store_i32('))


def test_a_lock_word_in_another_function_is_refused(tmp_path):
    folder = runtime_with(tmp_path, "pcc_thread_no_park_exit", "    state = state - 1\n",
                          "    state = state - 1\n    store_i32(_container_stripe_word(0), 0, 0)\n")
    with pytest.raises(extract_lone_transaction.Unsupported):
        extract_lone_transaction.translate(folder)
