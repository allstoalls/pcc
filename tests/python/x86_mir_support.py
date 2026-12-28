"""Which values of a machine function may not share a register, by definition."""

from pcc.backend.self_backend_x86_mir import ALL_REGISTER_MASK, _bits, _mask, allocate_x86_mir


def interference(mir):
    """The neighbours of each value and the registers no instruction takes from it."""
    allocation = allocate_x86_mir(mir)
    rows = [set() for _ in mir.values]
    allowed = [ALL_REGISTER_MASK for _ in mir.values]

    def define(value, live):
        for other in _bits(live & ~(1 << value)):
            rows[value].add(other)
            rows[other].add(value)

    for block in mir.blocks:
        for position, operation in enumerate(block.instructions):
            live = allocation.instruction_live_after[block.block_id][position]
            result = _mask((operation.result,))
            taken = live & ~result
            if operation.local_fixed_clobber:
                taken |= result | _mask(operation.inputs)
            for value in _bits(taken):
                allowed[value] &= ~operation.clobbers
            if result:
                define(operation.result, live)
        for phi in block.phi_defs:
            define(phi, allocation.block_body_live[block.block_id] | _mask(block.phi_defs))
    for argument in mir.arguments:
        define(argument, allocation.live_in[0] | _mask(mir.arguments))
    return rows, allowed


def assert_colours_exactly(mir):
    """No two neighbours share a register, and a value has none only when its
    neighbours and the instructions take them all."""
    rows, allowed = interference(mir)
    registers = allocate_x86_mir(mir, keep_diagnostics=False).registers
    assert registers == allocate_x86_mir(mir).registers
    without = 0
    for value in mir.values:
        register = registers[value.value_id]
        used = {registers[other] for other in rows[value.value_id]}
        if register >= 0:
            assert value.used and value.value_id not in mir.pinned
            assert register not in used and allowed[value.value_id] >> register & 1
        elif value.used and value.value_id not in mir.pinned:
            without += 1
            assert not [choice for choice in mir.abi.registers
                        if allowed[value.value_id] >> choice & 1 and choice not in used]
    return rows, allowed, without
