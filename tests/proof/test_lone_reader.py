"""A thread that is alone reads and counts a field without its owner's lock: the runtime against the proof."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from pcc.proof import extract_lone_reader, lone_reader_source
from pcc.proof.session import CheckError, Session

RUNTIME = Path(extract_lone_reader.RUNTIME)
PROOF = Path(lone_reader_source.__file__).parent
SOURCE = extract_lone_reader.SOURCE


def runtime_with(folder, old, new, function="pcc_gc_retain_alone"):
    for path in RUNTIME.glob("*.py"):
        if path.name != SOURCE:
            (folder / path.name).symlink_to(path)
    text = (RUNTIME / SOURCE).read_text("utf-8")
    start = text.index(f"def {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    (folder / SOURCE).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "lone_reader_source.py").read_text("utf-8") == extract_lone_reader.translate(), (
        "run python -m pcc.proof.extract_lone_reader > pcc/proof/lone_reader_source.py and repair the proof"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.lone_reader import nobody_else, one_thread_until_then, same_count
from pcc.proof.lone_reader_source import alone, prepared
from pcc.proof.prelude import And, Both, Eq
from pcc.proof.runtime import Bool, Nat
from pcc.proof.sole_thread import Process, Run, State


def start(cell: Nat) -> Process:
    return State(1, True, lambda _: False, lambda _: False, lambda _: False, lambda _: 0, cell)


def answers(p: And[Bool, Bool]) -> Bool:
    match p:
        case Both(a, _):
            return a


def counts(p: And[Bool, Bool]) -> Bool:
    match p:
        case Both(_, b):
            return b


def one(cell: Nat, s: Process, v: Process, before: Run[start(cell), s], run: Run[s, v], yes: Eq[v.alone, True]) -> Eq[s.threads, 1]:
    return one_thread_until_then(cell, s, v, before, run, yes)


def other(cell: Nat, v: Process, run: Run[start(cell), v], t: Nat, u: Nat, runs: Eq[v.plain(t), True], exists: Eq[u < v.threads, True]) -> Eq[u, t]:
    return nobody_else(cell, v, run, t, u, runs, exists)


def same(tag: Nat, immortal: Bool, freed: Bool, foreign: Bool, untracked: Bool, unknown: Bool, yes: Eq[
    answers(alone(tag, immortal, freed, foreign, untracked, unknown)), True
]) -> Eq[counts(prepared(tag, immortal, freed, foreign, untracked, unknown)), counts(alone(tag, immortal, freed, foreign, untracked, unknown))]:
    return same_count(tag, immortal, freed, foreign, untracked, unknown, yes)
'''


def test_the_theorems_say_that_both_count_the_same():
    Session()._check_source("<claims>", "claims", CLAIMS)


def checked_with(source):
    """The proof about another runtime."""
    proof = (PROOF / "lone_reader.py").read_text("utf-8")
    line = "from pcc.proof.lone_reader_source import alone, not_admitted, prepared, refused, unknown_task\n"
    assert proof.count(line) == 1
    functions = source.split("from pcc.proof.runtime import Bool, Nat\n")[1]
    split = proof.index("# -- one thread, and no other step between")
    text = proof[:split].replace(line, "") + functions.lstrip("\n") + "\n\n" + proof[split:]
    Session()._check_source("<changed>", "changed", text)


def test_the_unchanged_source_passes_the_same_way():
    checked_with(extract_lone_reader.translate())


@pytest.mark.parametrize("old, new", [
    ("tag < PY_TYPE_CONTINUATION", "tag < PY_TYPE_VIRTUAL_THREAD"),  # a continuation is asked for first
    ("tag < PY_TYPE_CEXT_TAG_BASE", "tag <= PY_TYPE_CEXT_TAG_BASE"),
    ("    if count < 0:\n        return 0\n", ""),
    ("    store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)\n    return 1", "    return 1"),
])
def test_a_wrong_source_has_no_proof(tmp_path, old, new):
    source = extract_lone_reader.translate(runtime_with(tmp_path, old, new))
    with pytest.raises(CheckError):
        checked_with(source)


@pytest.mark.parametrize("old, new", [
    ("pcc_gc_counts_alone() == 0", "_gc0_owner_fast_path() == 0"),
    ("if count < 0:\n        return 0", "if count < 0:\n        return 2"),
    ("if count < 0:\n        return 0", "if count < 0:\n        return callback()"),
    ("    count: int =", "    backend = pcc_gc_backend()\n    count: int ="),
    ("    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)\n", "    tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)\n    pcc_thread_safepoint()\n"),
])
def test_an_unknown_statement_is_refused(tmp_path, old, new):
    with pytest.raises(extract_lone_reader.Unsupported):
        extract_lone_reader.translate(runtime_with(tmp_path, old, new))


@pytest.mark.parametrize("function", ["_gc0_owner_fast_path", "pcc_gc_counts_alone", "pcc_gc_retain_alone"])
def test_only_a_docstring_can_precede_the_gate(tmp_path, function):
    source = (RUNTIME / SOURCE).read_text("utf-8")
    definition = next(item for item in ast.parse(source).body
                      if isinstance(item, ast.FunctionDef) and item.name == function)
    assert ast.get_docstring(definition)
    doc = ast.get_source_segment(source, definition.body[0])
    # A comment-only edit cannot change the proof input.
    assert extract_lone_reader.translate(runtime_with(tmp_path, doc, "# no docstring", function)) == (
        extract_lone_reader.translate()
    )
    other = tmp_path / "early"
    other.mkdir()
    with pytest.raises(extract_lone_reader.Unsupported, match=function):
        extract_lone_reader.translate(runtime_with(other, doc, "return 1", function))
