"""Actual source-bound nonterminal private-root drop and refusal controls."""
import ast
from pathlib import Path

import pytest

from pcc.proof import extract_described_drop as extract
from pcc.proof.certificate import certificate_lines
from pcc.proof.recheck import recheck
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively

PROOF = Path(extract.__file__).parent


def test_drop_extraction_is_current():
    assert (PROOF / "described_drop_source.py").read_text() == extract.translate()


def test_drop_theorems_and_independent_certificate_check():
    path = str(PROOF / "described_drop.py")
    session = Session()
    session.check_file(path)
    confirm_natively(path)
    reader = recheck(certificate_lines(session.kernel))
    assert reader.declarations == sum(len(names) for names in session.kernel.accepted)


def altered(tmp_path, original, function, old, new):
    text = original.read_text()
    lines = text.splitlines(keepends=True)
    node = next(n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == function)
    body = "".join(lines[node.lineno - 1:node.end_lineno])
    assert body.count(old) == 1
    path = tmp_path / original.name
    path.write_text("".join(lines[:node.lineno - 1]) + body.replace(old, new)
                    + "".join(lines[node.end_lineno:]))
    return path


def rejects_source_proof(changed):
    assert changed != extract.translate()
    session = Session()
    session._check_source("<mutant>", "pcc.proof.described_drop_source", changed)
    with pytest.raises(CheckError) as rejected:
        session.load("pcc.proof.described_drop")
    assert Path(rejected.value.path).name == "described_drop.py"


@pytest.mark.parametrize("function,old,new", [
    ("_py_decref_checked_tail", "new_rc: int = pcc_refcount_decref(o)",
     "new_rc: int = load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET)"),
    ("_py_decref_checked_tail", "new_rc: int = pcc_refcount_decref(o)",
     "new_rc: int = pcc_refcount_decref(o) + 1"),
    ("_gc0_owner_fast_path", 'load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) == 0',
     'load_i32(global_addr("pcc_debug_runtime_enabled_cache"), 0) != 0'),
])
def test_wrong_actual_drop_has_no_proof(tmp_path, function, old, new):
    rejects_source_proof(extract.translate(objects=altered(
        tmp_path, extract.OBJECTS, function, old, new)))


def test_actual_clear_after_release_has_no_order_proof(tmp_path):
    tree = ast.parse(extract.OBJECTS.read_text())
    owner = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                 and n.name == "_pcc_gc_store_root_counted")
    clear, release = extract.root_order(owner)
    fast = next(s for s in owner.body if isinstance(s, ast.If)
                and extract.normalized(s.test) == extract.expression("_gc0_owner_fast_path() != 0"))
    fast.body[clear], fast.body[release] = fast.body[release], fast.body[clear]
    path = tmp_path / extract.OBJECTS.name
    path.write_text(ast.unparse(tree) + "\n")
    # The final two-word post-memory alone would not distinguish the order of
    # independent stores. The source-position theorem must refuse this change.
    rejects_source_proof(extract.translate(objects=path))


@pytest.mark.parametrize("replacement", [
    'atomic_rmw_i64("add", slot, 0, 1, "acq_rel")',
    'atomic_rmw_i64("sub", slot, 0, 2, "acq_rel")',
    'atomic_rmw_i64("sub", slot, 0, 1, "relaxed")',
])
def test_wrong_subtract_or_order_refused(tmp_path, replacement):
    path = altered(tmp_path, extract.KERNEL, "pcc_refcount_decref",
                   'atomic_rmw_i64("sub", slot, 0, 1, "acq_rel")', replacement)
    with pytest.raises(extract.extract.Unsupported, match="unsupported refcount subtract operation/order"):
        extract.translate(kernel=path)


def test_wrong_decrement_symbol_refused(tmp_path):
    text = extract.OBJECTS.read_text()
    binding = 'pcc_refcount_decref = extern("pcc_refcount_decref", (c_ptr,), c_int64)'
    assert text.count(binding) == 1
    path = tmp_path / extract.OBJECTS.name
    path.write_text(text.replace(binding, binding.replace('"pcc_refcount_decref"', '"wrong_decref"')))
    with pytest.raises(ValueError, match="unsupported described drop refcount extern"):
        extract.translate(objects=path)


def test_rewriting_root_between_clear_and_release_refused(tmp_path):
    path = altered(tmp_path, extract.OBJECTS, "_pcc_gc_store_root_counted",
                   "        store_ptr(slot, 0, value)\n",
                   "        store_ptr(slot, 0, value)\n        store_ptr(slot, 0, fast_old)\n")
    with pytest.raises(ValueError, match="unsupported described drop selected statement structure"):
        extract.translate(objects=path)
