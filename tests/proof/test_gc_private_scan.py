from pathlib import Path
import ast
import shutil
import subprocess
import sys

import pytest

from pcc.proof import extract_gc_private_scan as extract
from pcc.proof.gc_private_scan_source import private_list, requires_stop, descriptor_stripe
from pcc.frontends.python.codegen.freestanding_abi_constants import ABI_CONSTANTS


def test_source_current():
    assert extract.translate() == Path("pcc/proof/gc_private_scan_source.py").read_text()


def test_actual_route_matches_projection():
    # Evaluate just the source predicates with concrete ABI and header words.
    runtime = extract.ROOT
    namespaces = {
        "i64": int,
        "c_abi_export": lambda name: (lambda fn: fn),
        "abi_constant": ABI_CONSTANTS.__getitem__,
        "pcc_capi_is_cext_type_tag": lambda tag: int(tag >= 65536),
        "atomic_load_i32": lambda obj, offset, order: obj[1],
        "load_i32": lambda obj, offset: obj[0],
        "PY_TYPE_LIST": 5,
        "PYOBJECTHEADER_FLAGS_OFFSET": 12,
        "PY_FLAG_LIST_GENERATOR_FRAME": ABI_CONSTANTS["object.list.generator_frame_flag"],
    }
    for file, name in (("py_gen.py", "_frame_list_raw"),
                        ("freestanding_gc_cycle_incremental.py", "_scan_requires_stop")):
        tree = ast.parse((runtime / file).read_text())
        selected = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)
        exec(compile(ast.Module(body=[selected], type_ignores=[]), file, "exec"), namespaces)
    scanner=ast.parse((runtime/"freestanding_gc_cycle_incremental.py").read_text())
    scan=next(node for node in scanner.body if isinstance(node,ast.FunctionDef) and node.name=="_scan")
    lock_branch=next(node for node in ast.walk(scan) if isinstance(node,ast.If)
                     and any(isinstance(stmt,ast.Expr) and ast.unparse(stmt.value)=="pcc_container_lock(obj)"
                             for stmt in node.body))
    lock_test=compile(ast.Expression(lock_branch.test),"<scan-stripe>","eval")
    for tag in (101,102,103):
        assert descriptor_stripe(tag) and eval(lock_test,{"abi_constant":ABI_CONSTANTS.__getitem__,"tag":tag})
    for tag in (*range(1, 36), 100, 101, 102, 103, 104, 200, 65536):
        for flag in (False, True):
            obj = (tag, 4194304 if flag else 0)
            assert bool(namespaces["_frame_list_raw"](obj)) == private_list(tag, flag)
            assert bool(namespaces["_scan_requires_stop"](obj, tag)) == requires_stop(tag, flag, tag >= 65536)


@pytest.mark.parametrize("filename,before,after", [
    ("py_gen.py", "pcc_gc_alloc(PYLISTOBJECT_SIZE, PY_TYPE_LIST, PY_FLAG_LIST_GENERATOR_FRAME)",
     "pcc_gc_alloc(PYLISTOBJECT_SIZE, PY_TYPE_LIST, 0)"),
    ("py_gen.py", "if _frame_list_raw(frame) == 0:", "if False:"),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.continuation")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.virtual_thread")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.vthread_channel")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.exc")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.iter")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.thread")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.file")', ''),
    ("py_file_layers.py", "pcc_gc_store_ptr(file, _lower_slot(file), null())", "store_ptr(_lower_slot(file), 0, null())"),
    ("py_file_layers.py", "pcc_gc_store_ptr(file, _lower_slot(file), text)", "store_ptr(_lower_slot(file), 0, text)"),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.func")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.class")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.tuple")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.property")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.classmethod")', ''),
    ("freestanding_gc_cycle_incremental.py",
     'or tag == abi_constant("object.type.staticmethod")', ''),
    ("py_class.py", 'pcc_gc_store_field_ptr(descriptor, doc_slot, found)',
     'pcc_gc_store_ptr(descriptor, doc_slot, found)'),
    ("py_class.py", "    py_gc_track(descriptor)\n    if needs_doc != 0:", "    if needs_doc != 0:"),
    ("py_descriptor_members.py", 'pcc_gc_store_field_ptr(receiver, ptr_add(receiver, offset),',
     'pcc_gc_store_ptr(receiver, ptr_add(receiver, offset),'),
    ("freestanding_thread_kernel_pthread.py", '(((address >> 4) ^ (address >> 13)) & 63) * 128',
     '(((address >> 4) ^ (address >> 13)) & 31) * 128'),
    ("py_class.py", 'pcc_gc_store_field_ptr(descriptor, doc_slot, found)', 'store_ptr(doc_slot, 0, found)'),
    ("py_class.py", 'pcc_gc_store_field_ptr(descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_DOC_OFFSET), value)', 'pass'),
    ("py_tuple.py", "        store_ptr(slot, 0, item)", "        pass"),
    ("py_obj_ops_dispatch.py", "pcc_gc_store_ptr(func, ptr_add(func, 88), members)",
     "store_ptr(func, 88, members)"),
    ("py_class.py", "pcc_gc_store_ptr(destination, ptr_add(destination, PYCLASSOBJECT_ATTRS_OFFSET), attrs)",
     "store_ptr(destination, PYCLASSOBJECT_ATTRS_OFFSET, attrs)"),
    ("py_exc_objects.py",
     '        py_gc_track(pcc_gc_load_ptr(null(), owned))', '        pass'),
    ("py_iter.py", "pcc_gc_store_ptr(it_obj, ptr_add(it_obj, 16), null())",
     "store_ptr(it_obj, 16, null())"),
    ("py_virtual_thread_runtime.py", "pcc_gc_store_ptr(core, _channel_ring_slot(core, tail), value)",
     "store_ptr(core, tail, value)"),
    ("py_virtual_thread_runtime.py", "pcc_gc_store_ptr(vthread, ptr_add(vthread, 168), value)",
     "store_ptr(vthread, 168, value)"),
    ("freestanding_gc_cycle_incremental.py",
     'if _scan_requires_stop(obj, tag) != 0:', 'if pcc_capi_is_cext_type_tag(tag) != 0:'),
    ("freestanding_gc_cycle_incremental.py", "return _SLOT_NEEDS_STOP", "return _SLOT_DONE"),
])
def test_mutation_rejected(tmp_path, filename, before, after):
    for path in extract.ROOT.glob("*.py"):
        shutil.copyfile(path, tmp_path / path.name)
    mutated = tmp_path / filename
    source = mutated.read_text()
    assert before in source
    mutated.write_text(source.replace(before, after, 1))
    with pytest.raises(ValueError):
        extract.translate(tmp_path)


def test_independent(tmp_path):
    certificate = tmp_path / "private.cert"
    subprocess.run([sys.executable, "-m", "pcc.proof", "export", str(certificate),
        "pcc/proof/gc_private_scan.py"], check=True)
    subprocess.run([sys.executable, "-m", "pcc.proof.recheck", str(certificate)], check=True)
