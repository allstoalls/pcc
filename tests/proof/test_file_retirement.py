"""A file that nothing refers to is closed once: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_file_retirement, file_retirement_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(file_retirement_source.__file__).parent
FILE, LAYERS, FINALIZER, DEALLOC = "py_file.py", "py_file_layers.py", "py_dunder.py", "py_obj_dealloc.py"
COLLECTOR = "freestanding_gc_cycle_collector.py"

#: The theorems as they are to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.file_retirement import (
    File, Exceptions, Layer, after, answer, closed_once, done, end_in, freeing_closes_nothing, held, orderly, the_collector_closes_it,
    the_error_is_reported, the_exception_stays,
)
from pcc.proof.file_retirement_source import (
    Dealloc, Dispatch, Finalize, Free, FreeTexts, ReleaseDict, ReleaseLinked, ReleaseLower, collector_asks, dealloc, dispatch, dispose, finalize,
    finalize_round, pending,
)
from pcc.proof.lists import length
from pcc.proof.prelude import And, Both, Eq, Just, Maybe, Nothing, Refl
from pcc.proof.runtime import Bool, Nat


def a_text_file_its_buffer_and_the_raw_one() -> list[Layer]:
    return [File(False, False, True), File(False, False, True), File(False, False, True)]


def the_raw_one_first() -> Eq[end_in(a_text_file_its_buffer_and_the_raw_one(), [2, 0, 1]), Both(
        [File(True, True, False), File(False, True, False), File(True, True, False)], 1)]:
    return Refl()


def the_text_file_first() -> Eq[end_in(a_text_file_its_buffer_and_the_raw_one(), [0, 1, 2]), Both(
        [File(True, True, False), File(False, True, False), File(False, True, False)], 1)]:
    return Refl()


def the_program_closed_it() -> Eq[end_in([File(False, True, False), File(False, True, False)], [1, 0, 1]).right, 0]:
    return Refl()


def one_for_any_chain(files: list[Layer], first: Nat, more: list[Nat], inside: Eq[first < length(files), True], tidy: Eq[orderly(files), True]) -> Eq[
        end_in(files, [first, *more]).right, held(files)]:
    return closed_once(files, first, more, inside, tidy)


def nothing_left(ended: Bool, detached: Bool, closed: Bool, settled: Eq[answer(collector_asks(ended, detached, closed)), False]) -> Eq[
        done(dealloc(ended, detached, closed)), [FreeTexts(), ReleaseLower(), ReleaseDict(), ReleaseLinked(), Free()]]:
    return freeing_closes_nothing(ended, detached, closed, settled)


def from_the_batch_to_the_file() -> And[Eq[done(finalize_round()), [Dispatch()]], And[Eq[done(dispatch()), [Finalize()]], Eq[done(dispose()), [Dealloc()]]]]:
    return the_collector_closes_it()


def an_error_of_the_close(before: Maybe[Nat]) -> Eq[
        after(done(finalize(False, False, False)), before, Nothing(), Nothing(), Just(9)), Exceptions(before, Nothing(), Just(9))]:
    return the_error_is_reported(before, Just(9))


def no_close_no_change(ended: Bool, detached: Bool, closed: Bool, before: Maybe[Nat], raised: Maybe[Nat], settled: Eq[
        answer(pending(ended, detached, closed)), False]) -> Eq[
        after(done(finalize(ended, detached, closed)), before, Nothing(), Nothing(), raised), Exceptions(before, Nothing(), Nothing())]:
    return the_exception_stays(ended, detached, closed, before, raised, settled)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "file_retirement_source.py").read_text("utf-8") == extract_file_retirement.translate(), (
        "run python -m pcc.proof.extract_file_retirement > pcc/proof/file_retirement_source.py and repair the proof"
    )


def test_the_theorems_say_that_a_stream_is_closed_once():
    Session()._check_source("<claim>", "claim", CLAIM)


# What the translation would be of a runtime that makes a mistake.
@pytest.mark.parametrize(("old", "new"), [
    pytest.param("[CloseLower()]))) if lower", "[CloseStream()]))) if lower",
                 id="every-layer-closes-the-stream"),
    pytest.param("[CloseLower()]))) if lower", "[]))) if lower",
                 id="the-file-below-stays-open"),
    pytest.param("Both(True, append([Shut()], append([DropStream()] if lower else [DropStream()] if stream else [], [Flush(), CloseStream()]))) if stream", "Both(True, append([], append([DropStream()] if lower else [DropStream()] if stream else [], [Flush(), CloseStream()]))) if stream", id="not-marked-closed"),
    pytest.param("[Flush(), CloseStream()]", "[Flush()]", id="the-stream-stays-open"),
    pytest.param("[Mark(), Swap(), Close(), Report(), Swap()]", "[Mark(), Close(), Report()]", id="the-exception-is-lost"),
    pytest.param("[Mark(), Swap(), Close(), Report(), Swap()]", "[Mark(), Swap(), Close(), Swap()]", id="the-error-is-not-reported"),
    pytest.param("return Both(True, append([] if finalized else ", "return Both(True, append([Finalize()] if finalized else ",
                 id="freeing-closes-again"),
    pytest.param("    return Both(True, [Dispatch()])", "    return Both(True, [])", id="the-collector-skips-files"),
    pytest.param("    return Both(closed, stream)", "    return Both(False, stream)", id="a-layer-of-a-closed-file-is-open"),
])
def test_another_runtime_is_not_proved(old, new):
    source = (PROOF / "file_retirement_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<file_retirement_source>", "pcc.proof.file_retirement_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "file_retirement.py"), "pcc.proof.file_retirement", (PROOF / "file_retirement.py").read_text("utf-8"))


@pytest.mark.parametrize(("name", "old", "new"), [
    (FILE, "    _file_close(file, _FILE_GC_CLOSE)\n    py_err_report", "    _file_close(file, 0)\n    py_err_report"),
    (FILE, "        store_ptr(file, 16, null())\n    pcc_py_gc_minor_graph_unlock()\n", "        pass\n    pcc_py_gc_minor_graph_unlock()\n"),
    (FILE, "PY_FLAG_FINALIZED, \"acq_rel\")\n", "PY_FLAG_IMMORTAL, \"acq_rel\")\n"),
    (FILE, "    py_gc_track(out)\n    if descriptor_mode != 0:\n", "    if descriptor_mode != 0:\n"),
    (FILE, "    store_ptr(out, 16, fp)\n    store_i32(out, 28, binary)\n", "    py_gc_track(out)\n    store_ptr(out, 16, fp)\n    store_i32(out, 28, binary)\n"),
    (LAYERS, "    if standard == 0:\n        py_gc_track(out)\n", "    py_gc_track(out)\n"),
    (LAYERS, "    store_i32(out, _CLOSED, 1)\n", ""),
    (LAYERS, "_DETACHED = 1048576\n", "_DETACHED = 2097152\n"),
    (FINALIZER, "        py_file_finalize(o)\n        return\n", "        return\n"),
    (FINALIZER, "        return py_file_finalize_pending(o)\n", "        return 0\n"),
    (DEALLOC, "    if py_file_finalize_pending(o) != 0:\n", "    if True:\n"),
    (DEALLOC, "        pcc_refcount_incref(o)\n", ""),
    (COLLECTOR, '                    or tag == abi_constant("object.type.file")\n', ""),
    (COLLECTOR, '    elif tag == abi_constant("object.type.file"):\n        py_dealloc_file(obj)\n', ""),
])
def test_a_changed_runtime_reads_otherwise_or_is_refused(tmp_path, name, old, new):
    for file in (*extract_file_retirement.CONSTANTS, FINALIZER, DEALLOC, COLLECTOR):
        shutil.copy(Path(RUNTIME) / file, tmp_path / file)
    text = (tmp_path / name).read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / name).write_text(text.replace(old, new), "utf-8")
    try:
        translated = extract_file_retirement.translate(tmp_path)
    except Unsupported:
        return
    assert translated != (PROOF / "file_retirement_source.py").read_text("utf-8")


def test_the_other_checker_agrees(tmp_path):
    certificate = tmp_path / "file_retirement.cert"
    subprocess.run([sys.executable, "-m", "pcc.proof", "export", str(certificate), "pcc/proof/file_retirement.py"], check=True)
    subprocess.run([sys.executable, "-m", "pcc.proof.recheck", str(certificate)], check=True)
