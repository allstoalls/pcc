"""Shared field stores commit under their selected lock and finish after unlock."""
import pytest

from tests.python.runtime_body_model import load_functions
from tests.python.test_gc_store_plans import Store, SOURCE


@pytest.mark.parametrize("container", [False, True])
@pytest.mark.parametrize("value", [0, 35, Store.VALUE])
@pytest.mark.parametrize("logging", [False, True])
def test_counted_field_publishes_under_lock_and_finishes_after_unlock(container, value, logging):
    model = Store(logging=logging)
    model.globals["pcc_gc_config_initialized"] = 1
    model.globals["pcc_gc_backend_selected"] = 0
    depth = []
    published = []
    def lock(kind):
        assert not depth
        depth.append(kind)
    def unlock(kind):
        assert depth.pop() == kind
        assert model.words[model.SLOT] == value
        published.append(model.words[model.PLAN + 124])
        assert not any(e[0] == "finish" for e in model.events if isinstance(e,tuple))
    model.ns.update(_fields_lock_themselves=lambda: container, _gc0_owner_fast_path=lambda: 0,
                    stack_alloc=lambda size: model.PLAN if size == 128 else pytest.fail(size),
                    pcc_container_lock=lambda owner: lock("container"),
                    pcc_container_unlock=lambda owner: unlock("container"),
                    pcc_py_gc_minor_graph_lock_for=lambda site: lock("graph"),
                    pcc_py_gc_minor_graph_unlock=lambda: unlock("graph"))
    load_functions(SOURCE, {"pcc_gc_store_field_ptr"}, model.ns, local_helpers=False)
    model.ns["pcc_gc_store_field_ptr"](model.OWNER,model.SLOT,value)
    assert not depth and published == [3]
    assert model.words[model.PLAN + 124] == 7
    finishes = [e for e in model.events if isinstance(e,tuple) and e[0] == "finish"]
    assert finishes == [("finish","retain",value),("finish","release",model.OLD)]
