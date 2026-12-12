"""Counted public slot publication observes retain, store and final release in order."""
import pytest

from tests.python.runtime_body_model import load_functions
from tests.python.test_gc4_count_free_store_plans import SOURCE


@pytest.mark.parametrize("initialized", [False, True])
@pytest.mark.parametrize("logging", [False, True])
@pytest.mark.parametrize("value", [0, 35, 4096, 8192])
@pytest.mark.parametrize("slot", [0, 256])
def test_public_store_preserves_owner_and_reentrant_release_order(initialized, logging, value, slot):
    old, owner = 4096, 512
    stored = {slot: old}
    events = []
    globals_ = {"pcc_gc_config_initialized": initialized,
                "pcc_diagnostics_runtime_log_fast_state": logging,
                "pcc_gc_backend_selected": 0}
    def initialize():
        events.append("initialize")
        return 0
    def publish(address, offset, obj):
        assert offset == 0
        events.append(("publish", obj))
        stored[address] = obj
    def release(obj):
        assert stored[slot] == value
        events.append(("release", obj))
    ns = dict(ptr_is_null=lambda p: p == 0, ptr_eq=lambda a,b: a == b,
              global_addr=lambda n: n, load_i32=lambda p,o: globals_[p],
              pcc_gc_backend=initialize, load_ptr=lambda p,o: stored[p],
              pcc_diagnostics_runtime_log_event_code=lambda *args: events.append(args),
              py_incref=lambda obj: events.append(("retain", obj)), py_decref=release,
              store_ptr=publish)
    load_functions(SOURCE, {"pcc_gc_store_ptr"}, ns, local_helpers=False)
    ns["pcc_gc_store_ptr"](owner, slot, value)
    expected = [] if initialized else ["initialize"]
    if logging: expected.append((2, 3, 0, 0, owner))
    if value != old: expected += [("retain", value), ("publish", value), ("release", old)]
    assert events == (expected if slot else [])
    assert stored[slot] == (value if slot else old)
