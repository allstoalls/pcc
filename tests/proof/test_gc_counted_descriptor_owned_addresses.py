"""Version-two source generator and runtime visitor form one geometry contract."""
import ast
from pathlib import Path
import subprocess
import sys
from pcc.proof import extract
from pcc.proof.extract_primary_side_index import function

PROOF=Path(extract.__file__).parent
ROOT=PROOF.parent.parent
RUNTIME=Path(extract.RUNTIME)


def test_source_counted_descriptor_geometry():
    compiler=ast.parse((ROOT/"pcc/ir/objects.py").read_text())
    cls=next(n for n in compiler.body if isinstance(n,ast.ClassDef) and n.name=="CountedObjects")
    methods={n.name:n for n in cls.body if isinstance(n,ast.FunctionDef)}
    assert "return (VERSION, prefix, element, 8 * (FIRST + raw), slots, element_slots, tag)" in ast.unparse(methods["description"])
    assert "8 * (FIRST + raw + slots)" in ast.unparse(methods["descriptor"])
    assert ast.literal_eval(methods["static"].args.defaults[0]) is False
    managed=(ROOT/"pcc/ir/managed.py").read_text()
    assert "storage.global_constant = not writable" in managed
    functional=(ROOT/"pcc/ir/functional/runtime.py").read_text()
    assert "self.describe(b, ARRAY, 0, 0, 8, 1)" in functional
    assert "self.describe(builder, TEXT, 0, 0, 1)" in functional
    assert "self.descriptor(TEXT, 0, 0, 1)" in functional
    runtime=ast.parse((RUNTIME/"freestanding_gc_described_layout.py").read_text())
    visitor=ast.unparse(function(runtime,"_visit_counted_slots"))
    assert "ptr_add(owner, load_i64(descriptor, _COUNTED_START))" in visitor
    assert "load_i64(descriptor, _COUNTED_SLOTS) + load_i64(descriptor, _COUNTED_ELEMENT_SLOTS) * load_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET)" in visitor
    assert "value != 0 and value & 3 == 0" in visitor
    assert "ptr_add(slots, cursor * 8), 1, context" in visitor
    allocation=ast.parse((RUNTIME/"py_counted_objects.py").read_text())
    assert any(isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=="_MOST_ELEMENTS" for t in n.targets) and
               ast.literal_eval(n.value)==281474976710656 for n in allocation.body)


def test_independent_counted_descriptor_addresses(tmp_path):
    cert=tmp_path/"counted-descriptor-addresses.cert"
    for command in (["-m","pcc.proof","export",str(cert),str(PROOF/"gc_counted_descriptor_owned_addresses.py")],
                    ["-m","pcc.proof.recheck",str(cert)]):
        result=subprocess.run([sys.executable,*command],capture_output=True,text=True,timeout=480)
        assert result.returncode==0,(result.stdout,result.stderr)
