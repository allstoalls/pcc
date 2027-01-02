"""Atomic operations without their lock while the process has one thread: the runtime against the proof."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from pcc.proof import extract_sole_thread, sole_thread_source
from pcc.proof.session import CheckError, Session

RUNTIME = Path(extract_sole_thread.RUNTIME)
PROOF = Path(sole_thread_source.__file__).parent


def runtime_with(folder, name, old, new):
    """The runtime's files, with one change."""
    for path in RUNTIME.glob("*.py"):
        if path.name != name:
            (folder / path.name).symlink_to(path)
    text = (RUNTIME / name).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (folder / name).write_text(text.replace(old, new), "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "sole_thread_source.py").read_text("utf-8") == extract_sole_thread.translate(), (
        "run python -m pcc.proof.extract_sole_thread > pcc/proof/sole_thread_source.py and repair the proof"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat
from pcc.proof.sole_thread import Process, Run, State, undisturbed


def start(cell: Nat) -> Process:
    return State(1, True, lambda _: False, lambda _: False, lambda _: False, lambda _: 0, cell)


def no_update_is_lost(cell: Nat, v: Process, run: Run[start(cell), v], t: Nat, runs: Eq[v.plain(t), True], has: Eq[v.loaded(t), True]) -> Eq[
    v.read(t), v.cell
]:
    return undisturbed(cell, v, run, t, runs, has)
'''


def test_the_theorems_say_that_no_update_is_lost():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize("name, old, new, fact", [
    ("freestanding_c_linux_start.py", 'store_i32(global_addr("pcc_sole_thread"), 0, 1)\n    store_i32(global_addr("pcc_one_runs"), 0, 1)\n    argc: i64 = load_i64(initial_stack, 0)\n',
     'argc: i64 = load_i64(initial_stack, 0)\n    store_i32(global_addr("pcc_sole_thread"), 0, 1)\n    store_i32(global_addr("pcc_one_runs"), 0, 1)\n', "entry_says_one_before_all"),
    ("freestanding_linux_threads.py", '    store_i32(global_addr("pcc_sole_thread"), 0, -1)\n', "", "start_says_more_first"),
    ("freestanding_linux_static_loader.py", '_same(name, cstr("libpthread.so.0"))', '_same(name, cstr("libpthread.so.0")) or _same(name, cstr("libgo.so"))',
     "foreign_code_starts_them_there"),
    ("freestanding_linux_static_loader.py", 'if not _is_c_library(int_to_ptr(base + strings + value)):', 'if value == 0:', "foreign_code_starts_them_there"),
    ("freestanding_process_threads.py", 'define_global_i32("pcc_sole_thread", 0)', 'define_global_i32("pcc_sole_thread", 1)', "nobody_else_writes"),
    ("freestanding_c_linux_start.py", "return c_main(argc, argv, envp)",
     'store_i32(global_addr("pcc_sole_thread"), 0, 1)\n    return c_main(argc, argv, envp)',
     "nobody_else_writes"),
    ("freestanding_process_threads.py", 'define_global_i32("pcc_sole_thread", 0)', "", "nobody_else_writes"),
    ("py_gc_backend.py", "__pcc_runtime_port__ = True\n", '__pcc_runtime_port__ = True\n\n\ndef again():\n    store_i32(global_addr("pcc_sole_thread"), 0, 1)\n',
     "nobody_else_writes"),
    ("py_gc_backend.py", "__pcc_runtime_port__ = True\n", '__pcc_runtime_port__ = True\n\n\ndef where():\n    return global_addr("pcc_sole_thread")\n',
     "nobody_else_writes"),
])
def test_a_runtime_that_breaks_the_rules_is_not_modelled(tmp_path, name, old, new, fact):
    text = extract_sole_thread.translate(runtime_with(tmp_path, name, old, new))
    body = text.split(f"def {fact}() -> Bool:")[1].split("def ")[0]
    assert body.rstrip().endswith("return False")


@pytest.mark.parametrize("old, new", [("pthread_create", "pthread_create clone"), ("pthread_create", ""), ("usleep", "usleep syscall")])
def test_a_library_that_gets_another_way_to_a_thread_is_not_modelled(tmp_path, old, new):
    text = Path(extract_sole_thread.PUBLISHED).read_text("utf-8")
    assert re.search(rf"\b{old}\b", text)
    names = tmp_path / "names.py"
    names.write_text(re.sub(rf"\b{old}\b", new, text, count=1), "utf-8")
    facts = extract_sole_thread.translate(published=names)
    body = facts.split("def foreign_code_starts_them_there() -> Bool:")[1].split("def ")[0]
    assert body.rstrip().endswith("return False")


def test_a_false_fact_does_not_check():
    with pytest.raises(CheckError):
        Session()._check_source("<wrong>", "wrong", '''
from pcc.proof.prelude import Eq, Refl
from pcc.proof.sole_thread_source import nobody_else_writes


def wrong() -> Eq[nobody_else_writes(), False]:
    return Refl()
''')
