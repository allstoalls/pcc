"""Public-store poll and root-image regressions, not native concurrency proof."""

import re


from pcc.ir.optimization.inline import SAFEPOINT_POLL_LOAD_ORDERING

def assert_finish_entry_request_poll(finish):
    """Require the entry branch to service either request through a plain poll."""
    entry = finish.blocks[0]
    assert not any(inst.opcode == 'store' for inst in entry.instructions)
    assert len(entry.instructions) >= 5
    tail = [inst.text.strip() for inst in entry.instructions[-5:]]
    loads = []
    for index, symbol in enumerate((
        'pcc_thread_stop_requested', 'pcc_gc_gray_worklist_flush_requested',
    )):
        load = re.fullmatch(
            r'%([\w.$-]+) = load atomic i32, ptr @' + symbol + ' '
            + re.escape(SAFEPOINT_POLL_LOAD_ORDERING) + r', align 4', tail[index],
        )
        assert load
        loads.append(load[1])
    pending = re.fullmatch(
        r'%([\w.$-]+) = or i32 %' + re.escape(loads[0])
        + r', %' + re.escape(loads[1]), tail[2],
    )
    assert pending
    need = re.fullmatch(
        r'%([\w.$-]+) = icmp ne i32 %' + re.escape(pending[1]) + r', 0', tail[3],
    )
    assert need
    assert len(set(loads + [pending[1], need[1]])) == 4
    branch = re.fullmatch(
        r'br i1 %' + re.escape(need[1]) + r', label %([\w.$-]+), label %([\w.$-]+)',
        entry.terminator.text.strip(),
    )
    assert branch and branch[1] != branch[2]
    finish_blocks = {block.name: block for block in finish.blocks}
    assert branch[1] in finish_blocks and branch[2] in finish_blocks
    slow = finish_blocks[branch[1]]
    assert len(slow.instructions) == 2
    assert re.fullmatch(
        r'call void (?:\(\) )?@pcc_thread_safepoint\(\)',
        slow.instructions[0].text.strip(),
    )
    assert slow.terminator.text.strip() == 'br label %' + branch[2]


def assert_public_unlock_reaches_finish_poll(text):
    """Validate the reachable entry poll, not an unused helper definition."""
    from pcc.ir.optimization.ir_mutator import MutableModule

    functions = {fn.name: fn for fn in MutableModule.parse(text).functions}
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
                    assert finished, 'public store returns after graph unlock without finish entry poll'
                    returns += 1
            if block.terminator.opcode != 'ret':
                successors = re.findall(r'label %([\w.$-]+)', block.terminator.text)
                assert successors, 'unexpected nonreturning public-store path'
                pending.extend((label, 0, finished) for label in successors)
        assert returns

    wrapper_name = 'pcc_gc_store_ptr_plan_finish'
    wrapper = functions[wrapper_name]
    require_finish(wrapper, [(wrapper.blocks[0].name, 0, False)], {finish_name})
    public = functions['pcc_gc_store_ptr']
    starts = [(block.name, index + 1, False)
              for block in public.blocks
              for index, inst in enumerate(block.instructions)
              if '@pcc_py_gc_minor_graph_unlock(' in inst.text]
    require_finish(public, starts, {finish_name, wrapper_name})
