"""A young log means a thread ID: the runtime's source against the theorem."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from pcc.proof import admission_source, extract_admission
from pcc.proof.session import CheckError, Session

PROOF = Path(admission_source.__file__).parent


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "admission_source.py").read_text("utf-8") == extract_admission.translate(), (
        "run python -m pcc.proof.extract_admission > pcc/proof/admission_source.py and repair the proofs"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.admission import Calls, Reaches, Words, identity_of, log_of, log_means_identity, same_answer
from pcc.proof.admission_source import refused, thread_exit
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn


def always(born: Words, exiting: Words, t: Words, nothing: Eq[log_of(born), False], life: Calls[born, exiting], run: Reaches[
    thread_exit(), exiting, t
]) -> Fn[Eq[log_of(t), True], Eq[identity_of(t), True]]:
    return log_means_identity(born, exiting, t, nothing, life, run)


def the_old_answer(t: Words, means: Fn[Eq[log_of(t), True], Eq[identity_of(t), True]]) -> Eq[
    refused(log_of(t), identity_of(t)), not identity_of(t)
]:
    return same_answer(t, means)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


KERNEL, BACKEND, TRACKING = "freestanding_thread_kernel_pthread.py", "py_gc_backend.py", "freestanding_gc_tracking.py"
CLEANUP = "    pcc_gc_thread_unregister_buffers()\n    pcc_allocator_thread_cache_drain()\n"
#: Exits that would leave a thread with a log and no ID.
WRONG_EXITS = {
    "objects are dropped after the log": (KERNEL, CLEANUP, CLEANUP + "    py_clear_exception()\n"),
    "the ID goes first": (
        KERNEL, CLEANUP, '    _tls_store_i64(global_addr("pcc_tls_thread_id_py"), 0)\n' + CLEANUP,
    ),
}
#: Edits that the translator refuses, with a word of its reason.
REFUSED = {
    "the log is kept": (
        TRACKING, '    global_store_ptr("pcc_tls_young_log_chunk", null())\n    store_i32(global_addr("pcc_tls_young_log_unbuffered"), 0, 0)\n',
        '    store_i32(global_addr("pcc_tls_young_log_unbuffered"), 0, 0)\n', "written by",
    ),
    "the log is sometimes kept": (
        TRACKING, '    global_store_ptr("pcc_tls_young_log_chunk", null())\n    store_i32(global_addr("pcc_tls_young_log_unbuffered"), 0, 0)\n',
        '    if ptr_is_null(chunk) != 0:\n        global_store_ptr("pcc_tls_young_log_chunk", null())\n', "keep the young log",
    ),
    "another function writes the ID": (
        KERNEL, "def _world_init()", 'def _forget() -> None:\n    _tls_store_i64(global_addr("pcc_tls_thread_id_py"), 0)\n\n\ndef _world_init()',
        "written by",
    ),
    "a guard asks something else": (
        TRACKING, 'global_load_ptr("pcc_tls_young_log_chunk")) != 0 and pcc_current_thread_id() == 0:\n        pcc_platform_abort()\n        return\n    if _flag_only',
        'global_load_ptr("pcc_tls_young_log_chunk")) == 0 and pcc_current_thread_id() == 0:\n        pcc_platform_abort()\n        return\n    if _flag_only',
        "admits a thread in another way",
    ),
}


@pytest.fixture
def runtime(tmp_path):
    for path in Path(extract_admission.RUNTIME).glob("*.py"):
        shutil.copyfile(path, tmp_path / path.name)
    return tmp_path


def change(folder, name, old, new):
    text = (folder / name).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (folder / name).write_text(text.replace(old, new), "utf-8")


def proved_against(folder, name):
    session = Session()
    session._check_source("<mutant>", f"{name}_source", extract_admission.translate(str(folder)))
    session._check_source("<theorem>", name, (PROOF / "admission.py").read_text("utf-8").replace("pcc.proof.admission_source", f"{name}_source"))


@pytest.mark.parametrize("name", WRONG_EXITS)
def test_a_wrong_exit_has_no_proof(name, runtime):
    change(runtime, *WRONG_EXITS[name])
    with pytest.raises(CheckError, match="<theorem>"):
        proved_against(runtime, "wrong_admission")


def test_the_unchanged_source_passes_the_same_way(runtime):
    proved_against(runtime, "same_admission")


@pytest.mark.parametrize("name", REFUSED)
def test_the_translator_refuses_what_it_does_not_know(name, runtime):
    file, old, new, reason = REFUSED[name]
    change(runtime, file, old, new)
    with pytest.raises(ValueError, match=reason):
        extract_admission.translate(str(runtime))
