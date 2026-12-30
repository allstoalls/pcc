"""Source correspondence and benign logical controls for the reached prefix."""
from __future__ import annotations

import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import (
    extract_fixed_func_alloc, extract_fixed_owner_slots, extract_func_capture,
    extract_root_handoff,
)

PROOF = Path(extract_func_capture.__file__).parent
# Keep the previously independently checked retaining-store module in the
# explicit source roster: it is now an import of the larger leaf.
MODULES = (
    "func_capture", "func_capture_prefix_model", "func_capture_neutral_adapter",
    "func_capture_reached_source", "func_capture_reached_ownership",
)


def test_exact_reached_prefix_source_projections():
    for stem, extractor in (
        ("fixed_func_alloc", extract_fixed_func_alloc),
        ("fixed_owner_slots", extract_fixed_owner_slots),
        ("root_handoff", extract_root_handoff),
        ("func_capture", extract_func_capture),
    ):
        assert (PROOF / (stem + "_source.py")).read_text() == extractor.translate(), stem


def declaration(module, name):
    return next(node for node in ast.parse((PROOF / (module + ".py")).read_text()).body
                if isinstance(node, ast.FunctionDef) and node.name == name)


def core(node):
    return ast.dump(node, include_attributes=False)


def test_reached_prefix_keeps_original_source_and_ownership_premises():
    neutral = declaration("func_capture_neutral_adapter", "allocation_then_capture_words")
    assert [p.arg for p in neutral.args.args] == [
        "w", "h", "m", "n", "entry", "tuple_", "name", "count",
        "entry_present", "gate_result", "room", "no_log", "frozen",
        "no_debug", "no_retired", "initialized", "selected", "atomic_on",
        "published", "fresh", "tag", "flags", "header", "positive", "fits",
        "words", "plan",
    ]
    for name in ("actual_source_reached", "actual_source_fields"):
        assert core(declaration("func_capture_reached_source", name).args) == core(neutral.args)
    ownership = declaration("func_capture_reached_ownership", "actual_prefix_ownership")
    old = {a.arg: a.annotation for a in neutral.args.args}
    actual = {a.arg: a.annotation for a in ownership.args.args}

    class OldCount(ast.NodeTransformer):
        def visit_Name(self, node):
            if node.id == "count":
                return ast.parse("heap.counts(tuple_)", mode="eval").body
            return node

    extras = {
        "heap": "Heap",
        "old_sound": "Sound[heap]",
        "old_tuple_live": "Eq[heap.live(tuple_),True]",
        "new": "Eq[heap.live(n.next),False]",
        "no_owner": "Eq[heap.owners(n.next),0]",
        "no_count": "Eq[heap.counts(n.next),0]",
        "caller_owned": "Eq[1<=heap.owners(tuple_),True]",
    }
    # In particular, neither an arbitrary reached memory nor observations
    # of the final source state are promoted to additional assumptions.
    assert list(actual) == (list(old)[:7] + ["heap"] + list(old)[8:25]
                            + list(extras)[1:] + list(old)[25:])
    for name, annotation in old.items():
        if name != "count":
            assert core(actual[name]) == core(OldCount().visit(annotation)), name
    for name, annotation in extras.items():
        assert core(actual[name]) == core(ast.parse(annotation, mode="eval").body), name


def test_changed_source_order_is_not_silently_admitted():
    # Syntax only: exchange two independent initial null store statements in
    # an AST copy, not a runtime edit or execution. The extractor must reject
    # changed source order even though these two particular stores commute.
    tree = ast.parse(extract_func_capture.FUNC.read_text())
    ctor = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_func_new")
    left, right = (extract_func_capture.statement(f"store_ptr(fn, {o}, null())")
                   for o in (24, 32))
    indices = [i for i, stmt in enumerate(ctor.body)
               if extract_func_capture.normalized(stmt) in (left, right)]
    assert len(indices) == 2 and indices[1] == indices[0] + 1
    a, b = indices
    ctor.body[a], ctor.body[b] = ctor.body[b], ctor.body[a]
    constants = extract_func_capture.constant_table(ast.parse(extract_func_capture.ABI.read_text()))
    with pytest.raises(ValueError, match="actual initialized constructor prefix"):
        extract_func_capture.ctor_prefix(ctor, constants)


def check_reached_capture_signature(directory):
    """Require every explicit source declaration in the full independent union.

    The existing all-mode partition verifies every accepted group (including
    generated record projections) and checks all signature sets. These
    additional source-name checks expose an accidentally omitted proof module,
    including the prior retaining-store leaf, without pinning stale counts.
    """
    from tests.proof.closure_support import read_json

    accepted = read_json(directory / "verified-union.json")
    assert accepted["mode"] == "all"
    for module in MODULES:
        prefix = "pcc.proof." + module + "."
        expected = {kind: set() for kind in ("families", "functions", "constructors")}
        for node in ast.parse((PROOF / (module + ".py")).read_text()).body:
            if isinstance(node, ast.FunctionDef):
                expected["functions"].add(prefix + node.name)
            elif isinstance(node, ast.ClassDef):
                kind = ("families" if any(isinstance(base, ast.Name) and base.id == "Data"
                                          for base in node.bases) else "constructors")
                expected[kind].add(prefix + node.name)
        assert expected["functions"]
        for kind, names in expected.items():
            assert names <= set(accepted[kind]), (module, kind, names - set(accepted[kind]))


@pytest.mark.parametrize("module,name,old,new", [
    ("func_capture_reached_source", "plan_not_written",
     "includes_offset(words,o),False]:", "includes_offset(words,o),True]:"),
    ("func_capture_reached_source", "reached_role_one_values",
     "reached_null_role(w,n,entry,tuple_,name,count,words,plan,32,reached,Refl(),Refl(),Refl())",
     "reached_null_role(w,n,entry,tuple_,name,count,words,plan,24,reached,Refl(),Refl(),Refl())"),
    ("func_capture_reached_source", "reached_function_header",
     "cell(reached.post,At(n.next,0),0),Count(nonneg(1))]:",
     "cell(reached.post,At(n.next,0),0),Count(nonneg(2))]:"),
    ("func_capture_reached_ownership", "allocated_capture_model_count",
     "allocated_capture_heap(n,heap,tuple_).counts(n.next),1]:",
     "allocated_capture_heap(n,heap,tuple_).counts(n.next),2]:"),
    ("func_capture_reached_ownership", "tuple_owner_after_alloc",
     "new_heap(n,heap).owners(tuple_),heap.owners(tuple_)]:",
     "new_heap(n,heap).owners(tuple_),heap.owners(tuple_)+1]:"),
])
def test_false_reached_prefix_obligations_rejected(tmp_path, module, name, old, new):
    # Change only a logical theorem, not production runtime behavior. A
    # genuine rejection at the changed declaration is required. Import or
    # resource failure cannot be mistaken for a successful negative control.
    node = declaration(module, name)
    lines = (PROOF / (module + ".py")).read_text().splitlines(keepends=True)
    body = "".join(lines[node.lineno-1:node.end_lineno])
    assert body.count(old) == 1, (module, name)
    body = body.replace(old, new)
    changed = tmp_path / (module + ".py")
    changed.write_text("".join(lines[:node.lineno-1]) + body + "".join(lines[node.end_lineno:]))
    checker = """import sys
from pathlib import Path
from pcc.proof.session import CheckError, Session
try:
    Session()._check_source('<false reached prefix theorem>', sys.argv[1],
                            Path(sys.argv[2]).read_text())
except CheckError as error:
    assert error.path == '<false reached prefix theorem>'
    assert int(sys.argv[3]) <= error.line <= int(sys.argv[4])
    print('rejected the changed theorem')
else:
    raise AssertionError('false reached prefix theorem accepted')
"""
    result = subprocess.run([sys.executable, "-c", checker, "pcc.proof." + module,
                             str(changed), str(node.lineno), str(node.end_lineno)],
                            cwd=PROOF.parents[1], capture_output=True, text=True, timeout=600)
    assert (result.returncode, result.stdout, result.stderr) == (
        0, "rejected the changed theorem\n", ""), (result.returncode, result.stdout, result.stderr)
