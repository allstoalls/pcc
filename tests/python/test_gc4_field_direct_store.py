"""Shared field stores commit under their selected lock and finish after unlock."""
import re

import pytest

from tests.python.runtime_body_model import load_functions
from tests.python.test_gc4_count_free_store_plans import Store, SOURCE
from tests.python.test_gc4_public_stop_poll import assert_finish_entry_request_poll


@pytest.mark.parametrize("container", [False, True])
@pytest.mark.parametrize("value", [0, 35, Store.VALUE])
@pytest.mark.parametrize("logging", [False, True])
def test_counted_field_publishes_under_lock_and_finishes_after_unlock(container, value, logging):
    model = Store(backend=0, count_free=False, logging=logging)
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


def assert_field_unlock_reaches_finish_poll(text):
    """Every IR path from graph release to return must retain the old helper."""
    from pcc.ir.optimization.ir_mutator import MutableModule

    functions = {fn.name: fn for fn in MutableModule.parse(text).functions}
    field = functions['pcc_gc_store_field_ptr']
    finish_name = 'user_py_obj__pcc_gc_store_plan_finish'
    finish = functions[finish_name]
    assert_finish_entry_request_poll(finish)

    def require_finish(fn, starts, callees):
        blocks = {block.name: block for block in fn.blocks}
        assert starts
        pending, seen, returns = list(starts), set(), 0
        while pending:
            name, index, finished = pending.pop()
            if (name, index, finished) in seen:
                continue
            seen.add((name, index, finished))
            block = blocks[name]
            for inst in block.instructions[index:]:
                if any('@' + callee + '(' in inst.text for callee in callees):
                    finished = True
                if inst.opcode == 'ret':
                    assert finished, 'field returns after graph unlock without finish entry poll'
                    returns += 1
            if block.terminator.opcode != 'ret':
                successors = re.findall(r'label %([\w.$-]+)', block.terminator.text)
                assert successors, 'unexpected nonreturning field path'
                pending.extend((label, 0, finished) for label in successors)
        assert returns

    wrapper_name = 'pcc_gc_store_ptr_plan_finish'
    wrapper = functions[wrapper_name]
    # Frontend IR retains this wrapper; the owned runtime optimizer normally
    # inlines it. Both shapes must reach the same core helper's entry poll.
    require_finish(wrapper, [(wrapper.blocks[0].name, 0, False)], {finish_name})
    starts = [(block.name, index + 1, False)
              for block in field.blocks
              for index, inst in enumerate(block.instructions)
              if '@pcc_py_gc_minor_graph_unlock(' in inst.text]
    require_finish(field, starts, {finish_name, wrapper_name})
