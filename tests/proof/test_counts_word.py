"""The one word that the short ways ask first says all that it stands for: the runtime against the proof."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from pcc.proof import counts_word_source, extract_counts_word
from pcc.proof.session import CheckError, Session

PROOF = Path(counts_word_source.__file__).parent
RUNTIME = Path(extract_counts_word.RUNTIME)
DEBUG, LOG = extract_counts_word.PUBLISH[0], "py_runtime_log.py"


def runtime_with(folder, name, old, new):
    text = (RUNTIME / name).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    for other in os.listdir(RUNTIME):
        if other.endswith(".py") and other != name:
            (folder / other).symlink_to(RUNTIME / other)
    (folder / name).write_text(text.replace(old, new), "utf-8")
    return str(folder)


def checked_with(source):
    session = Session()
    session._check_source("<counts_word_source>", "pcc.proof.counts_word_source", source)
    session._check_source(str(PROOF / "counts_word.py"), "pcc.proof.counts_word", (PROOF / "counts_word.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "counts_word_source.py").read_text("utf-8") == extract_counts_word.translate(), (
        "run python -m pcc.proof.extract_counts_word > pcc/proof/counts_word_source.py and repair the proof"
    )


#: The theorem as it is to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.counts_word import Alone, Check, Collector, Entry, Hush, Log, Move, More, Off, all_four, begun, run, word_means
from pcc.proof.prelude import And, Both, Eq, Refl


def the_word(moves: list[Move], one: Eq[run(begun(), moves).word, True]) -> Eq[all_four(run(begun(), moves)), True]:
    return word_means(moves, one)


def it_is_said() -> And[
    Eq[run(begun(), [Entry(), Hush(), Check(True), Log(True), Collector(True)]).word, True],
    And[
        And[
            Eq[run(begun(), [Entry(), Hush(), Check(True), Log(True), Collector(True), Off(), More(), Check(True)]).word, False],
            Eq[run(begun(), [Entry(), Hush(), Check(True), Collector(True), Log(False)]).word, False],
        ],
        And[
            Eq[run(begun(), [Hush(), Check(True), Log(True), Collector(True), Alone()]).word, True],
            Eq[run(begun(), [Hush(), Check(True), Log(True), Collector(True)]).word, False],
        ],
    ],
]:
    return Both(Refl(), Both(Both(Refl(), Refl()), Both(Refl(), Refl())))
'''


def test_the_theorem_says_that_all_four_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("name", "old", "new"), [
    # A thread starts while the word is 1.
    ("freestanding_linux_threads.py", '    store_i32(global_addr("pcc_counts_alone"), 0, 0)\n', ""),
    ("freestanding_darwin_posix.py", '    store_i32(global_addr("pcc_counts_alone"), 0, 0)\n', ""),
    # Foreign code gets in while the word is 1, or for a moment after the other word has changed.
    ("py_extension_loader_runtime.py", '        store_i32(global_addr("pcc_counts_alone"), 0, 0)\n', ""),
    ("freestanding_process_threads.py", '    store_i32(global_addr("pcc_counts_alone"), 0, 0)\n    store_i32(global_addr("pcc_one_runs"), 0, 0)\n    store_i32(global_addr("pcc_sole_thread"), 0, -1)\n',
     '    store_i32(global_addr("pcc_one_runs"), 0, 0)\n    store_i32(global_addr("pcc_sole_thread"), 0, -1)\n    store_i32(global_addr("pcc_counts_alone"), 0, 0)\n'),
    # Main says that there is one thread, and the word is not published.
    ("freestanding_runtime_debug.py", "        publish_counts_alone()\n", ""),
    # A log that is on makes no difference to the word.
    (DEBUG, '            and load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0\n            and load_i32(global_addr("pcc_debug',
     '            and load_i32(global_addr("pcc_debug'),
    # Something runs between a setting and the word.
    (LOG, "        _publish_store_root_plain()\n        pcc_publish_counts_alone()\n", "        _publish_store_root_plain()\n        thread_safepoint()\n        pcc_publish_counts_alone()\n"),
    (LOG, "        _publish_store_root_plain()\n        pcc_publish_counts_alone()\n", "        _publish_store_root_plain()\n"),
    (DEBUG, "    publish_counts_alone()\n    return value\n", "    return value\n"),
    # Another place writes the word.
    ("freestanding_process_threads.py", 'define_global_i32("pcc_counts_alone", 0)', 'define_global_i32("pcc_counts_alone", 1)'),
    ("py_obj.py", '    return load_i32(global_addr("pcc_counts_alone"), 0)\n', '    store_i32(global_addr("pcc_counts_alone"), 0, 1)\n    return 1\n'),
])
def test_another_runtime_does_not_check(tmp_path, name, old, new):
    folder = runtime_with(tmp_path, name, old, new)
    with pytest.raises((CheckError, extract_counts_word.Unsupported)):
        checked_with(extract_counts_word.translate(folder))
