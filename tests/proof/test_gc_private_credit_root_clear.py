"""A counted root clear does not spend the private FIFO/survivor credit."""
from pathlib import Path
import ast
import subprocess
import sys
from pcc.proof.ways import RUNTIME, functions_of, statements

PROOF = Path(__file__).resolve().parents[2] / 'pcc' / 'proof'


def test_actual_counted_root_clear_source():
    source = functions_of(RUNTIME, 'py_obj.py')
    clear = '\n'.join(ast.unparse(s) for s in statements(source['pcc_gc_clear_root']))
    assert 'old = load_ptr(slot, 0)\n    store_ptr(slot, 0, null())\n    _let_go_alone(old)' in clear
    assert clear.endswith('_pcc_gc_store_root_counted(slot, null())')
    assert ast.unparse(statements(source['_let_go_alone'])[0]) == 'if is_tagged_int(old) != 0 or ptr_is_null(old) != 0:\n    return'


def test_independent_private_credit_root_clear(tmp_path):
    cert = tmp_path / 'private-root-clear.cert'
    for command in ([sys.executable, '-m', 'pcc.proof', 'export', str(cert), str(PROOF/'gc_private_credit_root_clear.py')],
                    [sys.executable, '-m', 'pcc.proof.recheck', str(cert)]):
        result = subprocess.run(command, capture_output=True, text=True, timeout=1800)
        assert result.returncode == 0,(result.stdout,result.stderr)
