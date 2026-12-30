"""Exact source identity and benign formal controls for the full lexical cut."""

from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_full_func_lexical_prefix as extract

PROOF = Path(extract.__file__).parent


def definition(path, name):
    return next(n for n in ast.parse(path.read_text()).body
                if isinstance(n, ast.FunctionDef) and n.name == name)


def test_actual_full_lexical_projection():
    assert (PROOF / "full_func_lexical_prefix_source.py").read_text() == extract.translate()


def test_only_checked_allocator_substitution():
    prior = definition(extract.LEXICAL_SOURCE, "actual_lexical_prefix")
    full = definition(PROOF / "full_func_lexical_prefix_source.py", "actual_full_lexical_prefix")
    calls = [n for n in ast.walk(full) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == "ordinary_full_func_alloc"]
    assert len(calls) == 1
    calls[0].func.id = "ordinary_func_alloc"
    full.name = prior.name
    assert ast.dump(full, include_attributes=False) == ast.dump(prior, include_attributes=False)


def test_exact_neutral_source_binders():
    original = definition(PROOF / "func_capture_reached_source.py", "actual_source_reached")
    full = definition(PROOF / "full_func_lexical_prefix.py", "actual_full_lexical_pair")
    assert len(original.args.args) == 27
    assert ast.dump(full.args, include_attributes=False) == ast.dump(original.args, include_attributes=False)


@pytest.mark.parametrize("path,keyword,reason", [
    (extract.LEXICAL_SOURCE, "lexical_source", "exact existing actual lexical projection"),
    (extract.FULL_SOURCE, "full_source", "exact existing numeric allocation projection"),
])
def test_harmless_source_identity_boundary(tmp_path, path, keyword, reason):
    # Equivalent whitespace-only change in a private generated proof source;
    # no actual runtime source is changed or executed.
    changed = tmp_path / "equivalent.py"
    changed.write_text(path.read_text() + "\n")
    with pytest.raises(ValueError, match=reason):
        extract.translate(**{keyword: changed})


@pytest.mark.parametrize("name,old,new", [
    ("reached_full_word", "Count(nonneg(0))]:", "Count(nonneg(1))]:"),
    ("reached_projected_word", "State(disabled())]:", "Count(nonneg(0))]:"),
    ("full_lexical_execution", "actual_full_lexical_prefix(w,h,m,entry,At(tuple_,0),name),",
     "actual_lexical_prefix(w,h,m,entry,At(tuple_,0),name),"),
    ("full_slot64_zero", "Zero()]:", "Link(Null())]:"),
])
def test_false_lexical_theorem_rejected(tmp_path, name, old, new):
    # Change only the designated formal proposition; never execute a
    # runtime variant. The unchanged checker must reject on that theorem.
    path = PROOF / "full_func_lexical_prefix.py"
    source = path.read_text()
    node = definition(path, name)
    lines = source.splitlines(keepends=True)
    text = "".join(lines[node.lineno - 1:node.end_lineno])
    assert text.count(old) == 1
    changed = tmp_path / "false_prefix.py"
    changed.write_text("".join(lines[:node.lineno - 1]) + text.replace(old, new) +
                       "".join(lines[node.end_lineno:]))
    checker = """import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<false ordinary full lexical theorem>', 'pcc.proof.full_func_lexical_prefix',Path(sys.argv[1]).read_text())
except CheckError as error:
    assert error.path=='<false ordinary full lexical theorem>'
    assert int(sys.argv[2])<=error.line<=int(sys.argv[3])
    print('rejected the changed theorem')
else:
    raise AssertionError('false ordinary full lexical theorem accepted')
"""
    result = subprocess.run([sys.executable, "-c", checker, str(changed), str(node.lineno), str(node.end_lineno)],
                            cwd=PROOF.parents[1], capture_output=True, text=True, timeout=600)
    assert (result.returncode, result.stdout, result.stderr) == (0, "rejected the changed theorem\n", ""), (
        result.returncode, result.stdout, result.stderr)
