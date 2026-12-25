"""Kernel/certificate and source mutation controls for actual cached roster."""
import ast
from pathlib import Path

import pytest

from pcc.proof import extract_scheduler_roster as extract
from pcc.proof.session import CheckError, Session
from tests.proof.support import confirm_natively
from tests.proof.closure_support import run_checked

PROOF = Path(extract.__file__).parent


def test_scheduler_roster_projection_current():
    assert (PROOF / 'scheduler_roster_source.py').read_text() == extract.translate()


def test_scheduler_roster_kernel_and_independent_certificate(tmp_path):
    # Both new modules and the source-bound traversal premise are checked,
    # each with its complete transitive declarations. No unverified imports.
    path = PROOF / 'scheduler_roster_bridge.py'
    run_checked(path, tmp_path / 'roster', 'roster')
    confirm_natively(str(path))


def altered(tmp_path, original, function, old, new):
    text = original.read_text()
    lines = text.splitlines(keepends=True)
    node = next(n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == function)
    body = ''.join(lines[node.lineno-1:node.end_lineno])
    assert body.count(old) == 1
    path = tmp_path / original.name
    path.write_text(''.join(lines[:node.lineno-1])+body.replace(old,new)+''.join(lines[node.end_lineno:]))
    return path


def reject_proof(changed):
    assert changed != extract.translate()
    session = Session()
    session._check_source('<mutant>', 'pcc.proof.scheduler_roster_source', changed)
    with pytest.raises(CheckError) as result:
        session.load('pcc.proof.scheduler_roster')
    assert Path(result.value.path).name == 'scheduler_roster.py'


@pytest.mark.parametrize('function,old,new', [
    (extract.REGISTER, 'store_ptr(cached, 0, slot)', 'store_ptr(cached, 0, null())'),
    (extract.REGISTER, 'store_ptr(cached, 24, null())', 'store_ptr(cached, 8, null())'),
    (extract.REGISTER, 'load_i32(global_addr("pcc_gc_scheduler_root_tls_cache_count"), 0) - 1', 'load_i32(global_addr("pcc_gc_scheduler_root_tls_cache_count"), 0) + 1'),
    (extract.UNREGISTER, 'store_ptr(handle, 0, null())', 'store_ptr(handle, 0, load_ptr(handle, 0))'),
    (extract.REGISTER, 'pcc_gc_cycle_requested_store_release(1)\n        return cached', 'pcc_gc_cycle_requested_store_release(0)\n        return cached'),
])
def test_wrong_actual_hook_is_not_proved(tmp_path, function, old, new):
    path = altered(tmp_path, extract.REGISTRY, function, old, new)
    reject_proof(extract.translate(registry=path))


def test_wrong_actual_thread_marker_order_not_proved(tmp_path):
    text = extract.KERNEL.read_text(); tree = ast.parse(text)
    node = next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_thread_trampoline')
    mark = next(i for i,s in enumerate(node.body) if extract.normalized(s)==extract.normalized(ast.parse('store_i32(global_addr("pcc_tls_exit_unregisters_py"), 0, 1)').body[0]))
    callback = next(i for i,s in enumerate(node.body) if extract.normalized(s)==extract.normalized(ast.parse('result=call_ptr1(entry,arg)').body[0]))
    node.body[mark],node.body[callback]=node.body[callback],node.body[mark]
    path=tmp_path/extract.KERNEL.name;path.write_text(ast.unparse(tree)+'\n')
    reject_proof(extract.translate(kernel=path))


@pytest.mark.parametrize('old,new,message',[
    ('atomic_load_i32(slot, 0, "acquire")','atomic_load_i32(slot, 0, "relaxed")','unsupported cycle request acquire load'),
    ('atomic_store_i32(slot, 0, value, "release")','atomic_store_i32(slot, 0, value, "relaxed")','unsupported cycle request release store'),
])
def test_wrong_atomic_request_order_refused(tmp_path, old, new, message):
    path=altered(tmp_path,extract.REGISTRY,extract.CYCLE,old,new)
    with pytest.raises(extract.extract.Unsupported, match=message):
        extract.translate(registry=path)


def test_wrong_entry_symbol_refused(tmp_path):
    path=altered(tmp_path,extract.KERNEL,'pcc_thread_start','function_addr("pcc_thread_trampoline_py")','function_addr("wrong_thread_entry")')
    with pytest.raises(ValueError,match='unsupported native thread entry binding'):
        extract.translate(kernel=path)


def test_cache_cannot_be_verified_as_shared_global(tmp_path):
    text=extract.REGISTRY.read_text(); decl='define_thread_local_ptr_null("pcc_gc_scheduler_root_tls_cache")'
    assert text.count(decl)==1
    path=tmp_path/extract.REGISTRY.name
    path.write_text(text.replace(decl,decl.replace('define_thread_local_ptr_null','define_global_ptr_null')))
    with pytest.raises(ValueError,match='unsupported roster declaration'):
        extract.translate(registry=path)
