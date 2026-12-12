"""Thread shutdown releases any remaining local batch exactly once."""
from pathlib import Path

import pytest

from tests.python.runtime_body_model import load_functions


@pytest.mark.parametrize("batch", [None, 8192])
def test_gray_worklist_unregister_releases_only_its_own_tls_batch(batch):
    tls = {"pcc_gc_gray_local_batch": batch}
    freed = []
    def release(value):
        assert tls["pcc_gc_gray_local_batch"] is None
        freed.append(value)
    ns = dict(global_load_ptr=tls.__getitem__, global_store_ptr=tls.__setitem__,
              ptr_is_null=lambda p: p is None, null=lambda: None, free=release)
    path = Path(__file__).resolve().parents[2] / "pcc/runtime/py/freestanding_gc_gray_worklist.py"
    load_functions(path, {"pcc_gc_gray_worklist_unregister"}, ns)
    ns["pcc_gc_gray_worklist_unregister"]()
    ns["pcc_gc_gray_worklist_unregister"]()
    assert tls == {"pcc_gc_gray_local_batch": None}
    assert freed == ([] if batch is None else [batch])
