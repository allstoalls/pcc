from __future__ import annotations

"""Machine operand selection over the typed x64 MIR, before allocation.

An x86-64 instruction reads one operand from memory and computes its address.
The indexed IR spells the address, the load, the widening and the comparison
as separate values, so each used to take its own instruction and register.
This pass gives such a value to the instruction that reads it. An absorbed
instruction defines nothing and emits nothing; its operands become operands
of the reader, so the allocator sees the live ranges the machine code has.

Everything stays inside one block and keeps the order of memory accesses:

* An address moves only past instructions that are not calls. A pointer that
  was not live across a safepoint must not become live there, because the
  stack map has no location for it.
* An index that is another value times 2, 4 or 8, or plus a number, is part of
  the address: a sum of the address is the same sum, whatever overflows.
* A load moves down to its comparison only past instructions that neither
  write memory nor order it.
* A word that is read, changed and written back to its place is changed there.
  The read moves down to the write under the same rule.
* A number that is read and also widened is widened as it is read. Its other
  readers take the low half.
* A pointer reinterpreted as an integer, or the reverse, stays the same
  bits: its readers read the original, again without crossing a call.
* Values with a mapped, reloaded or addressable home are left alone.
* A function that keeps the record of its frame in its frame links and unlinks
  it itself. Leaving calls nothing then and takes no answer of the entry.
"""

from .self_backend_ir import (
    PARSED_INSTRUCTION_KIND_ATOMICRMW as ATOMICRMW,
    PARSED_INSTRUCTION_KIND_BINOP as BINOP,
    PARSED_INSTRUCTION_KIND_BR_COND as BR_COND,
    PARSED_INSTRUCTION_KIND_CALL as CALL,
    PARSED_INSTRUCTION_KIND_CAST as CAST,
    PARSED_INSTRUCTION_KIND_CMPXCHG as CMPXCHG,
    PARSED_INSTRUCTION_KIND_FENCE as FENCE,
    PARSED_INSTRUCTION_KIND_GEP as GEP,
    PARSED_INSTRUCTION_KIND_ICMP as ICMP,
    PARSED_INSTRUCTION_KIND_LOAD as LOAD,
    PARSED_INSTRUCTION_KIND_LOAD_ATOMIC as LOAD_ATOMIC,
    PARSED_INSTRUCTION_KIND_STORE as STORE,
    PARSED_INSTRUCTION_KIND_STORE_ATOMIC as STORE_ATOMIC,
    PARSED_INSTRUCTION_KIND_SYSCALL6 as SYSCALL6,
    TypeDesc,
    _interned_operands,
)
from .self_backend_call_flags import FRAME_ENTER, FRAME_LEAVE
from .self_backend_kernel import IndexedFunctionKernel
from .self_backend_parse import const_int_from_value

_LOADS = (LOAD, LOAD_ATOMIC)
_STORES = (STORE, STORE_ATOMIC)
_WRITES = (STORE, STORE_ATOMIC, ATOMICRMW, CMPXCHG, FENCE, CALL, SYSCALL6)
#: What an instruction can do to a word in its place.
_IN_PLACE = ("add", "sub", "and", "or", "xor")


class X86MIRSelection:
    """Private typed machine record, immutable under its function owner."""
    __slots__ = ("absorbed", "addresses", "indices", "extensions", "masks", "loads", "updates", "aliases",
                 "thread_words", "frame_calls")

    def __init__(self, absorbed=frozenset(), addresses=None, indices=None, extensions=None, masks=None, loads=None,
                 updates=None, aliases=None, thread_words=None, frame_calls=frozenset()) -> None:
        # Instruction IDs that emit nothing.
        self.absorbed = absorbed
        # Memory instruction ID -> data of the address computation it absorbed.
        self.addresses = {} if addresses is None else addresses
        # Address or memory instruction ID -> (operand, scale, displacement) in place of its index.
        self.indices = {} if indices is None else indices
        # Load instruction ID -> data of the widening cast it performs.
        self.extensions = {} if extensions is None else extensions
        # Comparison ID -> (operand type, operand, mask, predicate) of a bit test.
        self.masks = {} if masks is None else masks
        # Comparison ID -> (load instruction ID, load data) of its left operand.
        self.loads = {} if loads is None else loads
        # Store instruction ID -> (operation, other operand) that it does to the word in its place.
        self.updates = {} if updates is None else updates
        # Value ID -> the value ID holding the same bits, or more above them.
        self.aliases = {} if aliases is None else aliases
        # Value ID -> the operand for the thread-local word whose address it is, which only memory instructions use.
        self.thread_words = {} if thread_words is None else thread_words
        # IDs of the calls that enter and leave a frame, which the code does itself.
        self.frame_calls = frame_calls


EMPTY_SELECTION = X86MIRSelection()


def _constant_offset(base_type, indices):
    from . import self_backend_x86_64_linux as x64
    offset = x64._gep_constant_byte_offset(base_type, indices)
    return offset if offset is not None and -2147483648 <= offset <= 2147483647 else None


def _address_operand(kind: int, data) -> tuple[str, tuple[str, ...]] | None:
    """The pointer a memory instruction reads, and its other value operands."""
    if kind in _LOADS:
        return data[3], ()
    if kind in _STORES:
        return data[3], (data[1],)
    if kind == ATOMICRMW:
        return data[3], (data[5],)
    if kind == CMPXCHG:
        return data[3], (data[5], data[6])
    return None


def _index_step(op, right) -> tuple[int, int] | None:
    """(multiplier, added) where the operation is one that an address can do."""
    number = const_int_from_value(right)
    if number is None:
        return None
    if op == "add" or op == "sub":
        return 1, number if op == "add" else -number
    if op == "shl" and 1 <= number <= 3:
        return 1 << number, 0
    if op == "mul" and number in (2, 4, 8):
        return number, 0
    return None


def _use_counts(blocks, edge_uses) -> dict[int, int]:
    counts: dict[int, int] = {}
    for block in blocks:
        for operation in block.instructions:
            for value in operation.inputs:
                counts[value] = counts.get(value, 0) + 1
        for value in block.terminator_inputs:
            counts[value] = counts.get(value, 0) + 1
        for leave in block.exits:
            counts[leave.condition] = counts.get(leave.condition, 0) + 1
    for uses in edge_uses.values():
        for value in uses:
            counts[value] = counts.get(value, 0) + 1
    return counts


def _name_thread_words(kernel: IndexedFunctionKernel, blocks, counts, fixed, suffixes, absorbed, words):
    """Let memory instructions name the thread-local that they reach.

    FS:0 is the address of the thread's own block, and the linker knows how
    far from it a variable of the program lies: ``fs:name@TPOFF`` is the word
    at the address of the variable, which a program takes with
    llvm.threadlocal.address or with a constant step from the name. Only an
    address that nothing else takes needs no register then."""
    from . import self_backend_x86_64_linux as x64
    from .self_backend_x86_mir import _THREAD_LOCAL_ADDRESS, X86MIRBlock, X86MIRInstruction

    found: dict[int, tuple[int, str]] = {}
    for block in blocks:
        for position, operation in enumerate(block.instructions):
            if (operation.inputs or operation.result < 0 or operation.result in fixed
                    or (block.block_id, position) in suffixes):
                continue
            if operation.kind == GEP:
                _name, base_type, _type, pointer, indices = _interned_operands(
                    kernel.instruction_data_by_id(operation.instruction_id, block.block_id, position))
                offset = _constant_offset(base_type, indices) if x64.own_thread_local(pointer) else None
            elif operation.kind == CALL and operation.clobbers == 0:
                # Such a call writes no register, so few others get this far.
                data = kernel.instruction_data_by_id(operation.instruction_id, block.block_id, position)
                if data[2] not in _THREAD_LOCAL_ADDRESS or data[3] or len(data[4]) != 1:
                    continue
                pointer = data[4][0][1]
                offset = 0 if x64.own_thread_local(pointer) else None
            else:
                continue
            if offset is not None:
                found[operation.result] = operation.instruction_id, x64.thread_word(pointer, offset)
    if not found:
        return blocks
    reached: dict[int, int] = {}
    for block in blocks:
        for position, operation in enumerate(block.instructions):
            if any(value in found for value in operation.inputs):
                operand = _address_operand(operation.kind, _interned_operands(
                    kernel.instruction_data_by_id(operation.instruction_id, block.block_id, position)))
                if operand is not None and (block.block_id, position) not in suffixes:
                    value = kernel.value_id(operand[0])
                    if all(kernel.value_id(other) != value for other in operand[1]):
                        reached[value] = reached.get(value, 0) + 1
    for value, (instruction_id, word) in found.items():
        if reached.get(value, 0) == counts.get(value, 0):
            words[value] = word
            absorbed.add(instruction_id)
    if not words:
        return blocks
    changed = []
    for block in blocks:
        operations = []
        for old in block.instructions:
            if old.result in words:
                # No call any more, so nothing has to stay before it.
                operations.append(X86MIRInstruction(old.instruction_id, GEP, -1, (), 0, (), -1, False, False, ()))
            elif any(value in words for value in old.inputs):
                operations.append(X86MIRInstruction(
                    old.instruction_id, old.kind, old.result,
                    tuple(value for value in old.inputs if value not in words), old.clobbers, old.fixed_operands,
                    old.fixed_result, old.local_fixed_clobber, old.volatile,
                    tuple(hint for hint in old.hints if hint[0] not in words)))
            else:
                operations.append(old)
        changed.append(X86MIRBlock(
            block.block_id, tuple(operations), block.phi_defs, block.terminator_kind,
            block.terminator_inputs, block.successors, block.exits))
    return changed


def _where_refused(kernel: IndexedFunctionKernel, blocks, block, entered) -> set[int]:
    """The blocks that a function can reach where ``block`` was refused the entry: all, unless it asks at its end."""
    from .self_backend_x86_mir_layout import _condition

    test, _value = _condition(kernel, block) if block.terminator_kind == BR_COND else (None, None)
    if (test is None or test[0] not in ("ne", "eq") or str(test[4]) != "0"
            or kernel.value_id(str(test[3])) != entered):
        return {other.block_id for other in blocks}
    by_id = {other.block_id: other for other in blocks}
    reached: set[int] = set()
    waiting = [block.successors[1 if test[0] == "ne" else 0]]
    while waiting:
        place = waiting.pop()
        if place not in reached:
            reached.add(place)
            waiting.extend(by_id[place].successors)
    return reached


def _enter_and_leave_here(kernel: IndexedFunctionKernel, values, blocks, suffixes):
    """The blocks and the calls that enter or leave a frame where the function does all of them itself.

    The record is in the function's own frame, or there is none and the entry
    is only counted. An exit that calls the runtime would need what the
    entry's call answers, so either each of them is done here or none is.
    The runtime does nothing at an exit of a function that was refused at its
    entry, and this code does not ask: such a function must not leave.
    """
    from . import self_backend_x86_64_linux as x64
    from .self_backend_x86_mir import X86MIRBlock, X86MIRInstruction

    if x64._WINDOWS_ABI or x64._PIC_OBJECT:
        return blocks, frozenset()
    leaves: dict[int, tuple[int, ...]] = {}
    calls: set[int] = set()
    entering: list = []
    leaving: set[int] = set()
    for block in blocks:
        for position, operation in enumerate(block.instructions):
            if operation.kind != CALL:
                continue
            header = kernel.call_header(kernel.instruction_metadata_by_id(operation.instruction_id).second)
            callee = "" if header.third & 1 else kernel.call_texts[header.second]
            if callee != FRAME_ENTER and callee != FRAME_LEAVE:
                continue
            record = kernel.instruction_data_by_id(operation.instruction_id, block.block_id, position)[4][0][1]
            value = kernel.value_id(record)
            if (record != "null" and (value < 0 or not values[value].addressable)
                    or (block.block_id, position) in suffixes):
                return blocks, frozenset()
            calls.add(operation.instruction_id)
            if callee == FRAME_LEAVE:
                leaves[operation.instruction_id] = () if value < 0 else (value,)
                leaving.add(block.block_id)
            else:
                entering.append((block, operation.result))
    if not leaves:
        return blocks, frozenset(calls)
    for block, entered in entering:
        if not leaving.isdisjoint(_where_refused(kernel, blocks, block, entered)):
            return blocks, frozenset()
    changed = []
    for block in blocks:
        operations = tuple(
            X86MIRInstruction(old.instruction_id, CALL, -1, leaves[old.instruction_id], 0, (), -1, False, False, ())
            if old.instruction_id in leaves else old for old in block.instructions)
        changed.append(X86MIRBlock(
            block.block_id, operations, block.phi_defs, block.terminator_kind,
            block.terminator_inputs, block.successors, block.exits))
    return changed, frozenset(calls)


def _read_wide(kernel: IndexedFunctionKernel, blocks, counts, fixed, suffixes, absorbed, extensions, aliases):
    """Widen a number as it is read where it has other readers too, which take the low part of the wide one."""
    from .self_backend_x86_mir import X86MIRBlock, X86MIRInstruction

    reads: dict[int, int] = {}
    for block in blocks:
        for operation in block.instructions:
            for value in operation.inputs:
                reads[value] = reads.get(value, 0) + 1
    wider: dict[int, int] = {}
    for block in blocks:
        loaded: dict[int, tuple[int, int]] = {}
        for position, operation in enumerate(block.instructions):
            result = operation.result
            if result < 0 or result in fixed or (block.block_id, position) in suffixes:
                continue
            if operation.kind in _LOADS:
                # A reader on an edge or at the end of a block takes the number itself.
                if counts.get(result, 0) > 1 and reads.get(result, 0) == counts[result]:
                    loaded[result] = (position, operation.instruction_id)
            elif operation.kind == CAST and len(operation.inputs) == 1 and operation.inputs[0] in loaded:
                data = _interned_operands(kernel.instruction_data_by_id(operation.instruction_id, block.block_id, position))
                op, _name, source_type, _source, target_type = data
                if (op in ("zext", "sext") and source_type.is_int and source_type.width in (8, 16, 32)
                        and target_type.is_int and target_type.width == 64):
                    narrow = operation.inputs[0]
                    extensions[loaded.pop(narrow)[1]] = data
                    absorbed.add(operation.instruction_id)
                    aliases[narrow] = wider[narrow] = result
                    counts[result] = counts.get(result, 0) + counts[narrow] - 1
    if not wider:
        return blocks
    changed = []
    for block in blocks:
        operations = []
        for old in block.instructions:
            if old.instruction_id in absorbed:
                operations.append(X86MIRInstruction(old.instruction_id, old.kind, -1, (), 0, (), -1, False, False, ()))
            elif old.result in wider or any(value in wider for value in old.inputs):
                operations.append(X86MIRInstruction(
                    old.instruction_id, old.kind, wider.get(old.result, old.result),
                    tuple(wider.get(value, value) for value in old.inputs), old.clobbers, old.fixed_operands,
                    old.fixed_result, old.local_fixed_clobber, old.volatile,
                    tuple((wider.get(value, value), register) for value, register in old.hints)))
            else:
                operations.append(old)
        changed.append(X86MIRBlock(
            block.block_id, tuple(operations), block.phi_defs, block.terminator_kind,
            block.terminator_inputs, block.successors, block.exits))
    return changed


def select_x86_operands(kernel: IndexedFunctionKernel, values, blocks, edge_uses, pinned, suffixes, absorbed):
    """Return the blocks with absorbed operands and the selection record.

    ``absorbed``: the instructions that are part of others already."""
    from . import self_backend_x86_64_linux as x64
    from .self_backend_x86_mir import X86MIRBlock, X86MIRInstruction

    blocks, frame_calls = _enter_and_leave_here(kernel, values, blocks, suffixes)
    counts = _use_counts(blocks, edge_uses)
    fixed = set(pinned)
    addresses: dict[int, tuple] = {}
    index_forms: dict[int, tuple[str, int, int]] = {}
    extensions: dict[int, tuple] = {}
    masks: dict[int, tuple] = {}
    loads: dict[int, tuple] = {}
    updates: dict[int, tuple[str, str]] = {}
    aliases: dict[int, int] = {}
    thread_words: dict[int, str] = {}
    blocks = _name_thread_words(kernel, blocks, counts, fixed, suffixes, absorbed, thread_words)
    blocks = _read_wide(kernel, blocks, counts, fixed, suffixes, absorbed, extensions, aliases)
    selected_blocks = []
    for block in blocks:
        operations = list(block.instructions)

        def read(position):
            operation = operations[position]
            return _interned_operands(kernel.instruction_data_by_id(
                operation.instruction_id, block.block_id, position))

        def rewrite(position, *, result=None, inputs=None, hints=None):
            old = operations[position]
            operations[position] = X86MIRInstruction(
                old.instruction_id, old.kind, old.result if result is None else result,
                old.inputs if inputs is None else inputs, old.clobbers, old.fixed_operands,
                old.fixed_result, old.local_fixed_clobber, old.volatile,
                old.hints if hints is None else hints)

        def absorb(position):
            old = operations[position]
            absorbed.add(old.instruction_id)
            operations[position] = X86MIRInstruction(
                old.instruction_id, old.kind, -1, (), 0, (), -1, False, False, ())

        free = lambda position: (block.block_id, position) not in suffixes

        # Same bits under another type: position of the cast, its operand,
        # and how many uses this block has met before any call.
        casts: dict[int, tuple[int, int, int]] = {}
        call = -1
        for position, operation in enumerate(operations):
            for value in set(operation.inputs):
                if value in casts and call < casts[value][0]:
                    cast, source, seen = casts[value]
                    casts[value] = (cast, source, seen + operation.inputs.count(value))
            if operation.kind in (CALL, SYSCALL6):
                call = position
            elif operation.kind == CAST and operation.result >= 0 and operation.result not in fixed and free(position):
                op, _name, source_type, source, target_type = read(position)
                source_id = kernel.value_id(source)
                if (op in ("ptrtoint", "inttoptr") and source_id >= 0 and source_id not in fixed
                        and not values[source_id].addressable
                        and values[source_id].width == 8 and values[operation.result].width == 8):
                    casts[operation.result] = (position, source_id, 0)
        renamed: dict[int, int] = {}
        for value, (position, source, seen) in casts.items():
            if seen and seen == counts.get(value, 0):
                source = renamed.get(source, source)
                renamed[value] = source
                aliases[value] = source
                counts[source] = counts.get(source, 0) + seen - 1
                absorb(position)
        if renamed:
            for position, operation in enumerate(operations):
                if any(value in renamed for value in operation.inputs):
                    rewrite(position, inputs=tuple(renamed.get(value, value) for value in operation.inputs),
                            hints=tuple((renamed.get(value, value), register) for value, register in operation.hints))
        resolve = lambda name: aliases.get(kernel.value_id(name), kernel.value_id(name))
        # Values that an address can compute, and the addresses that have them
        # as their index with no call between.
        steps: dict[int, tuple[int, str, int, int, int]] = {}
        index_uses: dict[int, list[int]] = {}
        calls_before: list[int] = []
        last_call = -1
        for position, operation in enumerate(operations):
            calls_before.append(last_call)
            kind = operation.kind
            result = operation.result
            if kind in (CALL, SYSCALL6):
                last_call = position
            elif kind == GEP and result >= 0 and free(position):
                _name, base_type, _pointer_type, pointer, indices = read(position)
                if (len(indices) == 1 and indices[0][0].is_int and indices[0][0].width == 64
                        and base_type.slot_size in (1, 2, 4, 8)):
                    index = resolve(indices[0][1])
                    if index in steps and resolve(pointer) != index:
                        index_uses.setdefault(index, []).append(position)
                        index_forms[operation.instruction_id] = (indices[0][1], base_type.slot_size, 0)
            elif kind == BINOP and result >= 0 and result not in fixed and free(position):
                op, _name, value_type, left, right = read(position)
                left_id = resolve(left)
                if value_type.is_int and value_type.width == 64 and left_id >= 0 and left_id not in fixed:
                    step = _index_step(op, right)
                    if step is not None:
                        steps[result] = (position, left, left_id, step[0], step[1])
        for value in reversed(tuple(steps)):
            position, left, left_id, multiplier, added = steps[value]
            positions = index_uses.get(value, [])
            if not positions or len(positions) != counts.get(value, 0):
                continue
            forms = []
            for use in positions:
                _index, scale, displacement = index_forms[operations[use].instruction_id]
                displacement += added * scale
                if (calls_before[use] >= position or scale * multiplier > 8
                        or not -2147483648 <= displacement <= 2147483647):
                    break
                forms.append((left, scale * multiplier, displacement))
            if len(forms) != len(positions):
                continue
            for use, form in zip(positions, forms):
                index_forms[operations[use].instruction_id] = form
                rewrite(use, inputs=tuple(left_id if old == value else old for old in operations[use].inputs))
            if left_id in steps:
                index_uses.setdefault(left_id, []).extend(positions)
            counts[left_id] = counts.get(left_id, 0) + len(positions) - 1
            absorb(position)
        # value ID -> position of its definition, for the kinds this pass moves.
        geps: dict[int, tuple] = {}
        gep_uses: dict[int, list[int]] = {}
        loaded: dict[int, int] = {}
        masked: dict[int, tuple] = {}
        last_call = -1
        for position, operation in enumerate(operations):
            kind = operation.kind
            result = operation.result
            for value in operation.inputs:
                if value in geps:
                    data = read(position)
                    operand = _address_operand(kind, data)
                    if (operand is not None and last_call < geps[value][0] and free(position)
                            and resolve(operand[0]) == value
                            and all(resolve(other) != value for other in operand[1])):
                        gep_uses.setdefault(value, []).append(position)
            if kind in (CALL, SYSCALL6):
                last_call = position
            elif kind == GEP and result >= 0 and result not in fixed and free(position):
                data = read(position)
                _name, base_type, _pointer_type, pointer, indices = data
                base = resolve(pointer)
                known = pointer.startswith("@") and x64._tls_global(pointer) is None
                if known or base >= 0 and base != result and values[base].width == 8:
                    bases = () if known else (base,)
                    form = index_forms.get(operation.instruction_id)
                    if form is not None:
                        geps[result] = (position, data, (*bases, resolve(form[0])))
                    elif _constant_offset(base_type, indices) is not None:
                        if not known:
                            geps[result] = (position, data, bases)
                    elif (len(indices) == 1 and indices[0][0].is_int and indices[0][0].width == 64
                            and base_type.slot_size in (1, 2, 4, 8)):
                        index = resolve(indices[0][1])
                        if index >= 0:
                            geps[result] = (position, data, (*bases, index))
        for value, positions in gep_uses.items():
            if len(positions) != counts.get(value, 0):
                continue
            position, data, operands = geps[value]
            for use in positions:
                inputs = []
                for old in operations[use].inputs:
                    inputs.extend(operands if old == value else (old,))
                rewrite(use, inputs=tuple(inputs))
                addresses[operations[use].instruction_id] = data
                form = index_forms.get(operations[position].instruction_id)
                if form is not None:
                    index_forms[operations[use].instruction_id] = form
            for operand in operands:
                counts[operand] = counts.get(operand, 0) + len(positions) - 1
            absorb(position)

        def place(position):
            """What the address of a memory instruction is made of."""
            instruction = operations[position].instruction_id
            data = addresses.get(instruction)
            if data is None:
                pointer = _address_operand(operations[position].kind, read(position))[0]
                # Two values can be the address of one thread-local.
                pointer = thread_words.get(kernel.value_id(pointer), pointer)
                return resolve(pointer), pointer if resolve(pointer) < 0 else "", -1, 0, 0
            _name, base_type, _pointer_type, pointer, indices = data
            base = resolve(pointer)
            name = pointer if base < 0 else ""
            form = index_forms.get(instruction)
            if form is not None:
                return base, name, resolve(form[0]), form[1], form[2]
            offset = _constant_offset(base_type, indices)
            if offset is not None:
                return base, name, -1, 0, offset
            return base, name, resolve(indices[0][1]), base_type.slot_size, 0

        def stays(load, position):
            """Whether the load can be done at a later position. An acquiring one also stays before every later read."""
            barriers = _WRITES if operations[load].kind == LOAD else _WRITES + _LOADS
            return not operations[load].volatile and not any(
                operations[index].kind in barriers for index in range(load + 1, position))

        # Numbers that are widened as they are read and have one reader: value ID -> position.
        widened: dict[int, int] = {}
        changed: dict[int, tuple[int, int, str, str]] = {}
        for position, operation in enumerate(operations):
            kind = operation.kind
            result = operation.result
            if kind in _LOADS:
                if result >= 0 and result not in fixed and free(position):
                    if counts.get(result, 0) == 1 and operation.instruction_id not in extensions:
                        loaded[result] = position
                continue
            if kind in _STORES:
                data = read(position)
                value = resolve(data[1])
                if value not in changed or operation.volatile or (kind == STORE_ATOMIC and data[4] == "seq_cst"):
                    continue
                source, load, op, other = changed[value]
                if place(load) != place(position) or not stays(load, position):
                    continue
                other_id = resolve(other)
                updates[operation.instruction_id] = (op, other)
                rewrite(position, inputs=tuple(old for old in operation.inputs if old != value)
                        + ((other_id,) if other_id >= 0 else ()))
                absorb(load)
                absorb(source)
                continue
            if kind == CAST and result >= 0 and result not in fixed and free(position):
                data = read(position)
                op, _name, source_type, source, target_type = data
                source_id = resolve(source)
                if (op in ("zext", "sext") and source_id in loaded and source_type.is_int
                        and source_type.width in (8, 16, 32) and target_type.is_int
                        and target_type.width in (32, 64) and source_type.width < target_type.width):
                    load = loaded.pop(source_id)
                    extensions[operations[load].instruction_id] = data
                    rewrite(load, result=result)
                    absorb(position)
                    if counts.get(result, 0) == 1:
                        widened[result] = load
                continue
            if kind == BINOP and result >= 0 and result not in fixed and counts.get(result, 0) == 1:
                data = read(position)
                op, _name, value_type, left, right = data
                if op in _IN_PLACE and value_type.is_int and value_type.width in (8, 16, 32, 64) and free(position):
                    left_id, right_id = resolve(left), resolve(right)
                    if left_id in loaded and left_id != right_id:
                        changed[result] = (position, loaded[left_id], op, right)
                    elif op != "sub" and right_id in loaded and left_id != right_id:
                        changed[result] = (position, loaded[right_id], op, left)
                mask = const_int_from_value(right)
                if (op == "and" and value_type.is_int and value_type.width in (8, 16, 32, 64)
                        and mask is not None and free(position) and kernel.value_id(left) >= 0):
                    mask &= (1 << value_type.width) - 1
                    if mask:
                        masked[result] = (position, value_type, left, mask)
                continue
            if kind != ICMP or result < 0:
                continue
            data = read(position)
            predicate, _name, value_type, left, right = data
            left_id = resolve(left)
            if left_id in masked and predicate in ("eq", "ne"):
                source, mask_type, operand, mask = masked[left_id]
                compared = const_int_from_value(right)
                if compared is not None:
                    compared &= (1 << value_type.width) - 1
                    # One bit: equal to the bit is the same as not zero.
                    if compared == mask and mask & (mask - 1) == 0:
                        predicate = "ne" if predicate == "eq" else "eq"
                        compared = 0
                    if compared == 0:
                        operand_id = resolve(operand)
                        masks[operation.instruction_id] = (mask_type, operand, mask, predicate)
                        rewrite(position, inputs=(operand_id,))
                        absorb(source)
                        load = loaded.get(operand_id, widened.get(operand_id, -1))
                        if load >= 0 and mask < 1 << min(31, read(load)[1].width) and stays(load, position):
                            # The bits are tested where they are, and widening the number has not changed them.
                            load_id = operations[load].instruction_id
                            loads[operation.instruction_id] = (load_id, _interned_operands(
                                kernel.instruction_data_by_id(load_id, block.block_id, load)))
                            rewrite(position, inputs=operations[load].inputs)
                            absorb(load)
                            loaded.pop(operand_id, None)
                            widened.pop(operand_id, None)
                continue
            if (left_id in loaded and left_id != resolve(right)
                    and (value_type.is_ptr or value_type.width in (8, 16, 32, 64))):
                load = loaded[left_id]
                if not stays(load, position):
                    continue
                del loaded[left_id]
                other = tuple(value for value in operation.inputs if value != left_id)
                loads[operation.instruction_id] = (operations[load].instruction_id, _interned_operands(
                    kernel.instruction_data_by_id(operations[load].instruction_id, block.block_id, load)))
                rewrite(position, inputs=operations[load].inputs + other)
                absorb(load)
        selected_blocks.append(X86MIRBlock(
            block.block_id, tuple(operations), block.phi_defs, block.terminator_kind,
            block.terminator_inputs, block.successors, block.exits))
    if not absorbed and not frame_calls:
        return blocks, EMPTY_SELECTION
    return selected_blocks, X86MIRSelection(
        frozenset(absorbed), addresses, index_forms, extensions, masks, loads, updates, aliases, thread_words, frame_calls)
