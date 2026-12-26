"""Bind the module-state prepend proof to the runtime CAS loop."""
import ast
from pathlib import Path

import pytest

from pcc.proof import module_state_publication as proof
from pcc.proof.session import CheckError, Session


RUNTIME = Path(proof.__file__).parents[1] / "runtime/py/py_capi_module_state_runtime.py"


def check(source):
    # The old head observed by the strong CAS is its return value. The
    # candidate link is prepared before this CAS on every iteration.
    module = ast.parse(source)
    writer, = [fn for fn in module.body if isinstance(fn, ast.FunctionDef)
               and fn.name == "pcc_capi_register_module_state"]
    assert [ast.unparse(stmt) for stmt in writer.body[:-1]] == [
        "node = PyMem_Calloc(1, 40)",
        "if ptr_is_null(node):\n    return -1",
        "store_ptr(node, 0, module)",
        "store_ptr(node, 8, def_obj)",
        "store_ptr(node, 16, state)",
        "head = global_addr('pcc_capi_module_states')",
        "previous: int = atomic_load_i64(head, 0, 'acquire')",
    ]
    loop = writer.body[-1]
    assert isinstance(loop, ast.While) and ast.unparse(loop.test) == "True" and not loop.orelse
    link, cas, decision, retry = loop.body
    assert ast.unparse(cas) == (
        "observed: int = atomic_cas_i64(head, 0, previous, ptr_to_int(node), 'acq_rel', 'acquire')"
    )
    assert ast.unparse(decision) == "if observed == previous:\n    return 0"
    assert ast.unparse(retry) == "previous = observed"

    # Project the prepared link, including the regression where the
    # publisher loses all earlier records by unconditionally ending it.
    links = {
        "store_ptr(node, 24, int_to_ptr(previous))": "[node, *records(previous)]",
        "store_ptr(node, 24, null())": "[node]",
    }
    result = links[ast.unparse(link)]
    text = Path(proof.__file__).read_text()
    assert text.count("return [node, *records(previous)]") == 1
    model = text.replace("return [node, *records(previous)]", "return " + result)
    Session()._check_source(str(proof.__file__), proof.__name__, model)
    assert model == text


def test_prepend_preserves_the_entire_chain_at_the_cas():
    source = RUNTIME.read_text()
    check(source)
    broken = source.replace("store_ptr(node, 24, int_to_ptr(previous))", "store_ptr(node, 24, null())")
    with pytest.raises(CheckError):
        check(broken)
