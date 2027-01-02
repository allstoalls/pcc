"""While the word says that one thread runs, no other one runs: the thread kernel against the proof."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from pcc.proof import extract_one_runs, one_runs_source
from pcc.proof.session import CheckError, Session

PROOF = Path(one_runs_source.__file__).parent
RUNTIME = Path(extract_one_runs.RUNTIME)
KERNEL = extract_one_runs.KERNEL


def runtime_with(folder, name, old, new, times=1):
    text = (RUNTIME / name).read_text("utf-8")
    assert text.count(old) == times, text.count(old)
    for other in os.listdir(RUNTIME):
        if other.endswith(".py") and other != name:
            (folder / other).symlink_to(RUNTIME / other)
    (folder / name).write_text(text.replace(old, new, 1), "utf-8")
    return str(folder)


def checked_with(source):
    session = Session()
    session._check_source("<one_runs_source>", "pcc.proof.one_runs_source", source)
    session._check_source(str(PROOF / "one_runs.py"), "pcc.proof.one_runs", (PROOF / "one_runs.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "one_runs_source.py").read_text("utf-8") == extract_one_runs.translate(), (
        "run python -m pcc.proof.extract_one_runs > pcc/proof/one_runs_source.py and repair the proof"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.one_runs import Process, Run, State, left_as_left, no_other, released_as_taken
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat, suc


def start(first: Nat) -> Process:
    return State(lambda u: u == first, False, first, lambda _: False, 0)


def other(first: Nat, v: Process, run: Run[start(first), v], yes: Eq[v.one, True], u: Nat, runs: Eq[v.runs(u), True]) -> Eq[u, v.owner]:
    return no_other(first, v, run, yes, u, runs)


def released(first: Nat, v: Process, run: Run[start(first), v], t: Nat, has: Eq[v.locked(t), True]) -> Eq[v.one, False]:
    return released_as_taken(first, v, run, t, has)


def left(first: Nat, v: Process, run: Run[start(first), v], n: Nat, some: Eq[v.holds, suc(n)]) -> Eq[v.one, True]:
    return left_as_left(first, v, run, n, some)
'''


def test_the_theorems_say_that_no_other_thread_runs():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_proof_checks_with_the_translation():
    checked_with(extract_one_runs.translate())


@pytest.mark.parametrize(("name", "old", "new", "times"), [
    # A thread runs again, or registers, without a look at the word.
    (KERNEL, "    ) or _one_runs_other() != 0:\n", "    ):\n", 1),
    (KERNEL, ' != 0 or _one_runs_other() != 0\n', " != 0\n", 1),
    (KERNEL, '        or _world_i64(global_addr("pcc_one_runs_thread_py")) == 0\n    ):\n        return 0\n',
     '        or _world_i64(global_addr("pcc_one_runs_thread_py")) != 0\n    ):\n        return 0\n', 1),
    # The one that runs alone is not told that a thread waits.
    (KERNEL, "        pthread_cond_wait(cond, lock)\n    _one_runs_waiter(-1)\n    _thread_record", "        pthread_cond_wait(cond, lock)\n    _thread_record", 1),
    # A thread begins to wait, or ends, and the word stays 1.
    (KERNEL, "    _one_runs_end()\n    _thread_record_mark(2, frame)\n", "    _thread_record_mark(2, frame)\n", 1),
    (KERNEL, '        _one_runs_end()\n        _tls_store_i64(global_addr("pcc_tls_thread_id_py"), 0)\n',
     '        _tls_store_i64(global_addr("pcc_tls_thread_id_py"), 0)\n', 1),
    # It is asked for its number after it gave that up, and so is not known.
    (KERNEL, '        _one_runs_end()\n        _tls_store_i64(global_addr("pcc_tls_thread_id_py"), 0)\n',
     '        _tls_store_i64(global_addr("pcc_tls_thread_id_py"), 0)\n        _one_runs_end()\n', 1),
    # A thread lets another one run inside a transaction.
    (KERNEL, "    ) != 0 or _one_runs_holding() != 0:\n        return 0\n", "    ) != 0:\n        return 0\n", 1),
    (KERNEL, "        or _one_runs_holding() != 0\n    ):\n", "    ):\n", 1),
    # A thread runs alone although another one runs, wants to run or holds the world.
    (KERNEL, '        != _world_i64(global_addr("pcc_live_thread_count_py")) - 1\n', '        > _world_i64(global_addr("pcc_live_thread_count_py")) - 1\n', 1),
    (KERNEL, '        or _world_i64(global_addr("pcc_one_runs_waiters_py")) != 0\n', "", 1),
    (KERNEL, '        or load_i32(global_addr("pcc_thread_world_stop_py"), 0) != 0\n        or _world', "        or _world", 1),
    # It begins inside a lock.
    (KERNEL, '        (load_i64(global_addr("pcc_tls_thread_state_py"), 0) & 281474993487871) != 0\n        or _tls', "        _tls", 1),
    # The words change in the wrong order, or another place writes them.
    (KERNEL, '    store_i32(global_addr("pcc_counts_alone"), 0, 0)\n    store_i32(global_addr("pcc_one_runs"), 0, 0)\n',
     '    store_i32(global_addr("pcc_one_runs"), 0, 0)\n    store_i32(global_addr("pcc_counts_alone"), 0, 0)\n', 1),
    ("freestanding_darwin_posix.py", '    store_i32(global_addr("pcc_one_runs"), 0, 0)\n', "", 1),
    ("freestanding_linux_threads.py", '    store_i32(global_addr("pcc_one_runs"), 0, 0)\n', '    store_i32(global_addr("pcc_one_runs"), 0, 1)\n', 1),
])
def test_another_kernel_does_not_check(tmp_path, name, old, new, times):
    source = extract_one_runs.translate(runtime_with(tmp_path, name, old, new, times))
    with pytest.raises(CheckError):
        checked_with(source)
