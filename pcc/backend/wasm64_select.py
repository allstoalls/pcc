"""Instruction selection of one pcc IR function for the owned wasm64 target.

A pure value with one use in its own block is written where it is used, on the
WebAssembly operand stack; every other value gets a local. Fixed allocas,
large aggregates and outgoing variadic arguments live in a frame of linear
memory below the ``__stack_pointer`` global.
"""

from __future__ import annotations

from . import BackendUnavailable
from .self_backend_call_flags import CALL_FLAG_REQUIRED_TAIL
from .self_backend_ir import ParsedFunction, ParsedInstr, TypeDesc, _align_to
from .self_backend_kernel import get_indexed_function_kernel
from .self_backend_literals import const_int_from_value
from .self_backend_parse import split_top_level, strip_typed_initializer
from .self_backend_parse import decode_llvm_c_string, decode_value_token
from .self_backend_unwind import (
    ENTER, LANDING, LINE, PREFIX as UNWIND_PREFIX, SITE, line_number, require_enter_operands, site_number,
)
from .wasm64_cfg import (
    BRANCH, EXIT, GOTO, SWITCH, FlowEdge, FlowGraph, emit_structured, make_reducible,
)
from .wasm64_encode import (
    EXCEPTION_SIGNATURE, EXCEPTION_TAG, F32, F32_BINARY, F32_COMPARE, F32_UNARY, F64, F64_BINARY, F64_COMPARE, F64_UNARY,
    I32, I32_BINARY, I32_COMPARE, I32_EQZ, I32_EXTEND16_S, I32_EXTEND8_S, I32_WRAP_I64,
    I64, I64_BINARY, I64_COMPARE, I64_EQZ,
    I64_EXTEND_I32_S, I64_EXTEND_I32_U, OP_BLOCK, OP_BR, OP_BR_IF, OP_BR_TABLE, OP_CALL,
    OP_CALL_INDIRECT, OP_DROP, OP_END, OP_F32_CONST, OP_F64_CONST, OP_GLOBAL_GET,
    OP_GLOBAL_SET, OP_I32_CONST, OP_I64_CONST, OP_IF, OP_LOCAL_GET, OP_LOCAL_SET,
    OP_LOCAL_TEE, OP_LOOP, OP_RETURN, OP_RETURN_CALL, OP_RETURN_CALL_INDIRECT, OP_SELECT,
    OP_THROW, OP_TRY_TABLE,
    OP_UNREACHABLE, R_FUNCTION_INDEX_LEB, R_GLOBAL_INDEX_LEB, R_MEMORY_ADDR_SLEB64,
    R_TABLE_INDEX_SLEB64, R_TABLE_NUMBER_LEB, R_TYPE_INDEX_LEB, FUNCTION_TABLE,
    STACK_POINTER, UNWIND_ENDED, VOID_BLOCK, local_declarations, padded_sleb, padded_uleb, signed_value,
    sleb, uleb,
)
from .wasm64_types import INT1, INT32, INT64, POINTER, VARIADIC_SLOT, is_aggregate, scalar_code
from .wide_float import encode_float_bits

_PURE_KINDS = frozenset(("binop", "icmp", "fcmp", "fbinop", "fneg", "cast", "gep", "select"))
_MEMORY_WRITERS = frozenset(("store", "store_atomic", "atomicrmw", "cmpxchg", "call", "syscall6", "va_arg"))
_MAX_INLINE_DEPTH = 40
_ZERO_TOKENS = frozenset(("null", "poison", "undef", "false", "zeroinitializer"))
_SAME_BITS_CASTS = frozenset(("bitcast", "ptrtoint", "inttoptr", "zext", "addrspacecast"))
UMULH_HELPER = "__pcc_wasm64_umulh"
# The JavaScript host's one system call: a Linux x86-64 number and six words.
SYSCALL = "pcc_host_syscall"
SYSCALL_SIGNATURE = ((I64,) * 7, (I64,))


def instruction_destination(instr: ParsedInstr) -> str | None:
    kind = instr.kind
    data = instr.data
    if kind in ("binop", "icmp", "fcmp", "fbinop", "cast"):
        return data[1]
    if kind in ("store", "store_atomic", "fence"):
        return None
    return data[0]


def instruction_result_type(instr: ParsedInstr) -> TypeDesc | None:
    kind = instr.kind
    data = instr.data
    if kind == "alloca":
        return POINTER
    if kind in ("binop", "fbinop"):
        return data[2]
    if kind in ("icmp", "fcmp"):
        if data[2].is_array:
            return TypeDesc("array", count=data[2].count, elem=INT1)
        return INT1
    if kind == "cast":
        return data[4]
    if kind == "gep":
        return POINTER
    if kind == "extractvalue":
        return data[4]
    if kind == "extractelement":
        return data[4]
    if kind == "atomicrmw":
        return data[4]
    if kind == "va_arg":
        return data[3]
    if kind == "syscall6":
        return INT64
    if kind in ("store", "store_atomic", "fence"):
        return None
    return data[1]


def instruction_operands(instr: ParsedInstr) -> list[tuple[TypeDesc, str]]:
    kind = instr.kind
    data = instr.data
    if kind in ("binop", "icmp", "fcmp", "fbinop"):
        return [(data[2], data[3]), (data[2], data[4])]
    if kind == "cast":
        return [(data[2], data[3])]
    if kind in ("load", "load_atomic"):
        return [(POINTER, data[3])]
    if kind in ("store", "store_atomic"):
        return [(POINTER, data[3]), (data[0], data[1])]
    if kind == "gep":
        return [(POINTER, data[3])] + [(index[0], index[1]) for index in data[4]]
    if kind == "call":
        operands = [(arg[0], arg[1]) for arg in data[4]]
        if data[3]:
            operands.append((POINTER, data[2]))
        return operands
    if kind == "select":
        return [(data[1], data[3]), (data[1], data[4]), (INT1, data[2])]
    if kind in ("freeze", "fneg"):
        return [(data[1], data[2])]
    if kind == "extractvalue":
        return [(data[1], data[2])]
    if kind == "insertvalue":
        return [(data[1], data[2]), (data[3], data[4])]
    if kind == "extractelement":
        return [(data[1], data[2]), (INT64, data[3])]
    if kind == "insertelement":
        return [(data[1], data[2]), (data[3], data[4]), (INT64, data[5])]
    if kind == "shufflevector":
        return [(data[1], data[2]), (data[1], data[3])]
    if kind == "atomicrmw":
        return [(POINTER, data[3]), (data[4], data[5])]
    if kind == "cmpxchg":
        return [(POINTER, data[3]), (data[4], data[5]), (data[4], data[6])]
    if kind == "va_arg":
        return [(POINTER, data[2])]
    if kind == "syscall6":
        return [(INT64, value) for value in data[1]]
    if kind in ("alloca", "fence"):
        return []
    raise BackendUnavailable("wasm64 does not know instruction " + kind)


def takes_variadic_arguments(func: ParsedFunction) -> bool:
    """Whether a definition reads an argument area.

    C writes ``int f() {}`` for a function without parameters and the IR
    prints it as variadic. Only a body that starts a va_list is.
    """
    if not func.is_vararg or func.args:
        return func.is_vararg
    kernel = get_indexed_function_kernel(func)
    blocks = kernel.materialize_legacy_blocks(func)
    func.blocks = []
    func.block_map = {}
    return any(instr.kind == "call" and str(instr.data[2]).startswith("llvm.va_start")
               for block in blocks for instr in block.instructions)


class FunctionCode:
    """The finished body: bytes after the size field, with relocations into them."""

    def __init__(self, body: bytes, relocations: list[tuple[int, int, str, int]]) -> None:
        self.body = body
        self.relocations = relocations


class FunctionEmitter:
    def __init__(self, module, func: ParsedFunction) -> None:
        self.module = module
        self.layouts = module.layouts
        self.func = func
        self.code = bytearray()
        # (offset, relocation type, symbol or type key, addend)
        self.relocations: list[tuple[int, int, str, int]] = []
        self.local_types: list[int] = []
        self.locals: dict[str, list[int]] = {}
        self.aliases: dict[str, str] = {}
        self.parts_of: dict[str, list[str]] = {}
        self.definitions: dict[str, ParsedInstr] = {}
        self.definition_block: dict[str, int] = {}
        self.definition_index: dict[str, int] = {}
        self.types: dict[str, TypeDesc] = {}
        self.uses: dict[str, int] = {}
        self.inlined: dict[str, bool] = {}
        self.allocas: dict[str, int] = {}
        self.memory_slots: dict[str, int] = {}
        self.frame_size = 0
        self.variadic_area = 0
        self.uses_frame = False
        self.dynamic_stack = False
        self.frame_local = -1
        self.variadic_local = -1
        self.result_local = -1
        self.last_set_end = -1
        self.last_set_start = -1
        self.last_set_local = -1
        self.single_read = False
        self.free_temporaries: dict[int, list[int]] = {}
        self.route_locals: dict[int, int] = {}
        self.phi_columns: dict[int, list[tuple[str, TypeDesc, dict[str, str]]]] = {}
        self.finished_tail = False
        # The site of the next call and the local that its landing reads.
        self.unwind_site = 0
        self.unwind_local = -1
        kernel = get_indexed_function_kernel(func)
        self.blocks = kernel.materialize_legacy_blocks(func)
        self.required_tails: set[tuple[int, int]] = set()
        for block_id, block in enumerate(self.blocks):
            for index in range(len(block.instructions)):
                if block.instructions[index].kind != "call":
                    continue
                call_id = kernel.instruction_call_id(block_id, index)
                if kernel.call_flags(call_id) & CALL_FLAG_REQUIRED_TAIL:
                    self.required_tails.add((block_id, index))
        self.instructions: list[list[ParsedInstr]] = [
            [block.instructions[index] for index in range(len(block.instructions))]
            for block in self.blocks
        ]
        self.block_ids = {block.name: index for index, block in enumerate(self.blocks)}
        func.blocks = []
        func.block_map = {}

    # Byte output

    def unavailable(self, reason: str) -> BackendUnavailable:
        return BackendUnavailable("wasm64 self backend: " + reason + " in @" + self.func.name)

    def op(self, opcode: int) -> None:
        self.code.append(opcode)

    def extended(self, prefix: int, number: int) -> None:
        self.code.append(prefix)
        self.code.extend(uleb(number))

    def i32_const(self, value: int) -> None:
        self.code.append(OP_I32_CONST)
        self.code.extend(sleb(signed_value(value, 32)))

    def i64_const(self, value: int) -> None:
        self.code.append(OP_I64_CONST)
        self.code.extend(sleb(signed_value(value, 64)))

    def constant(self, value: int, code: int) -> None:
        if code == I64:
            self.i64_const(value)
        else:
            self.i32_const(value)

    def relocated(self, opcode: int, relocation: int, symbol: str, addend: int = 0) -> None:
        self.code.append(opcode)
        self.relocation(relocation, symbol, addend)

    def relocation(self, relocation: int, symbol: str, addend: int = 0) -> None:
        self.relocations.append((len(self.code), relocation, symbol, addend))
        if relocation in (R_MEMORY_ADDR_SLEB64, R_TABLE_INDEX_SLEB64):
            self.code.extend(padded_sleb(0, 10))
        else:
            self.code.extend(padded_uleb(0, 5))

    def raw_get(self, local: int) -> None:
        self.code.append(OP_LOCAL_GET)
        self.code.extend(uleb(local))

    def local_get(self, local: int) -> None:
        if self.last_set_end == len(self.code) and self.last_set_local == local:
            # A value written just above is still on top of the stack.
            del self.code[self.last_set_start:]
            self.last_set_end = -1
            if not self.single_read:
                self.code.append(OP_LOCAL_TEE)
                self.code.extend(uleb(local))
            return
        self.raw_get(local)

    def local_set(self, local: int, single_read: bool = False) -> None:
        self.last_set_start = len(self.code)
        self.code.append(OP_LOCAL_SET)
        self.code.extend(uleb(local))
        self.last_set_end = len(self.code)
        self.last_set_local = local
        self.single_read = single_read

    def local_tee(self, local: int) -> None:
        self.code.append(OP_LOCAL_TEE)
        self.code.extend(uleb(local))

    def new_local(self, code: int) -> int:
        self.local_types.append(code)
        return len(self.local_types) - 1

    def temporary(self, code: int) -> int:
        free = self.free_temporaries.get(code)
        if free:
            return free.pop()
        return self.new_local(code)

    def release(self, local: int) -> None:
        self.free_temporaries.setdefault(self.local_types[local], []).append(local)

    # Value names

    def resolve(self, value: str) -> str:
        while value in self.aliases:
            value = self.aliases[value]
        return value

    def is_value(self, value: str) -> bool:
        return value in self.types

    def parts(self, value: str, type_desc: TypeDesc) -> list[str]:
        """One scalar token for each leaf of a value that is not in memory."""
        if not is_aggregate(type_desc):
            return [self.resolve(value)]
        value = self.resolve(value)
        known = self.parts_of.get(value)
        if known is not None:
            return known
        leaves = self.layouts.leaves(type_desc)
        if leaves is None:
            raise self.unavailable("a memory aggregate has no separate parts")
        if not self.is_value(value):
            result: list[str] = []
            self._constant_parts(value, type_desc, result)
            return result
        instr = self.definitions.get(value)
        if instr is not None and instr.kind == "insertvalue":
            data = instr.data
            result = list(self.parts(data[2], data[1]))
            start, count = self._leaf_range(data[1], data[6], data[3])
            result[start:start + count] = self.parts(data[4], data[3])
        elif instr is not None and instr.kind == "insertelement" and self._lane(instr.data[5]) >= 0:
            data = instr.data
            result = list(self.parts(data[2], data[1]))
            lane = self._lane(data[5])
            if lane < len(result):
                result[lane:lane + 1] = self.parts(data[4], data[3])
        elif instr is not None and instr.kind == "shufflevector":
            result = self._shuffled_parts(instr)
        elif instr is not None and instr.kind == "freeze":
            result = self.parts(instr.data[2], instr.data[1])
        elif (instr is not None and instr.kind == "extractvalue"
                and self.layouts.leaves(instr.data[1]) is not None):
            data = instr.data
            start, count = self._leaf_range(data[1], data[5], data[4])
            result = self.parts(data[2], data[1])[start:start + count]
        else:
            result = ["leaf:" + str(index) + ":" + value for index in range(len(leaves))]
        self.parts_of[value] = result
        return result

    def _lane(self, token: str) -> int:
        value = const_int_from_value(token)
        return -1 if value is None or value < 0 else value

    def _shuffled_parts(self, instr: ParsedInstr) -> list[str]:
        _dest, result_type, lhs, rhs, mask_type, mask = instr.data
        source = self._shuffle_source_type(instr)
        left = self.parts(lhs, source)
        right = self.parts(rhs, source)
        lanes: list[str] = []
        self._constant_parts(mask, mask_type, lanes)
        result: list[str] = []
        for lane_text in lanes:
            lane = 0 if lane_text in _ZERO_TOKENS else int(lane_text)
            joined = left + right
            result.append(joined[lane] if lane < len(joined) else "undef")
        return result

    def _shuffle_source_type(self, instr: ParsedInstr) -> TypeDesc:
        for token in (instr.data[2], instr.data[3]):
            if self.is_value(token):
                return self.types[token]
        return instr.data[1]

    def _leaf_range(self, whole: TypeDesc, offset: int, member: TypeDesc) -> tuple[int, int]:
        leaves = self.layouts.leaves(whole)
        inner = self.layouts.leaves(member)
        assert leaves is not None and inner is not None
        start = 0
        while start < len(leaves) and leaves[start][0] < offset:
            start += 1
        return start, len(inner)

    def _constant_parts(self, value: str, type_desc: TypeDesc, out: list[str]) -> None:
        text = value.strip()
        if not is_aggregate(type_desc):
            context = self.func.type_context
            out.append(decode_value_token(text, type_context=context))
            return
        if text in _ZERO_TOKENS:
            leaves = self.layouts.leaves(type_desc)
            assert leaves is not None
            out.extend("0" if leaf.is_int else "null" if leaf.is_ptr else "0.0" for _offset, leaf in leaves)
            return
        if text.startswith('c"'):
            out.extend(str(byte) for byte in decode_llvm_c_string(text))
            return
        if text[:1] not in "{[<" or not text:
            raise self.unavailable("unknown aggregate constant " + repr(value))
        items = split_top_level(text[1:-1].strip()) if text[1:-1].strip() else []
        members = [type_desc.elem] * type_desc.count if type_desc.is_array else list(type_desc.fields)
        if len(items) != len(members):
            raise self.unavailable("malformed aggregate constant " + repr(value))
        for item, member in zip(items, members):
            self._constant_parts(
                strip_typed_initializer(item, type_context=self.func.type_context), member, out,
            )

    # Analysis

    def _collect(self) -> None:
        for block_id, block in enumerate(self.blocks):
            for phi in block.phis:
                self.types[phi.dest] = phi.type
                self.definition_block[phi.dest] = block_id
            for index, instr in enumerate(self.instructions[block_id]):
                dest = instruction_destination(instr)
                if dest is None:
                    continue
                result_type = instruction_result_type(instr)
                if result_type is None or result_type.is_void:
                    continue
                self.types[dest] = result_type
                self.definitions[dest] = instr
                self.definition_block[dest] = block_id
                self.definition_index[dest] = index

    def _is_symbolic(self, value: str) -> bool:
        return self.is_value(value) or value.startswith(("@", "gep0:", "gepconst:"))

    def _find_aliases(self) -> None:
        """Values that need no instruction: same bits, or a part of another."""
        for instructions in self.instructions:
            for instr in instructions:
                kind = instr.kind
                data = instr.data
                if kind == "cast" and data[0] in _SAME_BITS_CASTS and not is_aggregate(data[2]):
                    source = data[2]
                    target = data[4]
                    if is_aggregate(target) or not self._is_symbolic(data[3]):
                        continue
                    if scalar_code(source) != scalar_code(target):
                        continue
                    if data[0] in ("ptrtoint",) and target.width != 64:
                        continue
                    self.aliases[data[1]] = data[3]
                elif kind == "freeze" and not is_aggregate(data[1]):
                    self.aliases[data[0]] = data[2]
                elif kind == "call" and data[0] is not None and data[2] in (
                    "llvm.threadlocal.address", "llvm.threadlocal.address.p0",
                ) and self._is_symbolic(data[4][0][1]):
                    self.aliases[data[0]] = data[4][0][1]
        for instructions in self.instructions:
            for instr in instructions:
                kind = instr.kind
                data = instr.data
                if kind == "icmp" and data[0] == "ne" and data[4] == "0" and data[2].is_int:
                    source = self.resolve(data[3])
                    known = self.types.get(source)
                    if known is not None and known.is_int and known.width == 1:
                        self.aliases[data[1]] = data[3]
        for instructions in self.instructions:
            for instr in instructions:
                data = instr.data
                if instr.kind == "extractvalue" and not is_aggregate(data[4]):
                    if self.layouts.leaves(data[1]) is None:
                        continue
                    start, _count = self._leaf_range(data[1], data[5], data[4])
                    self.aliases[data[0]] = self.parts(data[2], data[1])[start]
                elif instr.kind == "extractelement" and self._lane(data[3]) >= 0:
                    if self.layouts.leaves(data[1]) is None:
                        continue
                    lanes = self.parts(data[2], data[1])
                    lane = self._lane(data[3])
                    self.aliases[data[0]] = lanes[lane] if lane < len(lanes) else "undef"

    def _needs_no_code(self, dest: str | None, instr: ParsedInstr) -> bool:
        """Whether other values stand for this instruction's result."""
        if dest is None:
            return False
        if dest in self.aliases:
            return True
        kind = instr.kind
        if kind in ("insertvalue", "shufflevector", "freeze", "insertelement", "extractvalue"):
            result_type = self.types[dest]
            if not is_aggregate(result_type) or self.layouts.leaves(result_type) is None:
                return False
            if kind == "extractvalue":
                return self.layouts.leaves(instr.data[1]) is not None
            if kind == "insertelement":
                return self._lane(instr.data[5]) >= 0
            return True
        return False

    def value_tokens(self, value: str, type_desc: TypeDesc) -> list[str]:
        """The names whose local, memory slot or expression a use reads."""
        if self.layouts.in_memory(type_desc):
            return [self.resolve(value)]
        out: list[str] = []
        for part in self.parts(value, type_desc):
            part = self.resolve(part)
            if part.startswith("leaf:"):
                part = part.split(":", 2)[2]
            out.append(part)
        return out

    def _terminator_operands(self, block_id: int) -> list[tuple[TypeDesc, str]]:
        terminator = self.blocks[block_id].terminator
        if terminator is None:
            return []
        if terminator.kind == "br_cond":
            return [(INT1, terminator.data[0])]
        if terminator.kind in ("ret", "switch"):
            return [(terminator.data[0], terminator.data[1])]
        return []

    def _plan_values(self) -> None:
        successors_phis: list[list[tuple[TypeDesc, str]]] = [[] for _block in self.blocks]
        for block in self.blocks:
            for phi in block.phis:
                for incoming in phi.incoming:
                    source = self.block_ids.get(incoming.label)
                    if source is not None:
                        successors_phis[source].append((phi.type, incoming.value))
        # Every place that reads a value: (block, position); a position past
        # the instructions is the terminator, one more is the outgoing edge.
        reads: dict[str, list[tuple[int, int]]] = {}
        dead: set[tuple[int, int]] = set()

        def note(type_desc: TypeDesc, value: str, block_id: int, position: int) -> None:
            for token in self.value_tokens(value, type_desc):
                if token in self.types:
                    reads.setdefault(token, []).append((block_id, position))

        for block_id, instructions in enumerate(self.instructions):
            for index, instr in enumerate(instructions):
                if self._needs_no_code(instruction_destination(instr), instr):
                    continue
                for type_desc, value in instruction_operands(instr):
                    note(type_desc, value, block_id, index)
            for type_desc, value in self._terminator_operands(block_id):
                note(type_desc, value, block_id, len(instructions))
            for type_desc, value in successors_phis[block_id]:
                note(type_desc, value, block_id, len(instructions) + 1)
        # Remove the reads of pure values nobody reads, to the fixed point.
        work = [name for name in self.definitions if name not in reads]
        while work:
            name = work.pop()
            instr = self.definitions[name]
            place = (self.definition_block[name], self.definition_index[name])
            if place in dead or not self._removable(instr) or self._needs_no_code(name, instr):
                continue
            dead.add(place)
            for type_desc, value in instruction_operands(instr):
                for token in self.value_tokens(value, type_desc):
                    if token in reads and place in reads[token]:
                        reads[token].remove(place)
                        if not reads[token]:
                            del reads[token]
                            if token in self.definitions:
                                work.append(token)
        self.dead = dead
        self.uses = {name: len(places) for name, places in reads.items()}
        roots: list[list[int]] = []
        for block_id, instructions in enumerate(self.instructions):
            count = len(instructions)
            writers = [0] * (count + 3)
            for index, instr in enumerate(instructions):
                writes = instr.kind in _MEMORY_WRITERS or instr.kind == "fence"
                writers[index + 1] = writers[index] + (1 if writes else 0)
            writers[count + 1] = writers[count]
            writers[count + 2] = writers[count]
            root = list(range(count + 2))
            depth = [0] * (count + 2)
            index = count - 1
            while index >= 0:
                instr = instructions[index]
                dest = instruction_destination(instr)
                if dest is not None and dest in reads and dest not in self.aliases:
                    places = reads[dest]
                    if len(places) == 1 and places[0][0] == block_id and self._inlinable(instr):
                        user = places[0][1]
                        target = root[user]
                        moves = instr.kind != "load" or (
                            target <= count and writers[target] == writers[index])
                        if moves and depth[user] < _MAX_INLINE_DEPTH:
                            root[index] = target
                            depth[index] = depth[user] + 1
                            self.inlined[dest] = True
                index -= 1
            roots.append(root)
        self._assign_locals(reads, roots)

    def _removable(self, instr: ParsedInstr) -> bool:
        if instr.kind in _PURE_KINDS or instr.kind in (
            "extractvalue", "extractelement", "insertvalue", "insertelement", "shufflevector", "freeze",
        ):
            return True
        return instr.kind == "load" and not instr.is_volatile

    def _inlinable(self, instr: ParsedInstr) -> bool:
        result_type = instruction_result_type(instr)
        if result_type is None or is_aggregate(result_type):
            return False
        if instr.kind == "load":
            return not instr.is_volatile
        if instr.kind == "cast" and is_aggregate(instr.data[2]):
            return False
        if instr.kind == "select" and is_aggregate(self.types.get(instr.data[2], INT1)):
            return False
        return instr.kind in _PURE_KINDS

    def _value_codes(self, name: str) -> list[int]:
        leaves = self.layouts.leaves(self.types[name])
        assert leaves is not None
        return [scalar_code(leaf) for _offset, leaf in leaves]

    def _assign_locals(self, reads: dict[str, list[tuple[int, int]]], roots: list[list[int]]) -> None:
        dedicated: list[str] = []
        expiry: list[dict[int, list[str]]] = [{} for _block in self.blocks]
        shared: set[str] = set()
        for block in self.blocks:
            for phi in block.phis:
                if self.layouts.in_memory(phi.type):
                    self.memory_slots[phi.dest] = self.reserve(phi.type.slot_size, phi.type.align)
                else:
                    dedicated.append(phi.dest)
        for name, instr in self.definitions.items():
            if name not in reads or name in self.inlined or name in self.aliases:
                continue
            if instr.kind == "alloca" or self._needs_no_code(name, instr):
                continue
            if self.layouts.in_memory(self.types[name]):
                continue
            block_id = self.definition_block[name]
            last = -1
            for reader_block, position in reads[name]:
                if reader_block != block_id:
                    last = -1
                    break
                last = max(last, roots[block_id][position])
            if last < 0:
                dedicated.append(name)
            else:
                shared.add(name)
                expiry[block_id].setdefault(last, []).append(name)
        by_code: dict[int, list[tuple[str, int]]] = {}
        for name in dedicated:
            codes = self._value_codes(name)
            self.locals[name] = [0] * len(codes)
            for part, code in enumerate(codes):
                by_code.setdefault(code, []).append((name, part))
        for code in (I64, I32, F64, F32):
            for name, part in by_code.get(code, []):
                self.locals[name][part] = self.new_local(code)
        pool: dict[int, list[int]] = {}
        for block_id, instructions in enumerate(self.instructions):
            for index, instr in enumerate(instructions):
                dest = instruction_destination(instr)
                if dest is not None and dest in shared:
                    chosen: list[int] = []
                    for code in self._value_codes(dest):
                        free = pool.get(code)
                        chosen.append(free.pop() if free else self.new_local(code))
                    self.locals[dest] = chosen
                for name in expiry[block_id].get(index, []):
                    for local in self.locals[name]:
                        pool.setdefault(self.local_types[local], []).append(local)
            for position in (len(instructions), len(instructions) + 1):
                for name in expiry[block_id].get(position, []):
                    for local in self.locals[name]:
                        pool.setdefault(self.local_types[local], []).append(local)

    # Frame

    def reserve(self, size: int, alignment: int) -> int:
        """A frame offset; offsets start above the outgoing variadic area."""
        if alignment > 16:
            raise self.unavailable("stack objects are aligned to at most 16 bytes, not " + str(alignment))
        offset = _align_to(self.frame_size, max(1, alignment))
        self.frame_size = offset + size
        self.uses_frame = True
        return offset

    def _plan_frame(self) -> None:
        for instructions in self.instructions:
            for instr in instructions:
                if instr.kind == "call" and instr.data[6]:  # variadic
                    size = 0
                    fixed = instr.data[5]
                    for type_desc, _value in instr.data[4][fixed:]:
                        size += _align_to(max(1, type_desc.slot_size), VARIADIC_SLOT)
                    self.variadic_area = max(self.variadic_area, size)
                if instr.kind == "call" and str(instr.data[2]).startswith(
                    ("llvm.pcc.dynamic.alloca", "llvm.stackrestore")
                ):
                    self.dynamic_stack = True
                    self.uses_frame = True
        if self.variadic_area:
            self.reserve(self.variadic_area, 16)
        for instructions in self.instructions:
            for instr in instructions:
                if instr.kind != "alloca":
                    continue
                alignment = instr.data[2] if len(instr.data) > 2 else instr.data[1].align
                size = instr.data[1].slot_size
                if size >= 16:
                    alignment = max(alignment, 16)
                self.allocas[instr.data[0]] = self.reserve(size, alignment)

    def memory_slot(self, name: str) -> int:
        """Frame offset of a large aggregate value."""
        slot = self.memory_slots.get(name)
        if slot is not None:
            return slot
        instr = self.definitions.get(name)
        if instr is not None and instr.kind == "insertvalue":
            source = self.resolve(instr.data[2])
            origin = self.definitions.get(source)
            if (origin is not None and self.uses.get(source, 0) == 1
                    and origin.kind in ("insertvalue", "load", "call")
                    and self.definition_block[source] == self.definition_block[name]):
                slot = self.memory_slot(source)
                self.memory_slots[name] = slot
                return slot
        type_desc = self.types[name]
        slot = self.reserve(type_desc.slot_size, type_desc.align)
        self.memory_slots[name] = slot
        return slot

    def push_frame(self, offset: int) -> None:
        self.uses_frame = True
        self.raw_get(self.frame_local)
        if offset:
            self.i64_const(offset)
            self.op(I64_BINARY["add"])

    def leave_frame(self) -> None:
        self.leaves.append(len(self.code))

    # Scalars

    def push(self, value: str, type_desc: TypeDesc) -> None:
        """Push one scalar in its normal form: narrow integers zero-extended."""
        value = self.resolve(value)
        chosen = self.locals.get(value)
        if chosen is not None:
            self.local_get(chosen[0])
            return
        if value in self.inlined:
            self.expression(self.definitions[value])
            return
        if value.startswith("leaf:"):
            _tag, index, name = value.split(":", 2)
            self.local_get(self.leaf_local(name, int(index)))
            return
        offset = self.allocas.get(value)
        if offset is not None:
            self.push_frame(offset)
            return
        if value in self.types:
            raise self.unavailable("value %" + value + " has no location")
        self.push_constant(value, type_desc)

    def leaf_local(self, name: str, index: int) -> int:
        chosen = self.locals.get(name)
        if chosen is None:
            raise self.unavailable("aggregate %" + name + " has no location")
        return chosen[index]

    def push_constant(self, value: str, type_desc: TypeDesc) -> None:
        if type_desc.is_fp:
            self._push_float(value, type_desc)
            return
        code = scalar_code(type_desc)
        number = self._integer_constant(value)
        if number is not None:
            if type_desc.is_int:
                number &= (1 << type_desc.width) - 1
            self.constant(number, code)
            return
        if value.startswith("ptrtointconst:"):
            self.push_constant(value.split(":", 1)[1], POINTER)
            if code == I32:
                self.op(I32_WRAP_I64)
                self.normalize(type_desc)
            return
        if value.startswith("negconst:"):
            self.constant(0, code)
            self.push_constant(value.split(":", 1)[1], type_desc)
            self.op((I64_BINARY if code == I64 else I32_BINARY)["sub"])
            self.normalize(type_desc)
            return
        if value.startswith("addconst:"):
            base, addend = value[len("addconst:"):].rsplit(":", 1)
            self.push_constant(base, type_desc)
            self.constant(int(addend), code)
            self.op((I64_BINARY if code == I64 else I32_BINARY)["add"])
            self.normalize(type_desc)
            return
        symbol, offset = self.symbol_address(value)
        if symbol is None:
            raise self.unavailable("unknown constant " + repr(value) + " of type " + type_desc.describe())
        self.push_symbol(symbol, offset)
        if code == I32:
            self.op(I32_WRAP_I64)
            self.normalize(type_desc)

    def _integer_constant(self, value: str) -> int | None:
        if value in _ZERO_TOKENS:
            return 0
        if value.startswith("inttoptrconst:"):
            value = value.split(":", 1)[1]
        return const_int_from_value(value)

    def symbol_address(self, value: str) -> tuple[str | None, int]:
        if value.startswith("@"):
            return value[1:], 0
        if value.startswith("gep0:"):
            return value[len("gep0:"):], 0
        if value.startswith("gepconst:"):
            name, offset = value[len("gepconst:"):].rsplit(":", 1)
            return name, int(offset)
        return None, 0

    def push_symbol(self, symbol: str, offset: int) -> None:
        if self.module.is_function(symbol):
            self.relocated(OP_I64_CONST, R_TABLE_INDEX_SLEB64, symbol)
            if offset:
                self.i64_const(offset)
                self.op(I64_BINARY["add"])
            return
        self.module.use_data(symbol)
        self.relocated(OP_I64_CONST, R_MEMORY_ADDR_SLEB64, symbol, offset)

    def _push_float(self, value: str, type_desc: TypeDesc) -> None:
        if value in _ZERO_TOKENS:
            value = "0.0"
        bits = encode_float_bits(value, type_desc.width)
        if type_desc.width == 32:
            self.op(OP_F32_CONST)
            self.code.extend(bits.to_bytes(4, "little"))
        else:
            self.op(OP_F64_CONST)
            self.code.extend(bits.to_bytes(8, "little"))

    def normalize(self, type_desc: TypeDesc) -> None:
        """Clear the bits above a narrow integer."""
        if not type_desc.is_int or type_desc.width in (32, 64):
            return
        code = scalar_code(type_desc)
        self.constant((1 << type_desc.width) - 1, code)
        self.op((I64_BINARY if code == I64 else I32_BINARY)["and"])

    def sign_extend(self, type_desc: TypeDesc) -> None:
        """Extend a narrow integer to its WebAssembly type."""
        if not type_desc.is_int or type_desc.width in (32, 64):
            return
        width = type_desc.width
        if width < 32:
            if width == 8:
                self.op(I32_EXTEND8_S)
            elif width == 16:
                self.op(I32_EXTEND16_S)
            else:
                self.i32_const(32 - width)
                self.op(I32_BINARY["shl"])
                self.i32_const(32 - width)
                self.op(I32_BINARY["ashr"])
            return
        self.i64_const(64 - width)
        self.op(I64_BINARY["shl"])
        self.i64_const(64 - width)
        self.op(I64_BINARY["ashr"])

    def push_signed(self, value: str, type_desc: TypeDesc) -> None:
        if type_desc.is_int:
            number = self._integer_constant(self.resolve(value))
            if number is not None and not self.is_value(self.resolve(value)):
                self.constant(signed_value(number, type_desc.width), scalar_code(type_desc))
                return
        self.push(value, type_desc)
        self.sign_extend(type_desc)

    def push_index(self, value: str, type_desc: TypeDesc) -> None:
        """A getelementptr index: sign-extended to 64 bits."""
        self.push_signed(value, type_desc)
        if scalar_code(type_desc) == I32:
            self.op(I64_EXTEND_I32_S)

    def push_i64(self, value: str, type_desc: TypeDesc, signed: bool) -> None:
        if signed:
            self.push_index(value, type_desc)
            return
        self.push(value, type_desc)
        if scalar_code(type_desc) == I32:
            self.op(I64_EXTEND_I32_U)

    def held(self, value: str, type_desc: TypeDesc) -> int:
        """A temporary holding ``value``, for code that reads it repeatedly."""
        self.push(value, type_desc)
        local = self.temporary(scalar_code(type_desc))
        self.local_set(local)
        self.last_set_end = -1
        return local

    # Expressions

    def expression(self, instr: ParsedInstr) -> None:
        kind = instr.kind
        data = instr.data
        if kind == "binop":
            self.binary(data[0], data[2], data[3], data[4])
        elif kind == "icmp":
            self.compare(data[0], data[2], data[3], data[4])
        elif kind == "fcmp":
            self.float_compare(data[0], data[2], data[3], data[4])
        elif kind == "fbinop":
            self.push(data[3], data[2])
            self.push(data[4], data[2])
            self.op((F64_BINARY if data[2].width == 64 else F32_BINARY)[data[0]])
        elif kind == "fneg":
            self.push(data[2], data[1])
            self.op((F64_UNARY if data[1].width == 64 else F32_UNARY)["neg"])
        elif kind == "cast":
            self.cast(data[0], data[2], data[3], data[4])
        elif kind == "gep":
            offset = self.push_gep(instr, False)
            if offset:
                self.i64_const(offset)
                self.op(I64_BINARY["add"])
        elif kind == "select":
            self.push(data[3], data[1])
            self.push(data[4], data[1])
            self.push(data[2], INT1)
            self.op(OP_SELECT)
        elif kind == "load":
            self.load_scalar(data[1], data[3], 0)
        else:
            raise self.unavailable("instruction " + kind + " is not an expression")

    def binary(self, op: str, type_desc: TypeDesc, lhs: str, rhs: str) -> None:
        if op == "umulh":
            self.push(lhs, type_desc)
            self.push(rhs, type_desc)
            self.call_helper(UMULH_HELPER)
            return
        wide = scalar_code(type_desc) == I64
        table = I64_BINARY if wide else I32_BINARY
        if op in ("sdiv", "srem"):
            self.push_signed(lhs, type_desc)
            self.push_signed(rhs, type_desc)
        elif op == "ashr":
            self.push_signed(lhs, type_desc)
            self.push(rhs, type_desc)
        else:
            self.push(lhs, type_desc)
            self.push(rhs, type_desc)
        self.op(table[op])
        if op in ("add", "sub", "mul", "shl", "sdiv", "srem", "ashr"):
            self.normalize(type_desc)

    def compare(self, predicate: str, type_desc: TypeDesc, lhs: str, rhs: str) -> None:
        wide = scalar_code(type_desc) == I64
        if predicate == "eq" and not self.is_value(self.resolve(rhs)):
            if self._integer_constant(self.resolve(rhs)) == 0:
                self.push(lhs, type_desc)
                self.op(I64_EQZ if wide else I32_EQZ)
                return
        if predicate[0] == "s":
            self.push_signed(lhs, type_desc)
            self.push_signed(rhs, type_desc)
        else:
            self.push(lhs, type_desc)
            self.push(rhs, type_desc)
        self.op((I64_COMPARE if wide else I32_COMPARE)[predicate])

    def float_compare(self, predicate: str, type_desc: TypeDesc, lhs: str, rhs: str) -> None:
        table = F64_COMPARE if type_desc.width == 64 else F32_COMPARE
        direct = {"oeq": "eq", "olt": "lt", "ogt": "gt", "ole": "le", "oge": "ge", "une": "ne"}
        inverse = {"ult": "ge", "ugt": "le", "ule": "gt", "uge": "lt"}
        if predicate in direct:
            self.push(lhs, type_desc)
            self.push(rhs, type_desc)
            self.op(table[direct[predicate]])
            return
        if predicate in inverse:
            self.push(lhs, type_desc)
            self.push(rhs, type_desc)
            self.op(table[inverse[predicate]])
            self.op(I32_EQZ)
            return
        left = self.held(lhs, type_desc)
        right = self.held(rhs, type_desc)
        if predicate in ("ord", "uno"):
            test = "eq" if predicate == "ord" else "ne"
            pairs = ((left, left, test), (right, right, test))
            joined = "and" if predicate == "ord" else "or"
        elif predicate in ("one", "ueq"):
            pairs = ((left, right, "lt"), (left, right, "gt"))
            joined = "or"
        else:
            raise self.unavailable("floating comparison " + predicate)
        for first, second, test in pairs:
            self.raw_get(first)
            self.raw_get(second)
            self.op(table[test])
        self.op(I32_BINARY[joined])
        if predicate == "ueq":
            self.op(I32_EQZ)
        self.release(left)
        self.release(right)

    def cast(self, op: str, source: TypeDesc, value: str, target: TypeDesc) -> None:
        if is_aggregate(source) or is_aggregate(target):
            raise self.unavailable("aggregate " + op)
        from_code = scalar_code(source)
        to_code = scalar_code(target)
        if op in ("trunc", "ptrtoint", "inttoptr", "zext", "addrspacecast"):
            self.push(value, source)
            if from_code == I64 and to_code == I32:
                self.op(I32_WRAP_I64)
            elif from_code == I32 and to_code == I64:
                self.op(I64_EXTEND_I32_U)
            if target.is_int and (op == "trunc" or op == "ptrtoint"):
                self.normalize(target)
            return
        if op == "sext":
            self.push_signed(value, source)
            if from_code == I32 and to_code == I64:
                self.op(I64_EXTEND_I32_S)
            self.normalize(target)
            return
        if op == "bitcast":
            self.push(value, source)
            if from_code != to_code:
                self.op({(F32, I32): 0xBC, (F64, I64): 0xBD, (I32, F32): 0xBE, (I64, F64): 0xBF}[
                    (from_code, to_code)])
            return
        if op in ("sitofp", "uitofp"):
            signed = op == "sitofp"
            if signed:
                self.push_signed(value, source)
            else:
                self.push(value, source)
            opcode = 0xB7 if to_code == F64 else 0xB2
            opcode += 2 if from_code == I64 else 0
            self.op(opcode if signed else opcode + 1)
            return
        if op in ("fptosi", "fptoui"):
            # The saturating form: an out-of-range value is poison in the IR
            # and must not trap, as it does not on the native targets.
            self.push(value, source)
            number = 4 if to_code == I64 else 0
            number += 2 if from_code == F64 else 0
            self.extended(0xFC, number if op == "fptosi" else number + 1)
            self.normalize(target)
            return
        if op in ("fpext", "fptrunc"):
            self.push(value, source)
            if from_code != to_code:
                self.op(0xBB if to_code == F64 else 0xB6)
            return
        raise self.unavailable("cast " + op)

    # Memory

    def push_gep(self, instr: ParsedInstr, folded: bool) -> int:
        """Push a getelementptr without its constant part, and return that."""
        _dest, base_type, _pointer_type, base, indices = instr.data
        offset = 0
        scaled: list[tuple[TypeDesc, str, int]] = []
        current = base_type
        for position, (index_type, index_value) in enumerate(indices):
            if position == 0:
                stride = _align_to(base_type.slot_size, base_type.align)
            elif current.is_struct:
                field = const_int_from_value(index_value)
                if field is None:
                    raise self.unavailable("a structure index must be constant")
                offset += current.field_offset(field)
                current = current.field_type(field)
                continue
            elif current.is_array:
                assert current.elem is not None
                current = current.elem
                stride = _align_to(current.slot_size, current.align)
            else:
                raise self.unavailable("getelementptr into " + current.describe())
            resolved = self.resolve(index_value)
            number = None if self.is_value(resolved) else self._integer_constant(resolved)
            if number is not None:
                offset += signed_value(number, index_type.width) * stride
            elif stride:
                scaled.append((index_type, index_value, stride))
        offset = signed_value(offset, 64)
        base = self.resolve(base)
        if not scaled:
            symbol, start = self.symbol_address(base)
            if symbol is not None and not self.module.is_function(symbol):
                self.push_symbol(symbol, start + offset)
                return 0
            if base in self.allocas and not folded:
                self.push_frame(self.allocas[base] + offset)
                return 0
        base_offset = self.push_address(base) if folded or scaled else self._push_pointer(base)
        for index_type, index_value, stride in scaled:
            self.push_index(index_value, index_type)
            if stride != 1:
                shift = stride.bit_length() - 1
                if stride == 1 << shift:
                    self.i64_const(shift)
                    self.op(I64_BINARY["shl"])
                else:
                    self.i64_const(stride)
                    self.op(I64_BINARY["mul"])
            self.op(I64_BINARY["add"])
        return offset + base_offset

    def _push_pointer(self, base: str) -> int:
        self.push(base, POINTER)
        return 0

    def push_address(self, pointer: str) -> int:
        """Push the base of an address and return its non-negative offset."""
        pointer = self.resolve(pointer)
        slot = self.allocas.get(pointer)
        if slot is not None:
            self.uses_frame = True
            self.raw_get(self.frame_local)
            return slot
        if pointer in self.inlined and self.definitions[pointer].kind == "gep":
            offset = self.push_gep(self.definitions[pointer], True)
            if 0 <= offset < (1 << 31):
                return offset
            self.i64_const(offset)
            self.op(I64_BINARY["add"])
            return 0
        self.push(pointer, POINTER)
        return 0

    def memory_op(self, opcode: int, size: int, offset: int) -> None:
        self.op(opcode)
        self.code.extend(uleb(size.bit_length() - 1))
        self.code.extend(uleb(offset))

    def memory_width(self, type_desc: TypeDesc) -> int:
        if type_desc.is_ptr:
            return 8
        if type_desc.is_fp:
            return type_desc.width // 8
        width = type_desc.width
        return 1 if width <= 8 else 2 if width <= 16 else 4 if width <= 32 else 8

    def load_op(self, type_desc: TypeDesc, offset: int) -> None:
        size = self.memory_width(type_desc)
        if type_desc.is_fp:
            self.memory_op(0x2B if size == 8 else 0x2A, size, offset)
            return
        opcode = {1: 0x2D, 2: 0x2F, 4: 0x28, 8: 0x29}[size]
        self.memory_op(opcode, size, offset)
        if type_desc.is_int and type_desc.width not in (1, 8, 16, 32, 64):
            self.normalize(type_desc)

    def store_op(self, type_desc: TypeDesc, offset: int) -> None:
        size = self.memory_width(type_desc)
        if type_desc.is_fp:
            self.memory_op(0x39 if size == 8 else 0x38, size, offset)
            return
        self.memory_op({1: 0x3A, 2: 0x3B, 4: 0x36, 8: 0x37}[size], size, offset)

    def load_scalar(self, type_desc: TypeDesc, pointer: str, extra: int) -> None:
        self.load_op(type_desc, self.push_address(pointer) + extra)

    def held_address(self, pointer: str) -> tuple[int, int]:
        """``(local, offset)`` of an address that several accesses share."""
        pointer = self.resolve(pointer)
        slot = self.allocas.get(pointer)
        if slot is not None:
            self.uses_frame = True
            return self.frame_local, slot
        offset = self.push_address(pointer)
        local = self.temporary(I64)
        self.local_set(local)
        self.last_set_end = -1
        return local, offset

    def release_address(self, local: int) -> None:
        if local != self.frame_local:
            self.release(local)

    def copy_memory(self) -> None:
        """``memory.copy``: destination, source and size are on the stack."""
        self.extended(0xFC, 10)
        self.code.extend(b"\x00\x00")

    def fill_memory(self) -> None:
        self.extended(0xFC, 11)
        self.code.append(0)

    def push_memory_value(self, value: str, type_desc: TypeDesc) -> None:
        """Push the address of a large aggregate value."""
        value = self.resolve(value)
        if self.is_value(value):
            instr = self.definitions.get(value)
            if instr is not None and instr.kind == "freeze":
                self.push_memory_value(instr.data[2], type_desc)
                return
            pointer = self.memory_parameters.get(value)
            if pointer is not None:
                self.raw_get(pointer)
                return
            self.push_frame(self.memory_slot(value))
            return
        self.push_symbol(self.module.constant_symbol(type_desc, value), 0)

    # Statements

    def finish_value(self, dest: str | None, type_desc: TypeDesc) -> None:
        """Pop a result into its locals, or drop it when nobody reads it."""
        if type_desc.is_void:
            return
        chosen = self.locals.get(dest) if dest is not None else None
        leaves = self.layouts.leaves(type_desc)
        assert leaves is not None
        if chosen is None:
            for _leaf in leaves:
                self.op(OP_DROP)
            return
        index = len(chosen) - 1
        single = len(chosen) == 1 and self.uses.get(dest, 0) == 1
        while index >= 0:
            self.local_set(chosen[index], single)
            index -= 1

    def store_leaf(self, dest: str, index: int) -> None:
        """Pop one part of an aggregate result."""
        chosen = self.locals.get(dest)
        if chosen is None:
            self.op(OP_DROP)
        else:
            self.local_set(chosen[index])

    def statement(self, block_id: int, index: int, instr: ParsedInstr) -> None:
        kind = instr.kind
        data = instr.data
        dest = instruction_destination(instr)
        if kind in ("alloca", "fence") or (block_id, index) in self.dead:
            return
        if self._needs_no_code(dest, instr) or dest is not None and dest in self.inlined:
            return
        if kind == "load" or kind == "load_atomic":
            self._load(dest, data[1], data[3])
            return
        if kind == "store" or kind == "store_atomic":
            self._store(data[0], data[1], data[3])
            return
        if kind == "call":
            self._call(block_id, index, instr)
            return
        if kind in _PURE_KINDS:
            result_type = self.types[dest]
            if is_aggregate(result_type) or is_aggregate(instruction_operands(instr)[0][0]):
                self._vector(dest, instr, result_type)
            else:
                self.expression(instr)
                self.finish_value(dest, result_type)
            return
        if kind == "atomicrmw":
            self._atomic_update(dest, data[1], data[3], data[4], data[5])
            return
        if kind == "cmpxchg":
            self._compare_exchange(dest, data[3], data[4], data[5], data[6])
            return
        if kind == "extractvalue":
            self._extract_from_memory(dest, instr)
            return
        if kind == "insertvalue":
            self._insert_in_memory(dest, instr)
            return
        if kind in ("extractelement", "insertelement"):
            self._dynamic_lane(dest, instr)
            return
        if kind == "va_arg":
            self._variadic_argument(dest, data[2], data[3])
            return
        if kind == "freeze":
            return
        if kind == "syscall6":
            for value in data[1]:
                self.push(value, INT64)
            self.module.function_signature(SYSCALL, SYSCALL_SIGNATURE)
            self.relocated(OP_CALL, R_FUNCTION_INDEX_LEB, SYSCALL)
            self.finish_value(dest, INT64)
            return
        raise self.unavailable("instruction " + kind)

    def _load(self, dest: str, type_desc: TypeDesc, pointer: str) -> None:
        if self.layouts.in_memory(type_desc):
            if self.uses.get(dest, 0) == 0:
                return
            self.push_frame(self.memory_slot(dest))
            self.push(pointer, POINTER)
            self.i64_const(type_desc.slot_size)
            self.copy_memory()
            return
        if not is_aggregate(type_desc):
            self.load_scalar(type_desc, pointer, 0)
            self.finish_value(dest, type_desc)
            return
        local, offset = self.held_address(pointer)
        leaves = self.layouts.leaves(type_desc)
        assert leaves is not None
        for index, (leaf_offset, leaf) in enumerate(leaves):
            self.raw_get(local)
            self.load_op(leaf, offset + leaf_offset)
            self.store_leaf(dest, index)
        self.release_address(local)

    def _store(self, type_desc: TypeDesc, value: str, pointer: str) -> None:
        if self.layouts.in_memory(type_desc):
            self.push(pointer, POINTER)
            resolved = self.resolve(value)
            if not self.is_value(resolved) and resolved in _ZERO_TOKENS:
                self.i32_const(0)
                self.i64_const(type_desc.slot_size)
                self.fill_memory()
                return
            self.push_memory_value(value, type_desc)
            self.i64_const(type_desc.slot_size)
            self.copy_memory()
            return
        if not is_aggregate(type_desc):
            offset = self.push_address(pointer)
            self.push(value, type_desc)
            self.store_op(type_desc, offset)
            return
        local, offset = self.held_address(pointer)
        leaves = self.layouts.leaves(type_desc)
        assert leaves is not None
        for part, (leaf_offset, leaf) in zip(self.parts(value, type_desc), leaves):
            self.raw_get(local)
            self.push(part, leaf)
            self.store_op(leaf, offset + leaf_offset)
        self.release_address(local)

    def _extract_from_memory(self, dest: str, instr: ParsedInstr) -> None:
        _dest, whole, value, _indices, member, offset = instr.data
        if self.layouts.in_memory(member):
            self.push_frame(self.memory_slot(dest))
            self.push_memory_value(value, whole)
            self.i64_const(offset)
            self.op(I64_BINARY["add"])
            self.i64_const(member.slot_size)
            self.copy_memory()
            return
        leaves = self.layouts.leaves(member)
        assert leaves is not None
        for index, (leaf_offset, leaf) in enumerate(leaves):
            self.push_memory_value(value, whole)
            self.load_op(leaf, offset + leaf_offset)
            self.store_leaf(dest, index)

    def _insert_in_memory(self, dest: str, instr: ParsedInstr) -> None:
        _dest, whole, value, member, element, _indices, offset = instr.data
        slot = self.memory_slot(dest)
        source = self.resolve(value)
        if self.is_value(source):
            if self.memory_slots.get(source) != slot:
                self.push_frame(slot)
                self.push_memory_value(value, whole)
                self.i64_const(whole.slot_size)
                self.copy_memory()
        elif source not in ("undef", "poison"):
            self.push_frame(slot)
            self.push_memory_value(value, whole)
            self.i64_const(whole.slot_size)
            self.copy_memory()
        if self.layouts.in_memory(member):
            self.push_frame(slot + offset)
            self.push_memory_value(element, member)
            self.i64_const(member.slot_size)
            self.copy_memory()
            return
        leaves = self.layouts.leaves(member)
        assert leaves is not None
        for part, (leaf_offset, leaf) in zip(self.parts(element, member), leaves):
            self.uses_frame = True
            self.raw_get(self.frame_local)
            self.push(part, leaf)
            self.store_op(leaf, slot + offset + leaf_offset)

    def _dynamic_lane(self, dest: str, instr: ParsedInstr) -> None:
        """A vector lane chosen at run time goes through a frame slot."""
        data = instr.data
        vector = data[1]
        assert vector.elem is not None
        element = vector.elem
        if self.layouts.in_memory(vector):
            if instr.kind != "extractelement":
                raise self.unavailable("a lane write into " + vector.describe())
            self.push_memory_value(data[2], vector)
            self.push_i64(data[3], self.types.get(self.resolve(data[3]), INT64), False)
            self.i64_const(_align_to(element.slot_size, element.align))
            self.op(I64_BINARY["mul"])
            self.op(I64_BINARY["add"])
            self.load_op(element, 0)
            self.finish_value(dest, element)
            return
        slot = self.reserve(vector.slot_size, max(8, vector.align))
        leaves = self.layouts.leaves(vector)
        assert leaves is not None
        for part, (offset, leaf) in zip(self.parts(data[2], vector), leaves):
            self.raw_get(self.frame_local)
            self.push(part, leaf)
            self.store_op(leaf, slot + offset)
        index = data[3] if instr.kind == "extractelement" else data[5]
        index_type = self.types.get(self.resolve(index), INT64)
        self.raw_get(self.frame_local)
        self.push_i64(index, index_type, False)
        self.i64_const(vector.count - 1)
        self.op(I64_BINARY["and"])
        self.i64_const(_align_to(element.slot_size, element.align))
        self.op(I64_BINARY["mul"])
        self.op(I64_BINARY["add"])
        if instr.kind == "extractelement":
            self.load_op(element, slot)
            self.finish_value(dest, element)
            return
        self.push(data[4], element)
        self.store_op(element, slot)
        for lane, (offset, leaf) in enumerate(leaves):
            self.raw_get(self.frame_local)
            self.load_op(leaf, slot + offset)
            self.store_leaf(dest, lane)

    def _vector(self, dest: str, instr: ParsedInstr, result_type: TypeDesc) -> None:
        kind = instr.kind
        data = instr.data
        if kind == "cast" and data[0] == "bitcast":
            self._vector_bitcast(dest, data[2], data[3], result_type)
            return
        operands = instruction_operands(instr)
        for type_desc, _value in operands:
            if self.layouts.in_memory(type_desc):
                raise self.unavailable("operation " + kind + " on " + type_desc.describe())
        if kind == "select":
            condition_type = self.types.get(self.resolve(data[2]), INT1)
            leaves = self.layouts.leaves(result_type)
            assert leaves is not None
            conditions = (self.parts(data[2], condition_type) if is_aggregate(condition_type)
                          else [""] * len(leaves))
            shared = -1 if is_aggregate(condition_type) else self.held(data[2], INT1)
            taken = self.parts(data[3], result_type)
            other = self.parts(data[4], result_type)
            for index, (_offset, leaf) in enumerate(leaves):
                self.push(taken[index], leaf)
                self.push(other[index], leaf)
                if shared >= 0:
                    self.raw_get(shared)
                else:
                    self.push(conditions[index], INT1)
                self.op(OP_SELECT)
            if shared >= 0:
                self.release(shared)
            self.finish_value(dest, result_type)
            return
        columns = [self.parts(value, type_desc) for type_desc, value in operands]
        element = operands[0][0].elem
        assert element is not None
        for lane in range(operands[0][0].count):
            left = columns[0][lane]
            right = columns[1][lane] if len(columns) > 1 else ""
            if kind == "binop":
                self.binary(data[0], element, left, right)
            elif kind == "icmp":
                self.compare(data[0], element, left, right)
            elif kind == "fcmp":
                self.float_compare(data[0], element, left, right)
            elif kind == "fbinop":
                self.push(left, element)
                self.push(right, element)
                self.op((F64_BINARY if element.width == 64 else F32_BINARY)[data[0]])
            elif kind == "fneg":
                self.push(left, element)
                self.op((F64_UNARY if element.width == 64 else F32_UNARY)["neg"])
            elif kind == "cast":
                assert result_type.elem is not None
                self.cast(data[0], element, left, result_type.elem)
            else:
                raise self.unavailable("vector operation " + kind)
        self.finish_value(dest, result_type)

    def _vector_bitcast(self, dest: str, source: TypeDesc, value: str, target: TypeDesc) -> None:
        if self.layouts.in_memory(source) or self.layouts.in_memory(target):
            raise self.unavailable("bitcast from " + source.describe() + " to " + target.describe())
        slot = self.reserve(max(source.slot_size, target.slot_size), 16)
        source_leaves = self.layouts.leaves(source)
        target_leaves = self.layouts.leaves(target)
        assert source_leaves is not None and target_leaves is not None
        for part, (offset, leaf) in zip(self.parts(value, source), source_leaves):
            self.raw_get(self.frame_local)
            self.push(part, leaf)
            self.store_op(leaf, slot + offset)
        for offset, leaf in target_leaves:
            self.raw_get(self.frame_local)
            self.load_op(leaf, slot + offset)
        self.finish_value(dest, target)

    def _atomic_update(self, dest: str, op: str, pointer: str, type_desc: TypeDesc, value: str) -> None:
        # One thread runs the module, so a plain read and write is atomic.
        local, offset = self.held_address(pointer)
        operand = self.held(value, type_desc)
        old = self.temporary(scalar_code(type_desc))
        self.raw_get(local)
        self.load_op(type_desc, offset)
        self.local_set(old)
        self.last_set_end = -1
        self.raw_get(local)
        if op == "xchg":
            self.raw_get(operand)
        else:
            self.raw_get(old)
            self.raw_get(operand)
            self.op((I64_BINARY if scalar_code(type_desc) == I64 else I32_BINARY)[op])
        self.store_op(type_desc, offset)
        if dest in self.locals:
            self.raw_get(old)
            self.finish_value(dest, type_desc)
        self.release_address(local)
        self.release(operand)
        self.release(old)

    def _compare_exchange(
        self, dest: str, pointer: str, type_desc: TypeDesc, expected: str, desired: str,
    ) -> None:
        local, offset = self.held_address(pointer)
        code = scalar_code(type_desc)
        compared = self.held(expected, type_desc)
        replacement = self.held(desired, type_desc)
        old = self.temporary(code)
        same = self.temporary(I32)
        self.raw_get(local)
        self.load_op(type_desc, offset)
        self.local_tee(old)
        self.raw_get(compared)
        self.op((I64_COMPARE if code == I64 else I32_COMPARE)["eq"])
        self.local_set(same)
        self.last_set_end = -1
        self.raw_get(local)
        self.raw_get(replacement)
        self.raw_get(old)
        self.raw_get(same)
        self.op(OP_SELECT)
        self.store_op(type_desc, offset)
        self.raw_get(old)
        self.store_leaf(dest, 0)
        self.raw_get(same)
        self.store_leaf(dest, 1)
        self.release_address(local)
        for temporary in (compared, replacement, old, same):
            self.release(temporary)

    def _variadic_argument(self, dest: str, cursor: str, type_desc: TypeDesc) -> None:
        holder, offset = self.held_address(cursor)
        current = self.temporary(I64)
        self.raw_get(holder)
        self.load_op(POINTER, offset)
        self.local_set(current)
        self.last_set_end = -1
        self.raw_get(holder)
        self.raw_get(current)
        self.i64_const(_align_to(max(1, type_desc.slot_size), VARIADIC_SLOT))
        self.op(I64_BINARY["add"])
        self.store_op(POINTER, offset)
        if self.layouts.in_memory(type_desc):
            self.push_frame(self.memory_slot(dest))
            self.raw_get(current)
            self.i64_const(type_desc.slot_size)
            self.copy_memory()
        else:
            leaves = self.layouts.leaves(type_desc)
            assert leaves is not None
            for index, (leaf_offset, leaf) in enumerate(leaves):
                self.raw_get(current)
                self.load_op(leaf, leaf_offset)
                self.store_leaf(dest, index)
        self.release(current)
        self.release_address(holder)

    # Calls

    def call_helper(self, name: str) -> None:
        self.module.use_helper(name)
        self.relocated(OP_CALL, R_FUNCTION_INDEX_LEB, name)

    def push_argument(self, type_desc: TypeDesc, value: str) -> None:
        leaves = self.layouts.leaves(type_desc)
        if leaves is None:
            self.push_memory_value(value, type_desc)
            return
        for part, (_offset, leaf) in zip(self.parts(value, type_desc), leaves):
            self.push(part, leaf)

    def _store_variadic(self, args: list[tuple[TypeDesc, str]]) -> None:
        offset = 0
        for type_desc, value in args:
            if self.layouts.in_memory(type_desc):
                self.push_frame(offset)
                self.push_memory_value(value, type_desc)
                self.i64_const(type_desc.slot_size)
                self.copy_memory()
            else:
                leaves = self.layouts.leaves(type_desc)
                assert leaves is not None
                for part, (leaf_offset, leaf) in zip(self.parts(value, type_desc), leaves):
                    self.uses_frame = True
                    self.raw_get(self.frame_local)
                    self.push(part, leaf)
                    self.store_op(leaf, offset + leaf_offset)
            offset += _align_to(max(1, type_desc.slot_size), VARIADIC_SLOT)

    def _call(self, block_id: int, index: int, instr: ParsedInstr) -> None:
        dest, ret_type, callee, indirect, args, fixed, variadic, _alignments = instr.data
        if not indirect and callee.startswith(UNWIND_PREFIX):
            self._unwind(dest, ret_type, callee, args)
            return
        if not indirect and callee.startswith("llvm."):
            from .wasm64_intrinsics import emit_intrinsic
            emit_intrinsic(self, dest, ret_type, callee, args)
            return
        if indirect:
            known = self.resolve(callee)
            if known.startswith("@") and self.module.is_function(known[1:]):
                # C calls a function through a prototype other than its own.
                callee = known[1:]
                indirect = False
        if variadic and fixed == 0:
            # An unprototyped call passes its arguments as ordinary ones,
            # unless the function is known to read them as variadic.
            target = None if indirect else self.module.signatures.get(callee)
            variadic = target is not None and target[0] == (I64,) and self.module.is_variadic(callee)
        tail = (block_id, index) in self.required_tails
        if self.unwind_site:
            if tail:
                raise self.unavailable("a required tail call has an exception handler")
            site = self.unwind_site
            self.unwind_site = 0
            self._guarded_call(site, block_id, index, instr)
            return
        in_memory = not ret_type.is_void and self.layouts.in_memory(ret_type)
        named = args[:fixed] if variadic else args
        signature = self.layouts.signature(ret_type, [arg[0] for arg in named], variadic)
        if variadic:
            self._store_variadic(args[fixed:])
        if in_memory:
            if tail:
                self.raw_get(self.result_local)
            else:
                self.push_frame(self.memory_slot(dest))
        if tail:
            for type_desc, value in named:
                if self.layouts.in_memory(type_desc) and self.resolve(value) not in self.memory_parameters:
                    raise self.unavailable("a required tail call passes a stack object")
            if variadic:
                raise self.unavailable("a required tail call is variadic")
        for type_desc, value in named:
            self.push_argument(type_desc, value)
        if variadic:
            self.push_frame(0)
        actual = signature
        if indirect:
            self.push(callee, POINTER)
        else:
            actual = self.module.function_signature(callee, signature)
            if actual != signature:
                self._adapt_arguments(callee, signature[0], actual[0])
        if tail:
            if actual[1] != self.signature[1]:
                raise self.unavailable("a required tail call returns another type")
            self.leave_frame()
            if indirect:
                self.op(OP_RETURN_CALL_INDIRECT)
                self.relocation(R_TYPE_INDEX_LEB, self.module.type_key(signature))
                self.relocation(R_TABLE_NUMBER_LEB, FUNCTION_TABLE)
            else:
                self.relocated(OP_RETURN_CALL, R_FUNCTION_INDEX_LEB, callee)
            self.finished_tail = True
            return
        if indirect:
            self.op(OP_CALL_INDIRECT)
            self.relocation(R_TYPE_INDEX_LEB, self.module.type_key(signature))
            self.relocation(R_TABLE_NUMBER_LEB, FUNCTION_TABLE)
        else:
            self.relocated(OP_CALL, R_FUNCTION_INDEX_LEB, callee)
        if actual[1] != signature[1]:
            self._adapt_results(callee, signature[1], actual[1])
        if in_memory or ret_type.is_void:
            return
        if not is_aggregate(ret_type) and dest in self.locals and (
                indirect or not self.module.defines_function(callee)):
            self.normalize(ret_type)
        self.finish_value(dest, ret_type)

    def _unwind(self, dest: str | None, ret_type: TypeDesc, callee: str, args) -> None:
        """The marks of pcc.backend.self_backend_unwind as WebAssembly exceptions.

        An exception that passes through needs no code. Nothing below `main`
        belongs to the language, so there it ends the program instead.
        """
        if callee == SITE:
            self.unwind_site = site_number(callee, args)
            if self.unwind_site == 0 and self.func.name == "main":
                self.unwind_site = -1
        elif callee == LINE:
            line_number(callee, args)
        elif callee == LANDING:
            if self.unwind_local < 0:
                raise self.unavailable("an exception landing without its call")
            self.raw_get(self.unwind_local)
            self.finish_value(dest, ret_type)
        elif callee == ENTER:
            require_enter_operands(args)
            self.push(args[2][1], POINTER)
            self.op(OP_THROW)
            self.code.extend(uleb(EXCEPTION_TAG))
            self.module.uses_exceptions = True
        else:
            raise self.unavailable("intrinsic @" + callee)

    def _guarded_call(self, site: int, block_id: int, index: int, instr: ParsedInstr) -> None:
        """A call whose exception arrives here: at its landing, or to end the program."""
        self.module.uses_exceptions = True
        # The frames that an exception leaves do not restore the stack pointer.
        stack = self.temporary(I64)
        self.relocated(OP_GLOBAL_GET, R_GLOBAL_INDEX_LEB, STACK_POINTER)
        self.op(OP_LOCAL_SET)
        self.code.extend(uleb(stack))
        if site < 0:
            self.open_block()
        self.op(OP_BLOCK)
        self.op(I64)
        self.op(OP_TRY_TABLE)
        self.op(VOID_BLOCK)
        # One clause: the tag's value goes to the block around this one.
        self.code.extend(bytes([1, 0]) + uleb(EXCEPTION_TAG) + uleb(0))
        self.last_set_end = -1
        self._call(block_id, index, instr)
        self.op(OP_END)
        self.last_set_end = -1
        if site < 0:
            self.branch(1)
            self.op(OP_END)
            if self.module.function_signature(UNWIND_ENDED, EXCEPTION_SIGNATURE) != EXCEPTION_SIGNATURE:
                raise self.unavailable("@" + UNWIND_ENDED + " has another prototype")
            self.relocated(OP_CALL, R_FUNCTION_INDEX_LEB, UNWIND_ENDED)
            self.op(OP_UNREACHABLE)
            self.op(OP_END)
        else:
            self.i64_const(0)
            self.op(OP_END)
            if self.unwind_local < 0:
                self.unwind_local = self.new_local(I64)
            self.op(OP_LOCAL_SET)
            self.code.extend(uleb(self.unwind_local))
            self.op(OP_LOCAL_GET)
            self.code.extend(uleb(stack))
            self.relocated(OP_GLOBAL_SET, R_GLOBAL_INDEX_LEB, STACK_POINTER)
        self.release(stack)

    def _adapt_arguments(self, callee: str, given: tuple[int, ...], wanted: tuple[int, ...]) -> None:
        """Call a known function through another prototype, as C allows."""
        held: list[int] = []
        for code in reversed(given):
            local = self.temporary(code)
            self.local_set(local)
            self.last_set_end = -1
            held.append(local)
        held.reverse()
        for position, code in enumerate(wanted):
            if position >= len(given):
                self._zero(code)
                continue
            self.raw_get(held[position])
            self.convert(callee, given[position], code)
        for local in held:
            self.release(local)

    def _adapt_results(self, callee: str, wanted: tuple[int, ...], actual: tuple[int, ...]) -> None:
        if len(wanted) == 1 and len(actual) == 1:
            self.convert(callee, actual[0], wanted[0])
            return
        for _code in actual:
            self.op(OP_DROP)
        for code in wanted:
            self._zero(code)

    def convert(self, callee: str, source: int, target: int) -> None:
        if source == target:
            return
        if source == I64 and target == I32:
            self.op(I32_WRAP_I64)
        elif source == I32 and target == I64:
            self.op(I64_EXTEND_I32_U)
        else:
            raise self.unavailable("a call of @" + callee + " passes a float as an integer")

    def _zero(self, code: int) -> None:
        if code in (I32, I64):
            self.constant(0, code)
        elif code == F32:
            self.op(OP_F32_CONST)
            self.code.extend(bytes(4))
        else:
            self.op(OP_F64_CONST)
            self.code.extend(bytes(8))

    # Control flow sink

    def open_block(self) -> None:
        self.op(OP_BLOCK)
        self.op(VOID_BLOCK)

    def open_loop(self) -> None:
        self.op(OP_LOOP)
        self.op(VOID_BLOCK)

    def open_if(self) -> None:
        self.op(OP_IF)
        self.op(VOID_BLOCK)

    def close(self) -> None:
        self.op(OP_END)

    def branch(self, depth: int) -> None:
        self.op(OP_BR)
        self.code.extend(uleb(depth))

    def branch_if(self, depth: int, negated: bool) -> None:
        if negated:
            self.op(I32_EQZ)
        self.op(OP_BR_IF)
        self.code.extend(uleb(depth))

    def body(self, node: int) -> None:
        block_id = self.graph.blocks[node]
        if block_id < 0:
            return
        self.finished_tail = False
        for index, instr in enumerate(self.instructions[block_id]):
            self.statement(block_id, index, instr)
            if self.finished_tail:
                return
        terminator = self.blocks[block_id].terminator
        if terminator is None or terminator.kind == "unreachable":
            self.op(OP_UNREACHABLE)
        elif terminator.kind == "ret_void":
            if self.signature[1]:
                # C's bare ``return`` in a function with a result.
                self.push_argument(self.func.ret_type, "zeroinitializer")
            self.leave_frame()
            self.op(OP_RETURN)
        elif terminator.kind == "ret":
            type_desc = terminator.data[0]
            value = terminator.data[1]
            if self.layouts.in_memory(type_desc):
                self.raw_get(self.result_local)
                self.push_memory_value(value, type_desc)
                self.i64_const(type_desc.slot_size)
                self.copy_memory()
            else:
                self.push_argument(type_desc, value)
            self.leave_frame()
            self.op(OP_RETURN)

    def condition(self, node: int) -> None:
        self.push(self.blocks[self.graph.blocks[node]].terminator.data[0], INT1)

    def _edge_phis(self, edge: FlowEdge) -> list[tuple[str, str, TypeDesc]]:
        if edge.source < 0:
            return []
        source = self.blocks[edge.source].name
        columns = self.phi_columns.get(edge.destination)
        if columns is None:
            columns = []
            for phi in self.blocks[edge.destination].phis:
                column = {incoming.label: incoming.value for incoming in phi.incoming}
                columns.append((phi.dest, phi.type, column))
            self.phi_columns[edge.destination] = columns
        out: list[tuple[str, str, TypeDesc]] = []
        for dest, type_desc, column in columns:
            if source not in column:
                raise self.unavailable("phi %" + dest + " has no value from " + source)
            if self.resolve(column[source]) != dest:
                out.append((dest, column[source], type_desc))
        return out

    def has_phi_copies(self, source: int, destination: int) -> bool:
        return bool(self.blocks[destination].phis) and bool(self._edge_phis(FlowEdge(0, source, destination)))

    def has_copies(self, edge: FlowEdge) -> bool:
        return bool(edge.routes) or bool(self._edge_phis(edge))

    def copies(self, edge: FlowEdge) -> None:
        phis = self._edge_phis(edge)
        in_memory = [item for item in phis if self.layouts.in_memory(item[2])]
        if in_memory:
            shadows: list[int] = []
            for _dest, value, type_desc in in_memory:
                shadow = self.reserve(type_desc.slot_size, type_desc.align)
                shadows.append(shadow)
                self.push_frame(shadow)
                self.push_memory_value(value, type_desc)
                self.i64_const(type_desc.slot_size)
                self.copy_memory()
            for (dest, _value, type_desc), shadow in zip(in_memory, shadows):
                self.push_frame(self.memory_slot(dest))
                self.push_frame(shadow)
                self.i64_const(type_desc.slot_size)
                self.copy_memory()
        # All sources are read before any target is written, so the copies
        # happen at once as the IR requires.
        targets: list[int] = []
        for dest, value, type_desc in phis:
            if self.layouts.in_memory(type_desc):
                continue
            leaves = self.layouts.leaves(type_desc)
            assert leaves is not None
            for index, (part, (_offset, leaf)) in enumerate(zip(self.parts(value, type_desc), leaves)):
                local = self.locals[dest][index]
                if self.resolve(part) == "leaf:" + str(index) + ":" + dest:
                    continue
                self.push(part, leaf)
                targets.append(local)
        for local in reversed(targets):
            self.local_set(local)
        self.last_set_end = -1
        for dispatcher, number in edge.routes:
            self.i32_const(number)
            self.local_set(self._route_local(dispatcher))
            self.last_set_end = -1

    def _route_local(self, dispatcher: int) -> int:
        if dispatcher not in self.route_locals:
            self.route_locals[dispatcher] = self.new_local(I32)
        return self.route_locals[dispatcher]

    def table(self, node: int, depths: list[int]) -> None:
        block_id = self.graph.blocks[node]
        if block_id < 0:
            self.raw_get(self._route_local(node))
            self._jump_table(depths[:-1], depths[-1], 0)
            return
        type_desc, value, _default, cases = self.blocks[block_id].terminator.data
        code = scalar_code(type_desc)
        if not cases:
            self.branch(depths[0])
            return
        held = self.held(value, type_desc)
        mask = (1 << type_desc.width) - 1
        ordered = sorted((case[0] & mask, depths[index + 1]) for index, case in enumerate(cases))
        start = 0
        while start < len(ordered):
            end = start + 1
            # A table entry costs about one byte and a comparison about six.
            while end < len(ordered) and ordered[end][0] - ordered[end - 1][0] <= 8:
                end += 1
            low = ordered[start][0]
            high = ordered[end - 1][0]
            if end - start < 3:
                for number, depth in ordered[start:end]:
                    self.raw_get(held)
                    self.constant(number, code)
                    self.op((I64_COMPARE if code == I64 else I32_COMPARE)["eq"])
                    self.op(OP_BR_IF)
                    self.code.extend(uleb(depth))
            else:
                targets = [depths[0]] * (high - low + 1)
                for number, depth in ordered[start:end]:
                    targets[number - low] = depth
                self.raw_get(held)
                if low:
                    self.constant(low, code)
                    self.op((I64_BINARY if code == I64 else I32_BINARY)["sub"])
                last = end == len(ordered)
                if last and code == I32:
                    self._jump_table(targets, depths[0], 0)
                    self.release(held)
                    return
                index = self.temporary(code)
                self.local_tee(index)
                self.constant(high - low, code)
                self.op((I64_COMPARE if code == I64 else I32_COMPARE)["ule"])
                self.open_if()
                self.raw_get(index)
                if code == I64:
                    self.op(I32_WRAP_I64)
                self._jump_table(targets, depths[0], 1)
                self.close()
                self.release(index)
            start = end
        self.branch(depths[0])
        self.release(held)

    def _jump_table(self, depths: list[int], default: int, extra: int) -> None:
        self.op(OP_BR_TABLE)
        self.code.extend(uleb(len(depths)))
        for depth in depths:
            self.code.extend(uleb(depth + extra))
        self.code.extend(uleb(default + extra))

    # Function

    def _build_graph(self) -> FlowGraph:
        graph = FlowGraph()
        tail_blocks = {place[0] for place in self.required_tails}
        for block_id, block in enumerate(self.blocks):
            terminator = block.terminator
            tail = block_id in tail_blocks
            if terminator is None or tail or terminator.kind in ("ret", "ret_void", "unreachable"):
                graph.add_node(EXIT, [], block_id)
                continue
            if terminator.kind == "br":
                labels = [terminator.data[0]]
                kind = GOTO
            elif terminator.kind == "br_cond":
                labels = [terminator.data[1], terminator.data[2]]
                kind = BRANCH
            elif terminator.kind == "switch":
                labels = [terminator.data[2]] + [case[1] for case in terminator.data[3]]
                kind = SWITCH
            else:
                raise self.unavailable("terminator " + terminator.kind)
            edges: list[FlowEdge] = []
            for label in labels:
                target = self.block_ids[label]
                edges.append(FlowEdge(target, block_id, target))
            graph.add_node(kind, edges, block_id)
        graph.split_multiway_edges(self.has_phi_copies)
        make_reducible(graph)
        return graph

    def _bind_parameters(self) -> None:
        func = self.func
        self.memory_parameters: dict[str, int] = {}
        if not func.ret_type.is_void and self.layouts.in_memory(func.ret_type):
            self.result_local = self.new_local(I64)
        for arg in func.args:
            self.types[arg.name] = arg.type
            leaves = self.layouts.leaves(arg.type)
            if leaves is None:
                self.memory_parameters[arg.name] = self.new_local(I64)
                continue
            self.locals[arg.name] = [self.new_local(scalar_code(leaf)) for _offset, leaf in leaves]
        if self.variadic:
            self.variadic_local = self.new_local(I64)

    def _normalize_parameters(self) -> None:
        """A caller owes nothing above the width of a narrow argument."""
        for arg in self.func.args:
            if arg.type.is_int and arg.type.width < 32 and self.uses.get(arg.name, 0):
                local = self.locals[arg.name][0]
                self.raw_get(local)
                self.normalize(arg.type)
                self.local_set(local)
                self.last_set_end = -1

    def emit(self) -> FunctionCode:
        func = self.func
        self.variadic = takes_variadic_arguments(func)
        self.signature = self.layouts.signature(func.ret_type, [arg.type for arg in func.args], self.variadic)
        self.leaves: list[int] = []
        self.dead: set[tuple[int, int]] = set()
        self._bind_parameters()
        parameter_count = len(self.local_types)
        self.frame_local = self.new_local(I64)
        self._collect()
        self._find_aliases()
        self._plan_frame()
        self._plan_values()
        self._normalize_parameters()
        self.graph = self._build_graph()
        emit_structured(self.graph, self)
        self.op(OP_UNREACHABLE)
        self.op(OP_END)
        return self._assemble(parameter_count)

    def _assemble(self, parameter_count: int) -> FunctionCode:
        """Put the locals and the frame code around the finished body.

        The frame's size is known only now; every return recorded its place.
        """
        head = bytearray(local_declarations(self.local_types[parameter_count:]))
        relocations: list[tuple[int, int, str, int]] = []
        size = _align_to(self.frame_size, 16)
        framed = self.uses_frame
        restore = b""
        if framed:
            head.append(OP_GLOBAL_GET)
            relocations.append((len(head), R_GLOBAL_INDEX_LEB, STACK_POINTER, 0))
            head.extend(padded_uleb(0, 5))
            if size:
                head.append(OP_I64_CONST)
                head.extend(sleb(size))
                head.append(I64_BINARY["sub"])
            head.append(OP_LOCAL_TEE)
            head.extend(uleb(self.frame_local))
            head.append(OP_GLOBAL_SET)
            relocations.append((len(head), R_GLOBAL_INDEX_LEB, STACK_POINTER, 0))
            head.extend(padded_uleb(0, 5))
            code = bytearray([OP_LOCAL_GET])
            code.extend(uleb(self.frame_local))
            if size:
                code.append(OP_I64_CONST)
                code.extend(sleb(size))
                code.append(I64_BINARY["add"])
            code.append(OP_GLOBAL_SET)
            restore = bytes(code)
        out = head
        position = 0
        pending = 0
        for place in self.leaves + [len(self.code)]:
            while pending < len(self.relocations) and self.relocations[pending][0] < place:
                offset, kind, symbol, addend = self.relocations[pending]
                relocations.append((len(out) + offset - position, kind, symbol, addend))
                pending += 1
            out.extend(self.code[position:place])
            position = place
            if framed and place < len(self.code):
                out.extend(restore)
                relocations.append((len(out), R_GLOBAL_INDEX_LEB, STACK_POINTER, 0))
                out.extend(padded_uleb(0, 5))
        return FunctionCode(bytes(out), relocations)


__all__ = [
    "FunctionCode", "FunctionEmitter", "UMULH_HELPER", "instruction_destination",
    "instruction_operands", "instruction_result_type", "INT32",
]
