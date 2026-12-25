"""Ordinary empty-root publication: exact runtime source and proof only."""
import ast
from pathlib import Path
import subprocess
import sys

import pytest

from pcc.proof import extract_root_handoff as extract
from pcc.proof.session import CheckError, Session

PROOF=Path(extract.__file__).parent


def test_source_projection_exact():
    assert (PROOF/'root_handoff_source.py').read_text()==extract.translate()


def test_actual_counted_handoff_preserves_ownership():
    Session().check_file(str(PROOF/'root_handoff.py'))


def test_published_root_roster_and_marking():
    # Large leaf: keep proof-kernel memory separate from pytest's live
    # imports/fixtures, as in the complete independent certificate test.
    result=subprocess.run([sys.executable,'-c',
        'from pcc.proof.session import Session; import sys; Session().check_file(sys.argv[1]); print("accepted")',
        str(PROOF/'root_handoff_roster.py')],cwd=PROOF.parents[1],
        capture_output=True,text=True,timeout=85)
    assert (result.returncode,result.stdout,result.stderr)==(0,'accepted\n',''),(
        result.returncode,result.stdout,result.stderr)


def altered(tmp_path,old,new):
    text=extract.SOURCE.read_text()
    assert text.count(old)==1,(old,text.count(old))
    path=tmp_path/'py_obj.py'
    path.write_text(text.replace(old,new))
    return path


@pytest.mark.parametrize('old,new',[
    ('def _gc_backend_fast() -> int:\n    if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:\n        return pcc_gc_backend()\n    return load_i32(global_addr("pcc_gc_backend_selected"), 0)',
     'def _gc_backend_fast() -> int:\n    if load_i32(global_addr("pcc_gc_config_initialized"), 0) == 0:\n        return pcc_gc_backend()\n    return load_i32(global_addr("pcc_gc_config_initialized"), 0)'),
    ('    old = load_ptr(slot, 0)\n    store_ptr(slot, 0, value)\n    if is_tagged_int(old) == 0 and ptr_is_null(old) == 0:\n        py_decref(old)\n    return\n    # Moving/tracing backends:',
     '    old = load_ptr(slot, 0)\n    store_ptr(slot, 0, old)\n    if is_tagged_int(old) == 0 and ptr_is_null(old) == 0:\n        py_decref(old)\n    return\n    # Moving/tracing backends:'),
    ('    backend: int = _gc_backend_fast()\n    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) != 0:\n        pcc_diagnostics_runtime_log_event_code(2, 3, backend, 0, null())',
     '    backend: int = _gc_backend_fast()\n    if load_i32(global_addr("pcc_diagnostics_runtime_log_fast_state"), 0) == 0:\n        pcc_diagnostics_runtime_log_event_code(2, 3, backend, 0, null())'),
],ids=['selected-control','root-value','logging-guard'])
def test_changed_source_cannot_prove_positive_handoff(tmp_path,old,new):
    generated=extract.translate(source=altered(tmp_path,old,new))
    assert generated!=extract.translate()
    session=Session()
    session._check_source('<changed ordinary root handoff>','pcc.proof.root_handoff_source',generated)
    with pytest.raises(CheckError) as error:
        session.load('pcc.proof.root_handoff')
    assert Path(error.value.path).name=='root_handoff.py'


def test_extra_root_source_write_refused(tmp_path):
    old='    old = load_ptr(slot, 0)\n    store_ptr(slot, 0, value)\n    if is_tagged_int(old) == 0 and ptr_is_null(old) == 0:\n        py_decref(old)\n    return\n    # Moving/tracing backends:'
    new=old.replace('    store_ptr(slot, 0, value)\n','    store_ptr(slot, 0, value)\n    store_ptr(slot, 0, value)\n')
    with pytest.raises(ValueError,match='unsupported ordinary root handoff: one root store'):
        extract.translate(source=altered(tmp_path,old,new))


def test_false_roster_postcondition_has_no_proof(tmp_path):
    # This is a proof term only: after replacing the single empty registered
    # slot its item list cannot still contain the old Nothing at that entry.
    path=PROOF/'root_handoff_roster.py'
    text=path.read_text()
    old='-> Handles[k,handed(m,db,do,owner),p,after]:'
    assert text.count(old)==1
    declaration=next(node for node in ast.parse(text).body
                     if isinstance(node,ast.FunctionDef) and node.name=='after_handles')
    changed=tmp_path/'false-root-roster.py'
    changed.write_text(text.replace(old,'-> Handles[k,handed(m,db,do,owner),p,before]:'))
    # The child uses the unchanged Session and must reject exactly the changed
    # declaration; import failures, timeouts and process errors are not passes.
    check="import sys\nfrom pathlib import Path\nfrom pcc.proof.session import CheckError, Session\ntry:\n    Session()._check_source('<false root roster postcondition>','pcc.proof.root_handoff_roster',\n                            Path(sys.argv[1]).read_text())\nexcept CheckError as error:\n    assert error.path=='<false root roster postcondition>'\n    assert int(sys.argv[2])<=error.line<=int(sys.argv[3])\n    print('rejected the changed theorem')\nelse:\n    raise AssertionError('false roster theorem accepted')\n"
    result=subprocess.run([sys.executable,'-c',check,str(changed),str(declaration.lineno),
                           str(declaration.end_lineno)],cwd=PROOF.parents[1],
                          capture_output=True,text=True,timeout=85)
    assert (result.returncode,result.stdout,result.stderr)==(0,'rejected the changed theorem\n',''),(
        result.returncode,result.stdout,result.stderr)
