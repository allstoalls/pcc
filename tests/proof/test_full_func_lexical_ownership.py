"""Exact source premises and benign proof controls for ordinary FUNC ownership."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

PROOF = Path(__file__).resolve().parents[2] / "pcc" / "proof"
LEAF = "full_func_lexical_ownership"


def definition(module, name):
    nodes = [n for n in ast.parse((PROOF / (module + ".py")).read_text()).body
             if isinstance(n, ast.FunctionDef) and n.name == name]
    assert len(nodes) == 1
    return nodes[0]


def only_call(node, name):
    calls = [n for n in ast.walk(node) if isinstance(n, ast.Call)
             and isinstance(n.func, ast.Name) and n.func.id == name]
    assert len(calls) == 1 and not calls[0].keywords
    return calls[0]


def test_original_owned_inputs_without_any_poststate_premise():
    old = definition("func_lexical_return", "actual_supplied_lexical_owned")
    new = definition(LEAF, "actual_full_supplied_lexical_owned")
    assert len(old.args.args) == 33
    assert ast.dump(new.args, include_attributes=False) == ast.dump(old.args, include_attributes=False)
    names = [a.arg for a in old.args.args]
    assert [a.id for a in only_call(new, old.name).args] == names


def test_same_projected_inputs_for_full_source_refinement():
    full = definition("full_func_lexical_prefix", "actual_full_lexical_pair")
    new = definition(LEAF, "actual_full_supplied_lexical_owned")
    # The physical proof's count is exactly the original heap's tuple
    # count. Every other source input, including words/plan, is the same.
    arguments = [a.arg for a in full.args.args]
    assert len(arguments) == 27 and arguments.count("count") == 1
    expected = [ast.parse("heap.counts(tuple_)" if n == "count" else n, mode="eval").body
                for n in arguments]
    assert [ast.dump(a, include_attributes=False) for a in only_call(new, full.name).args] == [
        ast.dump(a, include_attributes=False) for a in expected]


@pytest.mark.parametrize("name,old,new", [
    ("projected_posts_agree",
     "pair.projected.reached.post,prior.owned.fields.source.reached.post]:",
     "pair.full.reached.post,prior.owned.fields.source.reached.post]:"),
    ("full_count_word",
     "cell(full,At(subject,0),0),Count(nonneg(model.counts(subject)))]:",
     "cell(full,At(subject,0),0),Count(nonneg(model.owners(subject)))]:"),
    ("caller_owners_unchanged", ".owners(tuple_),heap.owners(tuple_)]:",
     ".owners(tuple_),heap.owners(tuple_)+1]:"),
    ("full_capture_edge", "Eq[cell(cut.pair.full.reached.post,At(n.next,64),0),Link(At(tuple_,0))],",
     "Eq[cell(cut.pair.full.reached.post,At(n.next,64),0),Link(Null())],"),
])
def test_false_ownership_theorem_is_rejected(tmp_path, name, old, new):
    # Only a formal proposition is changed. The production runtime is
    # never changed or executed. The unchanged checker must reject the
    # particular altered theorem, not a timeout or an import failure.
    source = (PROOF / (LEAF + ".py")).read_text()
    node = definition(LEAF, name)
    lines = source.splitlines(keepends=True)
    text = "".join(lines[node.lineno - 1:node.end_lineno])
    assert text.count(old) == 1
    changed = tmp_path / "false_ownership.py"
    changed.write_text("".join(lines[:node.lineno - 1]) + text.replace(old, new)
                       + "".join(lines[node.end_lineno:]))
    checker = """import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<false ordinary ownership theorem>', 'pcc.proof.full_func_lexical_ownership', Path(sys.argv[1]).read_text())
except CheckError as error:
    assert error.path == '<false ordinary ownership theorem>'
    assert int(sys.argv[2]) <= error.line <= int(sys.argv[3])
    print('rejected the designated ownership theorem')
else:
    raise AssertionError('false ordinary ownership theorem accepted')
"""
    result = subprocess.run([sys.executable, "-c", checker, str(changed), str(node.lineno), str(node.end_lineno)],
                            cwd=PROOF.parents[1], capture_output=True, text=True, timeout=600)
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "rejected the designated ownership theorem\n", ""), (result.returncode, result.stdout, result.stderr)
