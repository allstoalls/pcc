"""Bind the terminal instance predicate to the stopped collector's header write."""
import ast
from pathlib import Path

import pytest

from pcc.proof import collector_instance as proof, extract
from pcc.proof.certificate import certificate_lines
from pcc.proof.extract_collector_finalization_schedule import SOURCE
from pcc.proof.extract_root_transfer import validate_bindings
from pcc.proof.recheck import recheck
from pcc.proof.session import CheckError, Session
from pcc.runtime.py import py_abi_constants as abi
from tests.proof.support import confirm_natively


PROOF = Path(proof.__file__)
READS = {
    "atomic_load_i32(global_addr('pcc_gc_tracking_young_bit'), 0, 'acquire')": "young",
    "load_i32(global_addr('pcc_class_del_defined_count'), 0)": "del_count",
}


def test_header_projection_matches_real_abi_and_counters():
    tree = ast.parse(SOURCE.read_text())
    names = {name for name in extract.reads(ast.parse("\n".join(extract.TERMINAL_HEADER)))
             if name.startswith("PY_")}
    bindings = {name: (abi.__name__, name) for name in names}
    bindings.update({name: ("pcc.unsafe", name) for name in ("load_i32", "global_addr", "store_i32", "store_i64")})
    validate_bindings(tree, bindings)
    whole, = [s for s in tree.body if isinstance(s, ast.FunctionDef) and s.name == "_collect"]
    assert not set(extract.assigned(whole.body)).intersection(bindings)
    # cut checks the whole decision, its position after untracking and the
    # store before RC becomes zero. Project only the new elif to the theorem.
    extract.cut(whole, extract.LOOPS_OF[2])
    assert abi.PY_FLAG_GC_TRACKED == 2 and abi.PY_FLAG_GC_DEALLOCATING == 524288
    gate = extract.INSTANCE_GATE
    for load, parameter in READS.items():
        assert gate.count(load) == 1
        gate = gate.replace(load, parameter)
    for name in names:
        gate = gate.replace(name, str(getattr(abi, name)))
    marks, = [s for s in ast.parse(PROOF.read_text()).body if isinstance(s, ast.FunctionDef) and s.name == "marks"]
    assert [arg.arg for arg in marks.args.args] == ["finalized", "weak_callbacks", "tag", "flags", "young", "del_count"]
    returned, = marks.body
    assert isinstance(returned, ast.Return)
    assert ast.dump(returned.value) == ast.dump(ast.parse(gate, mode="eval").body)


def test_header_permission():
    session = Session()
    session.check_file(str(PROOF))
    recheck(certificate_lines(session.kernel))
    confirm_natively(str(PROOF))


@pytest.mark.parametrize("old,new", [
    ("tag < 65536", "tag <= 65536"), ("tag != 200", "tag != 201"),
    ("weak_callbacks == 0", "weak_callbacks >= 0"), ("flags == young", "flags >= young"),
    ("del_count == 0", "del_count >= 0"), ("tag >= 104", "tag >= 103"),
])
def test_broader_permission_has_no_proof(old, new):
    source = PROOF.read_text()
    assert old in source
    with pytest.raises(CheckError) as exc:
        Session()._check_source(str(PROOF), proof.__name__, source.replace(old, new, 1))
    assert exc.value.line > source[:source.index("def quiet")].count("\n")


@pytest.mark.parametrize("old,new", [
    ("tag < PY_TYPE_CEXT_TAG_BASE", "tag <= PY_TYPE_CEXT_TAG_BASE"),
    ('load_i32(global_addr("pcc_class_del_defined_count"), 0)', "0"),
    ("            py_gc_index_remove(obj)\n", ""),
    ("            store_i32(obj, 12, flags)", "            store_i32(obj, 12, flags)\n            store_i32(obj, 12, flags)"),
])
def test_changed_header_never_disappears_from_disposal(old, new):
    text = SOURCE.read_text()
    assert text.count(old) == 1
    tree = ast.parse(text.replace(old, new))
    whole, = [s for s in tree.body if isinstance(s, ast.FunctionDef) and s.name == "_collect"]
    with pytest.raises(extract.Unsupported, match="misplaced terminal header|repeated omitted statement"):
        extract.cut(whole, extract.LOOPS_OF[2])
