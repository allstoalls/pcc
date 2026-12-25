"""Stopping the world, locks and reference counts: the runtime's source against the protocol that is proved."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_orders, extract_world, order_source, world_source
from pcc.proof.session import CheckError, Session

RUNTIME = Path(extract_world.RUNTIME)
KERNEL = extract_world.SOURCE
TRACKING = "freestanding_gc_tracking.py"
OBJECTS = "py_obj.py"
PROOF = Path(world_source.__file__).parent


def runtime_with(folder, name, old, new, count=1):
    """The runtime's files, with one change."""
    for path in RUNTIME.glob("*.py"):
        if path.name != name:
            (folder / path.name).symlink_to(path)
    text = (RUNTIME / name).read_text("utf-8")
    assert text.count(old) == count, text.count(old)
    (folder / name).write_text(text.replace(old, new), "utf-8")
    return str(folder)


def test_the_translations_are_those_of_the_source():
    assert (PROOF / "world_source.py").read_text("utf-8") == extract_world.translate(), (
        "run python -m pcc.proof.extract_world > pcc/proof/world_source.py and repair the proofs"
    )
    assert (PROOF / "order_source.py").read_text("utf-8") == extract_orders.translate(), (
        "run python -m pcc.proof.extract_orders > pcc/proof/order_source.py and repair the proofs"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.orders import CountRun, Lock, LockRun, Shared, holder_sees, last_sees, new_lock, new_object
from pcc.proof.order_words import AcqRel
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, Pi
from pcc.proof.world_conforms import Follows, ask_follows, fork_follows, own_of, owns_it, runs_again, words_of
from pcc.proof.world_runs import Run, collector_sees, nobody, nobody_else, others_see, unseen
from pcc.proof.world_sight import Sight, held
from pcc.proof.world_source import ask, go_alone
from pcc.proof.world_stop import Fair, Running, World, acts


def alone(v: World, z: Sight, run: Run[nobody(), unseen(), v, z], h: Eq[held(v), True], t: Nat, no: Eq[t == v.owner, False]) -> Eq[
    acts(v.status(t)), False
]:
    return nobody_else(v, z, run, h, t, no)


def both_ways(v: World, z: Sight, run: Run[nobody(), unseen(), v, z], t: Nat, e: Nat) -> And[
    Pi[Eq[held(v), True], lambda _: Pi[Eq[z.by(t)(e), True], lambda _: Eq[z.knows(v.owner)(e), True]]],
    Pi[Eq[held(v), False], lambda _: Pi[Eq[acts(v.status(t)), True], lambda _: Pi[Eq[z.inside(e), True], lambda _: Eq[z.knows(t)(e), True]]]],
]:
    return Both(
        lambda h: lambda made: collector_sees(v, z, run, h, t, e, made),
        lambda h: lambda runs: lambda made: others_see(v, z, run, h, t, e, runs, made),
    )


def stops(barred: Bool, w: World, t: Nat, fair: Fair[w], here: Eq[w.status(t), Running()]) -> Follows[
    w, t, ask(barred, words_of(w), own_of(t, Running())), owns_it()
]:
    return ask_follows(barred, w, t, Running(), fair, here, Refl())


def forks(barred: Bool, w: World, t: Nat, stop: Eq[w.stop, True], here: Eq[w.status(t), Running()], mine: Eq[w.owner, t]) -> Follows[
    w, t, go_alone(barred, words_of(w), own_of(t, Running())), runs_again()
]:
    return fork_follows(barred, w, t, stop, here, mine)


def under_a_lock(v: Lock, run: LockRun[new_lock(), v], taken: Eq[v.taken, True], e: Nat, made: Eq[v.done(e), True]) -> Eq[
    v.knows(v.holder)(e), True
]:
    return holder_sees(v, run, taken, e, made)


def before_the_end(more: Nat, s: Shared, run: CountRun[new_object(more), s], t: Nat, known: Eq[t < s.threads, True], holds: Eq[
    1 <= s.refs(t), True
], last: Eq[s.count, 1], e: Nat, made: Eq[s.used(e), True]) -> Eq[s.knows(t)(e) or s.mail(e), True]:
    return last_sees(more, s, run, t, AcqRel(), known, holds, last, Refl(), e, made)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


PARK = """            _state_set_parked(1)
            _tls_store_i64(global_addr("pcc_tls_parked_epoch_py"), epoch)
"""
WORLD_MUTANTS = {
    "the owner starts one thread too early": (
        KERNEL, """        global_addr("pcc_live_thread_count_py")
    ) - 1:""", """        global_addr("pcc_live_thread_count_py")
    ) - 2:""", 1,
    ),
    "the last stop's arrivals are counted again": (
        KERNEL, """    _world_store_i64(global_addr("pcc_stop_epoch_py"), epoch)
    _world_store_i64(global_addr("pcc_parked_thread_count_py"), 0)
""", """    _world_store_i64(global_addr("pcc_stop_epoch_py"), epoch)
""", 1,
    ),
    "a stop keeps the epoch": (
        KERNEL, """epoch = _world_i64(global_addr("pcc_stop_epoch_py")) + 1""", """epoch = _world_i64(global_addr("pcc_stop_epoch_py"))""", 1,
    ),
    "a thread arrives twice": (
        KERNEL, """        if _state_parked() == 0 or _tls_i64(
            global_addr("pcc_tls_parked_epoch_py")
        ) != epoch:""", """        if _state_parked() == 0 or _tls_i64(
            global_addr("pcc_tls_parked_epoch_py")
        ) == epoch:""", 2,
    ),
    "a detached thread arrives too": (KERNEL, " or _in_blocking_region() != 0:", ":", 1),
    "a thread comes back into a stopped world": (
        KERNEL, """    ) != self_id:
        pthread_cond_wait(cond, lock)
    _thread_record_mark(0, null())""", """    ) == self_id:
        pthread_cond_wait(cond, lock)
    _thread_record_mark(0, null())""", 1,
    ),
    "a nested call is counted again": (KERNEL, "    if load_i64(record, 16) == 2:\n        pthread", "    if load_i64(record, 16) == 1:\n        pthread", 1),
    "a newcomer starts in a stopped world": (KERNEL, "    while thread_id == 0 and load_i32(", "    while thread_id != 0 and load_i32(", 1),
    "a newcomer is not counted": (
        KERNEL, """            _world_i64(global_addr("pcc_live_thread_count_py")) + 1,""", """            _world_i64(global_addr("pcc_live_thread_count_py")) + 0,""", 1,
    ),
    "a nested resume lets the world go": (KERNEL, "    if depth > 1:\n        _world_store", "    if depth > 2:\n        _world_store", 1),
    "a new process counts a thread that is not there": (
        KERNEL, """    _world_store_i64(global_addr("pcc_live_thread_count_py"), 1)
""", """    _world_store_i64(global_addr("pcc_live_thread_count_py"), 2)
""", 1,
    ),
    "a new process keeps the blocking calls": (
        KERNEL, """    _world_store_i64(global_addr("pcc_live_thread_count_py"), 1)
    _world_store_i64(global_addr("pcc_exited_thread_count_py"), 0)
""", """    _world_store_i64(global_addr("pcc_live_thread_count_py"), 1)
""", 1,
    ),
    "a new process begins in a stop": (
        KERNEL, """    atomic_store_i32(global_addr("pcc_thread_stop_requested"), 0, 0, "release")
    atomic_store_i32(global_addr("pcc_thread_world_stop_py"), 0, 0, "release")
    pthread_mutex_unlock(lock)
""", """    atomic_store_i32(global_addr("pcc_thread_stop_requested"), 0, 0, "release")
    pthread_mutex_unlock(lock)
""", 1,
    ),
    "someone else resumes": (
        KERNEL, """    if load_i32(global_addr("pcc_thread_world_stop_py"), 0) == 0 or _world_i64(
        global_addr("pcc_stop_owner_thread_id_py")
    ) != self_id:""", """    if load_i32(global_addr("pcc_thread_world_stop_py"), 0) == 0 or _world_i64(
        global_addr("pcc_stop_owner_thread_id_py")
    ) == self_id:""", 1,
    ),
}


@pytest.mark.parametrize("name", WORLD_MUTANTS)
def test_a_wrong_stop_has_no_proof(name, tmp_path):
    changed = extract_world.translate(runtime_with(tmp_path, *WORLD_MUTANTS[name]))
    assert changed != extract_world.translate()
    if name == "a detached thread arrives too":
        return  # the helper is read as one step, so the change shows in the generated file
    session = Session()
    session._check_source("<mutant>", "pcc.proof.world_source", changed)  # a reserved name
    with pytest.raises(CheckError):
        session.load("pcc.proof.world_conforms")


ORDER_MUTANTS = {
    "a shard is taken without acquire": (TRACKING, 'atomic_cas_i32(shard, _SHARD_LOCK, 0, 1, "acq_rel", "acquire")',
                                         'atomic_cas_i32(shard, _SHARD_LOCK, 0, 1, "release", "relaxed")', 1),
    "a shard is given up without release": (TRACKING, 'atomic_store_i32(_tracked_shard_address(index), _SHARD_LOCK, 0, "release")',
                                            'atomic_store_i32(_tracked_shard_address(index), _SHARD_LOCK, 0, "relaxed")', 1),
    "a count falls without release": (OBJECTS, 'o, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count - 1, "release", "relaxed"',
                                      'o, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count - 1, "relaxed", "relaxed"', 1),
    "the last count does not acquire": (KERNEL, 'atomic_rmw_i64("sub", slot, 0, 1, "acq_rel")', 'atomic_rmw_i64("sub", slot, 0, 1, "release")', 1),
}


@pytest.mark.parametrize("name", ORDER_MUTANTS)
def test_a_weaker_order_has_no_proof(name, tmp_path):
    changed = extract_orders.translate(runtime_with(tmp_path, *ORDER_MUTANTS[name]))
    session = Session()
    session._check_source("<mutant>", "pcc.proof.order_source", changed)
    with pytest.raises(CheckError):
        session.load("pcc.proof.orders")


@pytest.mark.parametrize(("name", "old", "new", "message"), [
    (OBJECTS, '            count: i64 = i64(atomic_load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, "relaxed"))\n            while count > 1:',
     '            atomic_rmw_i64("add", o, PYOBJECTHEADER_REFCOUNT_OFFSET, -1, "relaxed")\n            count: i64 = 0\n            while count > 1:',
     "py_decref"),
])
def test_an_unknown_change_of_a_count_is_refused(name, old, new, message, tmp_path):
    with pytest.raises(extract_orders.Unsupported, match=message):
        extract_orders.translate(runtime_with(tmp_path, name, old, new))


def test_an_unknown_statement_is_refused(tmp_path):
    with pytest.raises(extract_world.Unsupported, match="unknown"):
        extract_world.translate(runtime_with(tmp_path, KERNEL, PARK, "            unknown()\n" + PARK, 2))


def test_another_writer_is_refused(tmp_path):
    header = "def pcc_thread_registered() -> int:\n"
    store = '    _world_store_i64(global_addr("pcc_live_thread_count_py"), 0)\n'
    with pytest.raises(extract_world.Unsupported, match="pcc_thread_registered"):
        extract_world.translate(runtime_with(tmp_path, KERNEL, header, header + store))


def test_the_lists_are_not_empty():
    source = Path(order_source.__file__).read_text("utf-8")
    for site in ("_tracked_shard_lock", "pcc_container_lock", "pcc_thread_graph_lock_acquire_for", "py_decref", "pcc_refcount_decref"):
        assert f": {site}\n" in source
