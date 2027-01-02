from __future__ import annotations

"""Typed x64 MIR lowering, opt-in experiment.

A function chooses MIR or the entire legacy route. All allocated operands
belong to the MIR graph; the late frame-slot allocator is not run here.
"""

from . import self_backend_x86_64_linux as x64
from .self_backend_ir import TypeDesc, PARSED_INSTRUCTION_KINDS, _interned_operands, one_bit_operation, one_bit_predicate
from .self_backend_parse import const_int_from_value
from .self_backend_kernel import IndexedFunctionKernel, get_indexed_function_kernel
from .self_backend_sysv_aggregates import classes, returned
from .self_backend_value_arena import CompilerInt2
from . import self_backend_x86_mir_vector as vector
from .self_backend_x86_mir import (
    X86MIRFunction, X86MIRAllocation, build_x86_mir, allocate_x86_mir,
    _bits, _SYSCALL_OPERANDS, _THREAD_LOCAL_ADDRESS,
    _instruction_suffixes, _SIGNED_OVERFLOW, SYSV_ABI, VECTOR_CALLS, WIN64_ABI,
)
from .x86_64_constant_division import quotient_lines, remainder_lines
from .x86_64_register_copies import _GP_NAMES, _REG_BASE, _WIDTH_SLOTS, _IMMEDIATE_RANGES
from .self_backend_aarch64_darwin_tail_calls import (
    aarch64_tail_call_id_for_block, plan_aarch64_tail_calls, require_planned_tail_calls,
)
from .self_backend_call_flags import (
    FRAME_DEPTH, FRAME_ENTER, FRAME_LIMIT, FRAME_STATE, FRAME_TOP, IS_THREAD_WORD_SET,
    RECORD_BACK, RECORD_CODE, RECORD_LINE, ZERO_WHILE_CLEAR,
)
from .self_backend_x86_frame import fixed_frame_padding, emit_fixed_frame_padding
from .self_backend_x86_mir_clears import cleared_at_once, roots_cleared_at_once
from .self_backend_x86_mir_layout import ending_blocks, ordered_blocks


class MIRUnsupported(Exception):
    pass


_CONDITIONS = {"eq":"e","ne":"ne","slt":"l","sle":"le","sgt":"g","sge":"ge",
               "ult":"b","ule":"be","ugt":"a","uge":"ae"}
# The registers a stopped thread's scan can read a stale pointer from: those
# a callee preserves, and RDI/RSI, which the capture also stores. Every other
# caller-saved register is overwritten or dead before any safepoint.
_SCANNED_OPERATIONS = (
    PARSED_INSTRUCTION_KINDS.index("call"), PARSED_INSTRUCTION_KINDS.index("syscall6"),
)
_ICMP = PARSED_INSTRUCTION_KINDS.index("icmp")
_SELECT = PARSED_INSTRUCTION_KINDS.index("select")
_SCANNED_REGISTERS = (3, 6, 7, 12, 13, 14, 15)


_STORE = PARSED_INSTRUCTION_KINDS.index("store")
_ZERO_BY_XOR = {f"  mov {names[_WIDTH_SLOTS[4]]}, 0": f"  xor {names[_WIDTH_SLOTS[4]]}, {names[_WIDTH_SLOTS[4]]}"
                for names in _GP_NAMES}


def _without_flags(lines: list[str]) -> list[str]:
    """Clear registers by the shorter instruction, which writes the flags."""
    return [_ZERO_BY_XOR.get(line, line) for line in lines]


class Location:
    __slots__=("kind","payload","width")

    def __init__(self,kind:str,payload:int|str,width:int)->None:
        self.kind=kind
        self.payload=payload
        self.width=width

    def __eq__(self,other)->bool:
        return type(other) is Location and self.kind==other.kind and self.payload==other.payload and self.width==other.width

    def key(self):
        if self.kind in ("reg", "slot", "incoming", "outgoing"):
            return self.kind, self.payload
        return None


def _width(ty: TypeDesc) -> int:
    if ty.is_ptr:
        return 8
    if ty.is_int and ty.width in (1, 8, 16, 32, 64):
        return ty.slot_size
    if ty.is_fp and ty.width in (32, 64):
        return ty.width // 8
    raise MIRUnsupported("non-scalar machine operand")


_REGISTER_LOCATIONS=tuple(tuple(Location("reg",index,width) for width in (1,2,4,8))
                          for index in range(16))


def _register(index: int, width: int) -> Location:
    return _REGISTER_LOCATIONS[index][_WIDTH_SLOTS[width]]


_WIDTH_NAMES = {1: "BYTE PTR", 2: "WORD PTR", 4: "DWORD PTR", 8: "QWORD PTR"}


def _reg_text(location: Location) -> str:
    return _GP_NAMES[int(location.payload)][_WIDTH_SLOTS[location.width]]


def _text(location: Location) -> str:
    if location.kind == "reg":
        return _reg_text(location)
    if location.kind == "imm":
        return str(location.payload)
    size = _WIDTH_NAMES[location.width]
    if location.kind == "slot":
        return f"{size} [rbp - {location.payload}]"
    if location.kind == "incoming":
        return f"{size} [rbp + {location.payload}]"
    if location.kind == "outgoing":
        return f"{size} [rsp + {location.payload}]"
    raise MIRUnsupported("not an encoded operand")


def _memory(location: Location) -> bool:
    return location.kind in ("slot", "incoming", "outgoing")


def _alias(a: Location, b: Location) -> bool:
    return a.kind in ("reg","slot","incoming","outgoing") and a.kind==b.kind and a.payload==b.payload


def _moves_only(value: str) -> bool:
    """Whether a register takes ``value`` by moves, which leave the flags alone."""
    if value.startswith("@"):
        return x64._tls_global(value) is None
    return not x64._is_constant_gep_value(value) or bool(x64._constant_gep_operand(value))


def _immediate_ok(location: Location) -> bool:
    lo, hi = _IMMEDIATE_RANGES[location.width]
    return lo <= int(location.payload) <= hi


def _displaced(number: int) -> str:
    return "" if number == 0 else f" + {number}" if number > 0 else f" - {-number}"


#: A constant number of bytes up to this is filled by one store after another.
_FILLED_IN_LINE = 256
# How an operand in the thread's own memory starts.
_THREAD_WORD = "QWORD PTR fs:"


def _store_place(filled: int, count: int) -> int:
    """Where the next store of 16 bytes goes when ``filled`` of ``count`` bytes are filled.

    The last one fills some bytes once more. pcc/proof/filled_bytes.py proves
    that the stores fill the ``count`` bytes and nothing else.
    """
    return filled if filled + 16 <= count else count - 16


def _pieces(count: int) -> list[tuple[int, int]]:
    """The offsets and widths of the moves that cover ``count`` bytes and nothing else."""
    pieces = [(offset, 8) for offset in range(0, count - 7, 8)]
    offset = count & ~7
    for width in (4, 2, 1):
        if count & width:
            pieces.append((offset, width))
            offset += width
    return pieces


def _filled(count: int, byte: int) -> list[str]:
    """Fill ``count`` bytes from r11 on."""
    if byte & 255 or count < 16:
        return x64._fill_address_with_byte("r11", count, byte)
    lines = ["  xorps xmm0, xmm0"]
    filled = 0
    while filled < count:
        place = _store_place(filled, count)
        lines.append(f"  movups XMMWORD PTR [r11 + {place}], xmm0")
        filled = place + 16
    return lines


class Lowerer:
    __slots__=("func","plan","mir","allocation","kernel","pinned","flag_branches","flag_exits","polls","exit_polls",
               "suffix_positions","compact_padding","frame_layout","physical_frame_size","saved_area","outgoing_area","tail_blocks","locations",
               "last_calls","calls_ahead","vector_arguments","next_block","edge_ways","flag_selects","retirable","cold_lines",
               "_retire_register_owner","_retire_register_masks")

    def __init__(self, func, plan, mir: X86MIRFunction, allocation: X86MIRAllocation, compact_padding=None, frame_layout=None):
        self.func = func
        self.plan = plan
        self.mir = mir
        self.allocation = allocation
        self.kernel: IndexedFunctionKernel = get_indexed_function_kernel(func)
        self.pinned = set(mir.pinned)
        # The values that ``retire`` writes something for when they die.
        self.retirable = 0
        for value in mir.values:
            register = allocation.registers[value.value_id]
            if (value.pointer and value.value_id not in self.pinned
                    and (register < 0 or register in _SCANNED_REGISTERS)):
                self.retirable |= 1 << value.value_id
        self.flag_branches: dict[int, str] = {}
        # The same for an exit in the middle of a block, by its edge, and for
        # a select, by its instruction.
        self.flag_exits: dict[int, str] = {}
        self.flag_selects: dict[int, str] = {}
        # A predicate that an exit asks, by its result and then by the edge:
        # the word that has to be 0 for the answer 0, and the lines that ask.
        self.polls: dict[int, tuple[str, list[str]]] = {}
        self.exit_polls: dict[int, tuple[str, list[str]]] = {}
        # The block that lies behind the one at hand, and the ways along
        # edges that no block goes on to, for the end of the function.
        self.next_block=-1
        self.edge_ways: list[str] = []
        # What few runs reach, for the very end of the function.
        self.cold_lines: list[str] = []
        self.suffix_positions=_instruction_suffixes(self.kernel,plan)
        # Whether a number waits in a vector register for a call, or at the start.
        self.vector_arguments=False
        self.compact_padding=compact_padding
        self.frame_layout=frame_layout
        self.physical_frame_size=func.frame_size if frame_layout is None else frame_layout.new_size
        # Only the callee-saved registers this function uses are stored.
        self.saved_area=x64._align_to(8*len(allocation.saved),16)
        self.tail_blocks=frozenset(
            block.block_id for block in mir.blocks
            if aarch64_tail_call_id_for_block(func,block.block_id)>=0) if func.aarch64_tail_call_ids else frozenset()
        # Win64 reserves the argument area, with the callee's home space for
        # four registers, once for the whole function. A tail call leaves the
        # caller's home space to its callee.
        self.outgoing_area=0
        if mir.abi.windows:
            for block in mir.blocks:
                operations=block.instructions[:-1] if block.block_id in self.tail_blocks else block.instructions
                for operation in operations:
                    if operation.fixed_operands or operation.clobbers==mir.abi.caller_mask:
                        self.outgoing_area=max(self.outgoing_area,32,x64._align_to(8*len(operation.fixed_operands),16))
        # A stopped thread is scanned inside a call. Where none can follow in
        # this function, a dead pointer in a register or slot is never seen.
        # Nor does it matter where only the end of the function follows.
        self.last_calls=[]
        self.calls_ahead=[]
        ending=ending_blocks(self.kernel,mir.blocks)
        for block in mir.blocks:
            last=-1
            if not ending[block.block_id]:
                for position,operation in enumerate(block.instructions):
                    if operation.kind in _SCANNED_OPERATIONS:last=position
            self.last_calls.append(last)
            self.calls_ahead.append(last>=0)
        changed=True
        while changed:
            changed=False
            for block in reversed(mir.blocks):
                if not self.calls_ahead[block.block_id] and self._calls_follow(block):
                    self.calls_ahead[block.block_id]=changed=True
        # A virtual value has one immutable physical location; every
        # selector use consumes it rather than reconstructing a projection.
        locations=[]
        for fact in mir.values:
            if fact.addressable:
                offset=self.kernel.alloca_offset(fact.place)
                if frame_layout is not None:offset=frame_layout.remap(offset)
                locations.append(Location("address",offset-fact.displacement,8))
            else:
                register=allocation.registers[fact.value_id]
                if register>=0:locations.append(_register(register,fact.width))
                elif fact.home>=fact.width:locations.append(Location("slot",fact.home,fact.width))
                else:locations.append(None)
        self.locations=tuple(locations)
        # Lazy, function-local physical occupancy index. Retain the exact
        # immutable assignment tuple as the cache owner; small functions and
        # slot-death paths keep the original live-set traversal.
        self._retire_register_owner: tuple[int, ...] | None = None
        self._retire_register_masks: tuple[int, ...] | None = None

    def _calls_follow(self,block)->bool:
        """Whether a block that this one can go on to has a call ahead."""
        return (any(self.calls_ahead[item] for item in block.successors)
                or any(self.calls_ahead[leave.target] for leave in block.exits))

    def location(self, value: str, ty: TypeDesc) -> Location:
        width = _width(ty)
        value_id = self.kernel.value_id(value)
        if value_id >= 0:
            fact = self.mir.values[value_id]
            if fact.width != width:
                raise MIRUnsupported("mismatched machine operand width")
            if fact.addressable and not ty.is_ptr:
                raise MIRUnsupported("alloca address as scalar")
            word = self.mir.selection.thread_words.get(value_id)
            if word is not None:
                return Location("thread", word, 8)
            location=self.locations[self.mir.selection.aliases.get(value_id,value_id)]
            if location is None:raise MIRUnsupported("missing scalar spill home")
            if location.width != width:
                # The value is the low part of a wider one.
                return Location(location.kind, location.payload, width)
            return location
        if ty.is_fp:
            return Location("imm", vector.constant_bits(value, width), width)
        if value in ("null", "poison", "undef"):
            return Location("imm", 0, width)
        if value == "true":
            return Location("imm", 1, width)
        if value == "false":
            return Location("imm", 0, width)
        integer = const_int_from_value(value)
        if integer is not None:
            if ty.is_int and ty.width == 1:
                integer &= 1
            return Location("imm", integer, width)
        if value.startswith("@") and ty.is_ptr:
            return Location("global", value, 8)
        if ty.is_ptr and x64._is_constant_gep_value(value):
            return Location("constant_gep", value, 8)
        if ty.is_ptr and value.startswith("inttoptrconst:"):
            constant=const_int_from_value(value.split(":",1)[1])
            if constant is not None:return Location("imm",constant,8)
        raise MIRUnsupported("unsupported scalar rematerialization " + value)

    def destination(self, value: str, ty: TypeDesc) -> Location | None:
        if value not in self.func.value_slots:
            return None
        return self.location(value, ty)

    def record(self, value: str, ty: TypeDesc) -> Location | None:
        """The home of a record, or None for one that is all zeros."""
        value_id = self.kernel.value_id(value)
        if value_id < 0:
            if value in ("zeroinitializer", "poison", "undef"):
                return None
            raise MIRUnsupported("record constant")
        location = self.locations[value_id]
        if location is None or location.kind != "slot" or location.width != ty.slot_size:
            raise MIRUnsupported("no home for a record")
        return location

    def part(self, home: Location | None, offset: int, width: int = 8) -> Location:
        """The ``width`` bytes from ``offset`` on of a record."""
        return Location("imm", 0, width) if home is None else Location("slot", int(home.payload) - offset, width)

    def words(self, ty: TypeDesc, source: Location | None, dest: Location | None = None) -> list[tuple[Location, Location]]:
        """The moves of a record's words from one home to another."""
        if dest is None:
            return []
        return [(self.part(dest, offset), self.part(source, offset)) for offset in range(0, ty.slot_size, 8)]

    def copy_words(self, moves: list[tuple[Location, Location]]) -> list[str]:
        lines: list[str] = []
        for dest, source in moves:
            if source.kind == "imm" and _immediate_ok(source):
                lines.append(f"  mov {_text(dest)}, {_text(source)}")
            else:
                lines.extend(self.copy(dest, source))
        return lines

    def record_place(self, instruction_id: int, pointer, pointer_type, lines: list[str]) -> tuple[str, int]:
        """The register, and the number to add to it, that give the address of a record in memory."""
        address = self.memory_operand(instruction_id, pointer, pointer_type, 8, lines)[len("QWORD PTR "):]
        if not address.startswith("["):
            lines.append(f"  lea r11, {address}")
            return "r11", 0
        inside = address[1:-1]
        base, separator, displacement = inside.partition(" + ")
        if not separator:
            base, separator, displacement = inside.partition(" - ")
        if not separator:
            return base, 0
        if displacement.isdecimal():
            return base, int(displacement) if separator == " + " else -int(displacement)
        lines.append(f"  lea r11, [{inside}]")
        return "r11", 0

    def load_record(self, data, instruction_id: int) -> list[str]:
        name, ty, pointer_type, pointer = data[:4]
        if name not in self.func.value_slots:
            return []
        home = self.record(name, ty)
        lines: list[str] = []
        base, displacement = self.record_place(instruction_id, pointer, pointer_type, lines)
        for offset in range(0, ty.slot_size, 8):
            lines.append(f"  mov r10, QWORD PTR [{base}{_displaced(displacement + offset)}]")
            lines.append(f"  mov {_text(self.part(home, offset))}, r10")
        return lines

    def store_record(self, data, instruction_id: int) -> list[str]:
        ty, value, pointer_type, pointer = data[:4]
        home = self.record(value, ty)
        lines: list[str] = []
        base, displacement = self.record_place(instruction_id, pointer, pointer_type, lines)
        if home is None:
            # Zeros have no home, so their record may have any size.
            for offset, width in _pieces(ty.slot_size):
                lines.append(f"  mov {_WIDTH_NAMES[width]} [{base}{_displaced(displacement + offset)}], 0")
            return lines
        for offset in range(0, ty.slot_size, 8):
            word = f"QWORD PTR [{base}{_displaced(displacement + offset)}]"
            lines.extend((f"  mov r10, {_text(self.part(home, offset))}", f"  mov {word}, r10"))
        return lines

    def extract_part(self, data) -> list[str]:
        name, record_type, value, _indices, ty, offset = data
        if name not in self.func.value_slots:
            return []
        home = self.record(value, record_type)
        if ty.is_struct or ty.is_array:
            return self.copy_words([(self.part(self.record(name, ty), at), self.part(home, offset + at))
                                    for at in range(0, ty.slot_size, 8)])
        dest = self.location(name, ty)
        return self.copy(dest, self.part(home, offset, dest.width))

    def insert_part(self, data) -> list[str]:
        name, record_type, value, ty, part, _indices, offset = data
        if name not in self.func.value_slots:
            return []
        dest = self.record(name, record_type)
        lines = self.copy_words(self.words(record_type, self.record(value, record_type), dest))
        if ty.is_struct or ty.is_array:
            home = self.record(part, ty)
            return lines + self.copy_words([(self.part(dest, offset + at, width), self.part(home, at, width))
                                            for at, width in _pieces(ty.slot_size)])
        source = self.location(part, ty)
        return lines + self.copy_words([(self.part(dest, offset, source.width), source)])

    def copy(self, dest: Location, source: Location, scratch: int = 10) -> list[str]:
        if dest.width != source.width:
            raise MIRUnsupported("machine copy width mismatch")
        if _alias(dest, source):
            # Both virtual values use the same logical lane; explicit zext
            # below performs a self 32-bit write when upper bits matter.
            return []
        if dest.kind == "reg":
            if source.kind in ("address", "global", "constant_gep"):
                # An address is formed whole, also for a narrower ptrtoint.
                whole = _text(_register(int(dest.payload), 8))
                if source.kind == "address":
                    return [f"  lea {whole}, [rbp - {source.payload}]"]
                if source.kind == "global":
                    return x64._materialize_global_address(str(source.payload), whole)
                return x64._materialize_constant_gep(str(source.payload), whole)
            if source.kind == "imm" and dest.width == 8 and 0 <= int(source.payload) <= 0xFFFFFFFF:
                # A write of the low half clears the high one, two bytes shorter.
                return [f"  mov {_text(_register(int(dest.payload), 4))}, {_text(source)}"]
            return [f"  mov {_text(dest)}, {_text(source)}"]
        if not _memory(dest):
            raise MIRUnsupported("invalid machine copy destination")
        if source.kind == "reg":
            return [f"  mov {_text(dest)}, {_text(source)}"]
        temporary = _register(scratch, dest.width)
        return self.copy(temporary, source) + self.copy(dest, temporary)

    def parallel(self, assignments: list[tuple[Location, Location]]) -> list[str]:
        # All destinations are physical locations; memory ranges must either
        # be exact aliases or disjoint. A mixed partial overlap uses the
        # stage-all edge buffer rather than an unsafe register copy order.
        spans = []
        for dest, source in assignments:
            for loc in (dest, source):
                if _memory(loc):
                    offset = int(loc.payload)
                    low = offset - loc.width if loc.kind == "slot" else offset
                    high = offset if loc.kind == "slot" else offset + loc.width
                    spans.append((loc.kind, low, high, loc.key()))
        for i, (kind, low, high, key) in enumerate(spans):
            for other_kind, other_low, other_high, other_key in spans[i + 1:]:
                if kind == other_kind and key != other_key and low < other_high and other_low < high:
                    return self.buffered(assignments)
        pending = [(dest, src) for dest, src in assignments if not _alias(dest, src)]
        if len({dest.key() for dest, _source in pending}) != len(pending):
            raise MIRUnsupported("overlapping parallel destinations")
        lines: list[str] = []
        while pending:
            ready = -1
            for i, (dest, _source) in enumerate(pending):
                if not any(j != i and _alias(dest, other_source)
                           for j, (_other_dest, other_source) in enumerate(pending)):
                    ready = i
                    break
            if ready >= 0:
                dest, source = pending.pop(ready)
                lines.extend(self.copy(dest, source))
                continue
            # Park only one cycle source in reserved r11; ordinary
            # memory-to-memory copies use reserved r10. If a second cycle
            # would need r11 before the first is consumed, stage all.
            if any(source.kind == "reg" and source.payload == 11 for _, source in pending):
                return self.buffered(assignments)
            dest, source = pending[0]
            parked = _register(11, source.width)
            lines.extend(self.copy(parked, source))
            pending[0] = (dest, parked)
        return lines

    def buffered(self, assignments: list[tuple[Location, Location]]) -> list[str]:
        # Only PHI/prologue register/frame copies use this fallback.
        if any(dest.kind == "outgoing" or source.kind == "outgoing" for dest, source in assignments):
            raise MIRUnsupported("nested outgoing parallel buffer")
        size = x64._align_to(8 * len(assignments), 16)
        lines = [f"  sub rsp, {size}"] if size else []
        for i, (_dest, source) in enumerate(assignments):
            temp = Location("outgoing", i * 8, source.width)
            lines.extend(self.copy(temp, source))
        for i, (dest, _source) in enumerate(assignments):
            temp = Location("outgoing", i * 8, dest.width)
            lines.extend(self.copy(dest, temp))
        if size:
            lines.append(f"  add rsp, {size}")
        return lines

    def target(self, dest: Location, scratch: int = 10) -> Location:
        return dest if dest.kind == "reg" else _register(scratch, dest.width)

    def right(self, source: Location, lines: list[str], *, mul=False) -> Location:
        if source.kind in ("global", "constant_gep", "address") or (source.kind == "imm" and (mul or not _immediate_ok(source))):
            temporary = _register(11, source.width)
            lines.extend(self.copy(temporary, source))
            return temporary
        return source

    def memory_address(self, pointer: Location, width: int, lines: list[str]) -> str:
        size = {1:"BYTE PTR",2:"WORD PTR",4:"DWORD PTR",8:"QWORD PTR"}[width]
        if pointer.kind == "global" and x64._tls_global(str(pointer.payload)) is None:
            return f"{size} {x64._global_addr(str(pointer.payload))}"
        if pointer.kind == "global" and x64.own_thread_local(str(pointer.payload)):
            return f"{size} {x64.thread_word(str(pointer.payload))}"
        if pointer.kind == "thread":
            return f"{size} {pointer.payload}"
        if pointer.kind == "constant_gep":
            near = x64._constant_gep_operand(str(pointer.payload))
            if near:
                return f"{size} {near}"
        if pointer.kind == "address":
            return f"{size} [rbp - {pointer.payload}]"
        register = pointer if pointer.kind == "reg" else _register(11, 8)
        if register != pointer:
            lines.extend(self.copy(register, pointer))
        return f"{size} [{_text(register)}]"

    def memory_operand(self, instruction_id: int, pointer, pointer_type, width: int, lines: list[str]) -> str:
        """The memory operand of one instruction, with the address it absorbed.

        Only r11 is written: the instruction may hold a value in r10.
        """
        data = self.mir.selection.addresses.get(instruction_id)
        if data is None:
            return self.memory_address(self.location(pointer, pointer_type), width, lines)
        _name, base_type, base_pointer_type, base_name, indices = data
        size = {1:"BYTE PTR",2:"WORD PTR",4:"DWORD PTR",8:"QWORD PTR"}[width]
        base = self.location(base_name, base_pointer_type)
        scratch = _register(11, 8)
        form = self.mir.selection.indices.get(instruction_id)
        offset = x64._gep_constant_byte_offset(base_type, indices) if form is None else None
        if offset is not None:
            if base.kind == "address":
                base_text, offset = "rbp", offset - int(base.payload)
            else:
                if base.kind != "reg":
                    lines.extend(self.copy(scratch, base))
                    base = scratch
                base_text = _text(base)
            if offset == 0:
                return f"{size} [{base_text}]"
            return f"{size} [{base_text} {'+' if offset > 0 else '-'} {abs(offset)}]"
        if form is None:
            form = (indices[0][1], base_type.slot_size, 0)
        return f"{size} {self.indexed_address(base, self.location(form[0], indices[0][0]), form[1], form[2], lines)}"

    def indexed_address(self, base: Location, index: Location, scale: int, displacement: int, lines: list[str]) -> str:
        """``[base + index * scale + displacement]``. Only r11 is written."""
        scratch = _register(11, 8)
        # RSP cannot be an index and is never allocated. With one of the two
        # in memory, r11 carries it; with both, r11 computes the address.
        if index.kind != "reg" and base.kind in ("global", "constant_gep") and _memory(index):
            # No instruction adds the address of a global, so r11 starts as
            # it, and the index is added as often as its scale says.
            lines.extend(self.copy(scratch, base))
            lines.extend([f"  add r11, {_text(index)}"] * scale)
            return f"[r11{_displaced(displacement)}]"
        if index.kind != "reg":
            lines.extend(self.copy(scratch, index))
            if base.kind != "reg":
                shift = {1:0,2:1,4:2,8:3}[scale]
                if shift:
                    lines.append(f"  shl r11, {shift}")
                if base.kind == "address":
                    return f"[rbp + r11{_displaced(displacement - int(base.payload))}]"
                lines.append(f"  add r11, {_text(base)}")
                return f"[r11{_displaced(displacement)}]"
            index = scratch
        elif base.kind == "address":
            scaled = _text(index) + ("" if scale == 1 else f"*{scale}")
            return f"[rbp + {scaled}{_displaced(displacement - int(base.payload))}]"
        elif base.kind != "reg":
            lines.extend(self.copy(scratch, base))
            base = scratch
        scaled = _text(index) + ("" if scale == 1 else f"*{scale}")
        return f"[{_text(base)} + {scaled}{_displaced(displacement)}]"

    def binop(self, data):
        op, dest_name, ty, lhs, rhs = data
        dest = self.destination(dest_name, ty)
        if dest is None:
            return []
        left, right = self.location(lhs, ty), self.location(rhs, ty)
        if ty.is_int and ty.width == 1:
            op = one_bit_operation(op)
        if op in ("udiv", "sdiv", "urem", "srem"):
            return self.divide(op, dest_name, ty, left, right, dest)
        if op == "umulh":
            if dest.width != 8:
                raise MIRUnsupported("narrow high product")
            accumulator, factor = _register(0, 8), _register(10, 8)
            return (self.copy(accumulator, left) + self.copy(factor, right)
                    + ["  mul r10"] + self.copy(dest, _register(2, 8)))
        if op in ("shl", "lshr", "ashr"):
            result = self.target(dest)
            lines=[]
            if right.kind == "imm":
                count = str(int(right.payload) & 0xff)
            else:
                cl = _register(1, 1)
                # Read the count before a result color can overwrite its
                # last-use source. RCX is excluded by the machine constraint.
                lines.extend(self.copy(cl, Location(right.kind, right.payload, 1)))
                count = "cl"
            lines.extend(self.copy(result, left))
            ins = {"shl":"shl","lshr":"shr","ashr":"sar"}[op]
            lines.append(f"  {ins} {_text(result)}, {count}")
            return lines + self.copy(dest, result)
        if op not in ("add", "sub", "mul", "and", "or", "xor") or (op == "mul" and dest.width < 2):
            raise MIRUnsupported("unsupported integer binop")
        result = self.target(dest)
        if _alias(result, right) and not _alias(result, left):
            if op in ("add", "mul", "and", "or", "xor"):
                left, right = right, left
            else:
                result = _register(10, dest.width)
        lines = []
        if left.kind == "reg" and result.width in (4, 8) and not _alias(result, left):
            # Three operands: the sum is an address. What it leaves above the low half of a register has no reader.
            wide, first = _text(_register(int(result.payload), 8)), _text(_register(int(left.payload), 8))
            added = int(right.payload) if right.kind == "imm" else 0
            if op == "sub":
                added = -added
            if op in ("add", "sub") and added and -2147483648 <= added <= 2147483647:
                return [f"  lea {wide}, [{first}{_displaced(added)}]"] + self.copy(dest, result)
            if op == "add" and right.kind == "reg":
                return [f"  lea {wide}, [{first} + {_text(_register(int(right.payload), 8))}]"] + self.copy(dest, result)
        if op == "mul" and right.kind == "imm" and result.width in (4, 8) and _immediate_ok(right) and (left.kind == "reg" or _memory(left)):
            return [f"  imul {_text(result)}, {_text(left)}, {_text(right)}"] + self.copy(dest, result)
        lines = self.copy(result, left)
        right = self.right(right, lines, mul=(op == "mul"))
        mnemonic = "imul" if op == "mul" else op
        lines.append(f"  {mnemonic} {_text(result)}, {_text(right)}")
        return lines + self.copy(dest, result)

    def divide(self, op, name, ty: TypeDesc, left, right, dest):
        if dest.width not in (4, 8):
            raise MIRUnsupported("narrow divide")
        if dest.width == 8 and right.kind == "imm" and int(right.payload):
            return self.divide_by_constant(op, left, int(right.payload), dest)
        accumulator = _register(0, dest.width)
        divisor = _register(10, dest.width)
        lines = self.copy(accumulator, left) + self.copy(divisor, right)
        signed = op in ("sdiv", "srem")
        if dest.width == 4:
            lines.extend(("  cdq", "  idiv r10d") if signed else ("  xor edx, edx", "  div r10d"))
        elif signed:
            # Same deterministic overflow exception boundary as legacy.
            overflow = x64._value_label(self.func.name, name, "mir_div_overflow")
            division = x64._value_label(self.func.name, name, "mir_div")
            done = x64._value_label(self.func.name, name, "mir_div_done")
            lines.extend(("  mov r11, -9223372036854775808", "  cmp rax, r11", f"  jne {division}",
                          "  cmp r10, -1", f"  je {overflow}", division+":", "  cqo", "  idiv r10",
                          f"  jmp {done}", overflow+":", "  xor edx, edx", done+":"))
        else:
            lines.extend(("  xor rdx, rdx", "  div r10"))
        result = accumulator if op in ("sdiv","udiv") else _register(2,dest.width)
        return lines + self.copy(dest, result)

    def divide_by_constant(self, op, left, divisor, dest):
        signed = op in ("sdiv", "srem")
        divisor &= (1 << 64) - 1
        if signed and divisor >> 63:
            divisor -= 1 << 64
        lines = self.copy(_register(11, 8), left) + quotient_lines(divisor, signed)
        if op in ("sdiv", "udiv"):
            return lines + self.copy(dest, _register(2, 8))
        return lines + remainder_lines(divisor) + self.copy(dest, _register(11, 8))

    def compare(self, data, fused=False, instruction_id=-1):
        op, name, ty, lhs, rhs = data
        dest = self.destination(name, TypeDesc("int", 1))
        if dest is None:
            return []
        lines=[]
        mask = self.mir.selection.masks.get(instruction_id)
        load = self.mir.selection.loads.get(instruction_id)
        if mask is not None and load is not None:
            _type, _operand, bits, op = mask
            load_id, load_data = load
            width = 1 if bits < 256 else _width(load_data[1])
            address = self.memory_operand(load_id, load_data[3], load_data[2], min(width, 4), lines)
            lines.append(f"  test {address}, {bits}")
        elif mask is not None:
            mask_type, operand, bits, op = mask
            source = self.location(operand, mask_type)
            # Only the zero flag is read, so the narrowest form will do.
            width = 1 if bits < 128 else min(4, source.width) if bits < 1 << 31 or source.width == 4 else 8
            source = Location(source.kind, source.payload, width)
            if source.kind not in ("reg", "slot", "incoming"):
                temporary = _register(10, width)
                lines.extend(self.copy(temporary, source))
                source = temporary
            if width == 8:
                # No instruction holds a 64-bit immediate operand.
                constant = _register(11, 8)
                lines.extend(self.copy(constant, Location("imm", bits, 8)))
                lines.append(f"  test {_text(source)}, {_text(constant)}")
            else:
                lines.append(f"  test {_text(source)}, {bits}")
        elif load is not None:
            load_id, load_data = load
            right = self.location(rhs, ty)
            if right.kind != "reg" and not (right.kind == "imm" and _immediate_ok(right)):
                temporary = _register(10, right.width)
                lines.extend(self.copy(temporary, right))
                right = temporary
            address = self.memory_operand(load_id, load_data[3], load_data[2], right.width, lines)
            lines.append(f"  cmp {address}, {_text(right)}")
        else:
            left,right = self.location(lhs,ty),self.location(rhs,ty)
            if left.kind!="reg":
                temporary=_register(10,left.width);lines.extend(self.copy(temporary,left));left=temporary
            if right.kind=="imm" and int(right.payload)==0:
                # Same flags as a comparison with zero, without the immediate.
                lines.append(f"  test {_text(left)}, {_text(left)}")
            else:
                right=self.right(right,lines)
                lines.append(f"  cmp {_text(left)}, {_text(right)}")
        predicate = _CONDITIONS.get(op)
        if predicate is None:
            raise MIRUnsupported("unsupported compare predicate")
        if fused:
            return lines
        result=self.target(dest)
        lines.append("  set"+predicate+" "+_text(result))
        return lines+self.copy(dest,result)

    def cast(self, data):
        op,name,src_ty,value,dst_ty=data
        dest=self.destination(name,dst_ty)
        if dest is None:return []
        source=self.location(value,src_ty)
        target=self.target(dest)
        if op in ("ptrtoint","inttoptr","bitcast") and source.width==dest.width:
            return self.copy(dest,source)
        if op in ("trunc","ptrtoint") and (src_ty.is_int or src_ty.is_ptr) and dst_ty.is_int and source.width>=dest.width:
            if source.kind=="imm":
                number=int(source.payload)&((1<<dst_ty.width)-1)
                if dst_ty.width>1 and number&(1<<(dst_ty.width-1)):number-=1<<dst_ty.width
                return self.copy(dest,Location("imm",number,dest.width))
            truncated=Location(source.kind,source.payload,dest.width)
            lines=self.copy(target,truncated)
            if dst_ty.width==1:lines.append(f"  and {_text(target)}, 1")
            return lines+self.copy(dest,target)
        if op=="inttoptr" and src_ty.is_int and dst_ty.is_ptr:
            op="zext"
        if op in ("zext","sext") and src_ty.is_int and (dst_ty.is_int or dst_ty.is_ptr) and source.width<=dest.width:
            lines=[]
            if source.kind=="imm":
                number=int(source.payload)
                mask=(1<<src_ty.width)-1;number&=mask
                if op=="sext" and number&(1<<(src_ty.width-1)):number-=1<<src_ty.width
                return self.copy(dest,Location("imm",number,dest.width))
            if src_ty.width==1:
                # i1 signed extension is 0/-1, not a byte sign extension.
                low=Location(target.kind,target.payload,1)
                lines=self.copy(low,source)
                lines.append(f"  and {_text(low)}, 1")
                if op=="sext":
                    lines.append(f"  neg {_text(low)}")
                    if dest.width>1:lines.append(f"  movsx {_text(target)}, {_text(low)}")
                elif dest.width>1:
                    lines.append(f"  movzx {_text(target)}, {_text(low)}")
                return lines+self.copy(dest,target)
            if source.width==dest.width:
                return self.copy(dest,source)
            if op=="zext" and source.width==4 and dest.width==8:
                lines=[f"  mov {_text(Location(target.kind,target.payload,4))}, {_text(source)}"]
            elif op=="sext" and source.width==4 and dest.width==8:
                lines=[f"  movsxd {_text(target)}, {_text(source)}"]
            else:
                lines=[f"  mov{'zx' if op=='zext' else 'sx'} {_text(target)}, {_text(source)}"]
            return lines+self.copy(dest,target)
        raise MIRUnsupported("unsupported cast "+op)

    def gep(self,data,instruction_id=-1):
        name,base_ty,ptr_ty,ptr,indices=data
        dest=self.destination(name,TypeDesc("ptr"))
        if dest is None:return []
        pointer=self.location(ptr,ptr_ty)
        target=self.target(dest,11)
        form=self.mir.selection.indices.get(instruction_id)
        if form is not None:
            lines=[]
            address=self.indexed_address(pointer,self.location(form[0],indices[0][0]),form[1],form[2],lines)
            lines.append(f"  lea {_text(target)}, {address}")
            return lines+self.copy(dest,target)
        offset=x64._gep_constant_byte_offset(base_ty,indices)
        if offset is not None:
            if not -2147483648<=offset<=2147483647:raise MIRUnsupported("large GEP displacement")
            if offset==0:return self.copy(dest,pointer)
            lines=[]
            base=pointer if pointer.kind=="reg" else _register(11,8)
            lines.extend(self.copy(base,pointer))
            sign=" + " if offset>0 else " - "
            lines.append(f"  lea {_text(target)}, [{_text(base)}{sign}{abs(offset)}]")
            return lines+self.copy(dest,target)
        if len(indices)!=1:
            raise MIRUnsupported("multi-index variable GEP")
        index_ty,index_name=indices[0]
        index=self.location(index_name,index_ty)
        lines=[]
        base=pointer if pointer.kind=="reg" else _register(11,8)
        lines.extend(self.copy(base,pointer))
        if index.width<8:
            if index.width not in (2,4) or index.kind=="imm":raise MIRUnsupported("narrow variable GEP")
            widened=_register(10,8)
            lines.append(f"  mov{'sxd' if index.width==4 else 'sx'} {_text(widened)}, {_text(index)}")
            index=widened
        elif index.kind!="reg" or index.payload==12:
            widened=_register(10,8);lines.extend(self.copy(widened,index));index=widened
        scale=base_ty.slot_size
        if scale in (1,2,4,8):
            scaled=_text(index) if scale==1 else _text(index)+"*"+str(scale)
            lines.append(f"  lea {_text(target)}, [{_text(base)} + {scaled}]")
        else:
            temporary=_register(10,8)
            if index!=temporary:lines.extend(self.copy(temporary,index))
            if not -2147483648<=scale<=2147483647:raise MIRUnsupported("large GEP scale")
            lines.append(f"  imul r10, r10, {scale}")
            lines.append(f"  lea {_text(target)}, [{_text(base)} + r10]")
        return lines+self.copy(dest,target)

    def loads_stores(self,kind,data,instruction_id):
        load=kind in ("load","load_atomic")
        if load:
            name,ty,ptr_ty,ptr=data[:4]
            extension=self.mir.selection.extensions.get(instruction_id)
            if extension is not None:
                # The loaded value has no other reader than this widening.
                op,name,_source_type,_source,target_type=extension
                dest=self.destination(name,target_type)
                if dest is None:return []
                target=self.target(dest)
                lines=[]
                address=self.memory_operand(instruction_id,ptr,ptr_ty,_width(ty),lines)
                if op=="sext":
                    lines.append(f"  {'movsxd' if ty.width==32 else 'movsx'} {_text(target)}, {address}")
                elif ty.width==32:
                    lines.append(f"  mov {_text(Location(target.kind,target.payload,4))}, {address}")
                else:
                    lines.append(f"  movzx {_text(target)}, {address}")
                return lines+self.copy(dest,target)
            dest=self.destination(name,ty)
            if dest is None:
                return []
            target=self.target(dest)
            lines=[]
            address=self.memory_operand(instruction_id,ptr,ptr_ty,dest.width,lines)
            lines.append(f"  mov {_text(target)}, {address}")
            return lines+self.copy(dest,target)
        ty,value,ptr_ty,ptr=data[:4]
        update=self.mir.selection.updates.get(instruction_id)
        if update is not None:
            op,value=update
            source=self.location(value,ty)
            lines=[]
            if not (source.kind=="reg" or source.kind=="imm" and _immediate_ok(source)):
                target=_register(10,source.width);lines.extend(self.copy(target,source));source=target
            address=self.memory_operand(instruction_id,ptr,ptr_ty,source.width,lines)
            lines.append(f"  {op} {address}, {_text(source)}")
            return lines
        source=self.location(value,ty)
        lines=[]
        seq=kind=="store_atomic" and data[4]=="seq_cst"
        # xchg writes its register operand: keep the original SSA value.
        if seq or not (source.kind=="reg" or source.kind=="imm" and _immediate_ok(source)):
            target=_register(10,source.width);lines.extend(self.copy(target,source));source=target
        address=self.memory_operand(instruction_id,ptr,ptr_ty,source.width,lines)
        lines.append(f"  {'xchg' if seq else 'mov'} {address}, {_text(source)}")
        return lines

    def atomic(self,data,instruction_id):
        dest_name,op,ptr_ty,ptr,ty,value,_ordering=data
        if op not in ("add","sub","xchg","and","or","xor"):
            raise MIRUnsupported("atomicrmw operation")
        # Share the legacy width/type contract before MIR treats pointers as
        # machine words (including when the returned old value is dead).
        x64._atomic_width_check(self.func,"atomicrmw",ty,allow_pointer=op=="xchg")
        dest_id=self.kernel.value_id(dest_name)
        dest=self.destination(dest_name,ty) if dest_id>=0 and self.mir.values[dest_id].used else None
        source=self.location(value,ty)
        temporary=_register(10,source.width)
        lines=[]
        if dest is None and op!="xchg":
            # Nothing reads the old value: one locked operation on memory.
            if not (source.kind=="reg" or source.kind=="imm" and _immediate_ok(source)):
                lines.extend(self.copy(temporary,source));source=temporary
            address=self.memory_operand(instruction_id,ptr,ptr_ty,source.width,lines)
            return lines+[f"  lock {op} {address}, {_text(source)}"]
        if op in ("and","or","xor"):
            accumulator=_register(0,source.width)
            address=self.memory_operand(instruction_id,ptr,ptr_ty,source.width,lines)
            label=x64._value_label(self.func.name,dest_name,"mir_atomic")
            lines.extend((f"  mov {_text(accumulator)}, {address}",label+":"))
            lines.extend(self.copy(temporary,source))
            # A failed exchange reloads the accumulator from memory.
            lines.extend((f"  {op} {_text(temporary)}, {_text(accumulator)}",
                          f"  lock cmpxchg {address}, {_text(temporary)}",f"  jne {label}"))
            return lines+self.copy(dest,accumulator)
        lines.extend(self.copy(temporary,source))
        address=self.memory_operand(instruction_id,ptr,ptr_ty,source.width,lines)
        if op=="sub":lines.append(f"  neg {_text(temporary)}")
        lines.append(f"  {'xchg' if op=='xchg' else 'lock xadd'} {address}, {_text(temporary)}")
        if dest is not None:lines.extend(self.copy(dest,temporary))
        return lines

    def compare_exchange(self,data,instruction_id):
        _name,_pair,ptr_ty,ptr,ty,old,new,_success,_failure=data
        expected=self.location(old,ty)
        desired=self.location(new,ty)
        accumulator=_register(0,expected.width)
        temporary=_register(10,expected.width)
        lines=[]
        address=self.memory_operand(instruction_id,ptr,ptr_ty,expected.width,lines)
        lines.extend(self.copy(accumulator,expected))
        lines.extend(self.copy(temporary,desired))
        lines.append(f"  lock cmpxchg {address}, {_text(temporary)}")
        # The exact adjacent extracts consume RAX and FLAGS; no physical
        # aggregate store, and no other machine instruction may clobber them.
        return lines

    def signed_overflow(self,operation,args):
        """The value in the accumulator, its signed overflow in the flags."""
        (left_ty,left),(right_ty,right)=args
        accumulator=_register(0,left_ty.slot_size)
        lines=self.copy(accumulator,self.location(left,left_ty))
        source=self.right(self.location(right,right_ty),lines,mul=operation=="imul")
        # Like the pair of a compare-exchange, only the adjacent extracts read
        # it, and nothing between here and them writes RAX or the flags.
        lines.append(f"  {operation} {_text(accumulator)}, {_text(source)}")
        return lines

    def extract_pair(self,data,instruction_id):
        name,_aggregate,_source,indices,ty,_offset=data
        _pair,component,condition=self.mir.pair_extracts[instruction_id]
        if tuple(indices)!=(component,):
            raise MIRUnsupported("pair extraction mismatch")
        dest=self.destination(name,ty)
        if dest is None:return []
        if component==0:
            return self.copy(dest,_register(0,dest.width))
        result=self.target(dest)
        return [f"  set{condition} "+_text(result)]+self.copy(dest,result)

    def memory_intrinsic(self,callee,args,operation,live_after):
        if not callee.startswith("llvm.memset.") or len(args)!=4:
            raise MIRUnsupported("unsupported memory intrinsic")
        ptr_ty,ptr=args[0];byte_ty,byte=args[1];size_ty,size=args[2]
        if not ptr_ty.is_ptr or byte_ty.width!=8 or size_ty.width not in (32,64):
            raise MIRUnsupported("memset operand width")
        pointer=self.location(ptr,ptr_ty)
        byte_value=self.location(byte,byte_ty)
        count=self.location(size,size_ty)
        address=_register(11,8)
        lines=self.copy(address,pointer)
        if count.kind=="imm" and byte_value.kind=="imm" and 0<=int(count.payload)<=_FILLED_IN_LINE:
            lines.extend(_filled(int(count.payload),int(byte_value.payload)))
        else:
            if count.width==4:
                # The loops count in RCX: a 32-bit move clears its upper half
                # even when the count already sits in ECX.
                lines.append(f"  mov ecx, {_text(count)}")
            else:
                lines.extend(self.copy(_register(1,count.width),count))
            tag=x64._value_label(self.func.name,str(operation.instruction_id),"mir_memset")
            if byte_value.kind=="imm":
                # Eight bytes at a time, then the rest.
                pattern=(int(byte_value.payload)&255)*0x0101010101010101
                lines.extend(self.copy(_register(0,8),Location("imm",pattern,8)))
                if pattern==0:
                    # Two vector registers a turn while there is room for them.
                    lines.extend(("  xorps xmm0, xmm0","  sub rcx, 32",f"  jb {tag}_rest",tag+"_vectors:",
                                  "  movups XMMWORD PTR [r11], xmm0","  movups XMMWORD PTR [r11 + 16], xmm0",
                                  "  add r11, 32","  sub rcx, 32",f"  jae {tag}_vectors",tag+"_rest:","  add rcx, 32"))
                lines.extend(("  sub rcx, 8",f"  jb {tag}_tail",tag+"_words:",
                              "  mov QWORD PTR [r11], rax","  add r11, 8","  sub rcx, 8",
                              f"  jae {tag}_words",tag+"_tail:","  add rcx, 8",f"  je {tag}_end"))
            else:
                lines.extend(("  test rcx, rcx",f"  je {tag}_end"))
                lines.extend(self.copy(_register(0,1),byte_value))
            lines.extend((tag+"_loop:","  mov BYTE PTR [r11], al","  add r11, 1",
                          "  sub rcx, 1",f"  jne {tag}_loop",tag+"_end:"))
        return lines+self.retire(operation.inputs,live_after)

    def select(self,data,test=""):
        """Move one of two values without a jump. The flags hold the answer to
        ``test`` if there is one, and the condition's register if not."""
        name,ty,cond,true_value,false_value=data
        dest=self.destination(name,ty)
        if dest is None:return []
        lines=[]
        if not test:
            condition=self.location(cond,TypeDesc("int",1))
            if condition.kind=="imm":
                return self.copy(dest,self.location(true_value if int(condition.payload)&1 else false_value,ty))
            if condition.kind!="reg":
                temporary=_register(10,1);lines.extend(self.copy(temporary,condition));condition=temporary
            lines.append(f"  test {_text(condition)}, {_text(condition)}")
            if not (_moves_only(true_value) and _moves_only(false_value)):
                # Finding such an address adds to a register.
                false_label=x64._value_label(self.func.name,name,"mir_select_false")
                done=x64._value_label(self.func.name,name,"mir_select_done")
                return [*lines,f"  je {false_label}",*self.copy(dest,self.location(true_value,ty)),f"  jmp {done}",
                        false_label+":",*self.copy(dest,self.location(false_value,ty)),done+":"]
            test="ne"
        yes,no=self.location(true_value,ty),self.location(false_value,ty)
        if _alias(yes,no):return self.copy(dest,yes)
        # The flags are not asked again before the last line, and no move writes them.
        result=dest if dest.kind=="reg" else _register(10,dest.width)
        if _alias(result,yes):
            yes,no=no,yes
            test=x64._BRANCH_INVERSES["j"+test][1:]
        width=max(4,dest.width)
        if yes.kind!="reg" and not (_memory(yes) and yes.width==width):
            temporary=_register(11,yes.width);lines.extend(self.copy(temporary,yes));yes=temporary
        lines.extend(self.copy(result,no))
        other=_register(int(yes.payload),width) if yes.kind=="reg" else yes
        lines.append(f"  cmov{test} {_text(_register(int(result.payload),width))}, {_text(other)}")
        if result is not dest:lines.extend(self.copy(dest,result))
        return lines

    def call(self,data,operation,live_after,tail=False):
        name,ret_ty,callee,indirect,args,_fixed,vararg,alignments=data
        if vararg or any(alignments):raise MIRUnsupported("unsupported call ABI")
        if not indirect and callee in _THREAD_LOCAL_ADDRESS:
            if len(args)!=1 or not args[0][1].startswith("@") or x64._tls_global(args[0][1]) is None:
                raise MIRUnsupported("thread-local address operand")
            dest=self.destination(name,ret_ty) if name is not None else None
            return [] if dest is None else self.copy(dest,Location("global",args[0][1],8))
        if not indirect and callee.startswith("llvm.trap"):
            if args:raise MIRUnsupported("trap args")
            return ["  ud2"]
        if not indirect and callee in _SIGNED_OVERFLOW:
            return self.signed_overflow(_SIGNED_OVERFLOW[callee],args)
        if not indirect and callee.startswith("llvm.memset."):
            return self.memory_intrinsic(callee,args,operation,live_after)
        entering=False
        if operation.instruction_id in self.mir.selection.frame_calls:
            entering=callee==FRAME_ENTER
            if not entering:return self.unlink_frame(*args[0])
        if not indirect and callee in VECTOR_CALLS:
            return vector.intrinsic(self,name,ret_ty,callee,args)
        # The caller gives the place of a record that no registers hold.
        given=None
        if (ret_ty.is_struct or ret_ty.is_array) and not classes(ret_ty):
            if name not in self.func.value_slots:raise MIRUnsupported("unread record result")
            given=self.record(name,ret_ty)
        locations,stack_size=self.argument_locations([ty for ty,_ in args],0 if given is None else 1)
        lines=[f"  sub rsp, {stack_size}"] if stack_size else []
        assignments=[]
        outgoing_regs=set()
        if given is not None:
            outgoing_regs.add(7)
            assignments.append((_register(7,8),Location("address",int(given.payload),8)))
        for (ty,value),(kind,payload) in zip(args,locations,strict=True):
            if kind=="aggregate_abi_regs":
                home=self.record(value,ty)
                for text,offset,_size,part_kind in payload:
                    if part_kind=="sse":
                        lines.extend(vector.take(self,self.part(home,offset),text));self.vector_arguments=True
                    else:
                        outgoing_regs.add(_REG_BASE[text])
                        assignments.append((_register(_REG_BASE[text],8),self.part(home,offset)))
                continue
            if kind=="stack_byval":
                home=self.record(value,ty)
                lines.extend(self.copy_words([(Location("outgoing",int(payload)+offset,8),self.part(home,offset))
                                              for offset in range(0,ty.slot_size,8)]))
                continue
            source=self.location(value,ty)
            if kind=="reg" and ty.is_fp:
                # No number lies in a vector register, so none is in the way.
                lines.extend(vector.take(self,source,str(payload)));self.vector_arguments=True
                continue
            if kind=="stack_scalar":
                place=Location("outgoing",int(payload),source.width)
                if source.kind=="imm" and _immediate_ok(source):
                    lines.append(f"  mov {_text(place)}, {_text(source)}")
                else:
                    lines.extend(self.copy(place,source))
            elif kind=="reg":
                register=_REG_BASE[str(payload)]
                outgoing_regs.add(register)
                assignments.append((_register(register,source.width),source))
            else:
                raise MIRUnsupported("unsupported scalar ABI location")
        if indirect:
            # RAX carries no argument, and no value lives in it across a call.
            assignments.append((_register(0,8),self.location(callee,TypeDesc("ptr"))))
            outgoing_regs.add(0)
        lines.extend(self.parallel(assignments))
        # Outgoing ABI registers are now the authoritative machine inputs.
        # Never retire a value into a register containing another argument.
        lines.extend(self.retire(operation.inputs,live_after,outgoing_regs))
        lines=_without_flags(lines)
        if entering:
            lines=self.link_frame(operation.instruction_id,lines,args[0][1]!="null")
            dest=self.destination(name,ret_ty) if name is not None else None
            return lines if dest is None else lines+self.copy(dest,_register(0,dest.width))
        if tail:
            # The callee returns to this function's caller. The planner allows
            # it only without stack arguments or roots.
            return lines+self.leave_frame()+["  jmp "+("rax" if indirect else x64._asm_symbol(callee))]
        lines.append("  call "+("rax" if indirect else x64._asm_symbol(callee)))
        if stack_size:lines.append(f"  add rsp, {stack_size}")
        if given is not None:return lines
        if ret_ty.is_struct or ret_ty.is_array:
            if name in self.func.value_slots:
                home=self.record(name,ret_ty)
                for text,offset,_size,part_kind in returned(ret_ty):
                    lines.extend(vector.put(self.part(home,offset),text) if part_kind=="sse"
                                 else self.copy(self.part(home,offset),_register(_REG_BASE[text],8)))
            return lines
        if ret_ty.is_fp:
            dest=self.destination(name,ret_ty) if name is not None else None
            return lines if dest is None else lines+vector.put(dest,"xmm0")
        if name is not None and not ret_ty.is_void:
            dest=self.destination(name,ret_ty)
            if dest is not None:lines.extend(self.copy(dest,_register(0,dest.width)))
        return lines

    def link_frame(self,instruction_id,arguments,recorded):
        """``FRAME_ENTER`` with ``arguments`` for its registers, by the code of the function.

        A count at the limit, which is 0 while a signal waits, goes to the
        runtime. RAX is not 0 where the frame is entered.
        """
        label=x64._value_label(self.func.name,str(instruction_id),"frame")
        depth="QWORD PTR "+x64.thread_word(FRAME_STATE,FRAME_DEPTH)
        top="QWORD PTR "+x64.thread_word(FRAME_STATE,FRAME_TOP)
        self.cold_lines.extend(("",label+"_limit:",*([] if recorded else arguments),
                                "  call "+x64._asm_symbol(FRAME_ENTER),"  jmp "+label+"_entered"))
        lines=[*(arguments if recorded else []),
               "  mov rax, "+depth,
               "  cmp eax, DWORD PTR "+x64._global_symbol_addr(FRAME_LIMIT),
               "  jge "+label+"_limit",
               "  add rax, 1",
               f"  mov {depth}, rax"]
        if recorded:
            lines.extend(("  mov rcx, "+top,
                          f"  mov QWORD PTR [rdi{_displaced(RECORD_LINE)}], 0",
                          f"  mov QWORD PTR [rdi{_displaced(RECORD_BACK)}], rcx",
                          f"  mov QWORD PTR [rdi{_displaced(RECORD_CODE)}], rsi",
                          f"  mov {top}, rdi"))
        lines.append(label+"_entered:")
        return lines

    def unlink_frame(self,ty: TypeDesc,record):
        """``FRAME_LEAVE``. The function has entered its frame, so the count is not 0."""
        lines=[]
        if record!="null":
            home=self.location(record,ty)
            lines.append(f"  mov r11, QWORD PTR [rbp - {int(home.payload)-RECORD_BACK}]")
            lines.append(f"  mov QWORD PTR {x64.thread_word(FRAME_STATE,FRAME_TOP)}, r11")
        lines.append(f"  sub QWORD PTR {x64.thread_word(FRAME_STATE,FRAME_DEPTH)}, 1")
        return lines

    def system_call(self,data,operation,live_after):
        name,arguments=data
        word=TypeDesc("int",64)
        assignments=[(_register(register,8),self.location(value,word))
                     for register,value in zip(_SYSCALL_OPERANDS,arguments,strict=True)]
        lines=self.parallel(assignments)
        lines.extend(self.retire(operation.inputs,live_after,set(_SYSCALL_OPERANDS)))
        lines.extend(("  mov r10, rcx","  syscall"))
        dest=self.destination(name,word) if name is not None else None
        return lines if dest is None else lines+self.copy(dest,_register(0,8))

    def _register_retirement_masks(self, live_after: int) -> tuple[int, ...] | None:
        if (type(self.mir) is not X86MIRFunction
                or type(self.allocation) is not X86MIRAllocation):
            return None
        values = self.mir.values
        registers = self.allocation.registers
        if (type(values) is not tuple or type(registers) is not tuple
                or len(values) < 1024 or len(registers) != len(values)
                or type(live_after) is not int or live_after < 0
                or live_after.bit_length() > len(values)):
            return None
        if self._retire_register_owner is registers:
            return self._retire_register_masks
        # At most sixteen wide masks, not one per virtual value or home.
        # Construction is paid once for a large function's actual register
        # death site. No liveness, coloring or physical assignment changes.
        masks = [0] * 16
        for value_id, register in enumerate(registers):
            if type(register) is not int or register < -1 or register >= 16:
                return None
            if register >= 0:
                masks[register] |= 1 << value_id
        self._retire_register_owner = registers
        self._retire_register_masks = tuple(masks)
        return self._retire_register_masks

    def retire(self,inputs,live_after,except_registers=None):
        if live_after is None:return []
        dying=[]
        needs_slots=False
        for value_id in inputs:
            if value_id<0 or value_id in self.pinned or live_after&(1<<value_id):continue
            value=self.mir.values[value_id]
            if not value.pointer:continue
            register=self.allocation.registers[value_id]
            if register>=0 and register not in _SCANNED_REGISTERS:continue
            dying.append(value_id)
            if register<0:needs_slots=True
        # Most machine operations do not kill a pointer. No live-set
        # projection, slot overlap list or register membership is needed.
        if not dying:return []
        reserved=0
        if except_registers is not None:
            for register in except_registers:reserved|=1<<register
        occupied_slots=[]
        register_masks = None
        if not needs_slots and type(self) is Lowerer:
            register_masks = Lowerer._register_retirement_masks(self, live_after)
        if register_masks is None:
            for value_id in _bits(live_after):
                value=self.mir.values[value_id]
                reg=self.allocation.registers[value_id]
                if reg>=0:reserved|=1<<reg
                elif needs_slots and value.home>=value.width:occupied_slots.append((value.home-value.width,value.home))
        lines=[];seen=set()
        for value_id in dying:
            value=self.mir.values[value_id]
            reg=self.allocation.registers[value_id]
            if reg>=0:
                if (reserved&(1<<reg) or ("reg",reg) in seen
                        or (register_masks is not None and live_after & register_masks[reg])):continue
                lines.append(f"  mov {_text(_register(reg,4))}, 0");seen.add(("reg",reg))
            elif value.home>=8 and not any(value.home-8<high and low<value.home for low,high in occupied_slots):
                if ("slot",value.home) not in seen:
                    lines.append(f"  mov QWORD PTR [rbp - {value.home}], 0");seen.add(("slot",value.home))
        return lines

    def instruction(self,func,block,kernel: IndexedFunctionKernel,block_id,position,ins,kind_id,data,is_volatile):
        operation=self.mir.blocks[block_id].instructions[position]
        if operation.instruction_id!=ins or operation.kind!=kind_id:
            raise MIRUnsupported("MIR/IR instruction mismatch")
        if isinstance(data,int):data=kernel.instruction_data_by_id(ins,block_id,position)
        if ins in self.mir.selection.absorbed:return []
        data=_interned_operands(data);kind=PARSED_INSTRUCTION_KINDS[kind_id]
        live_after=self.allocation.instruction_live_after[block_id][position]
        if kind=="alloca":return []
        if kind=="call":
            tail=block_id in self.tail_blocks and position+1==len(self.mir.blocks[block_id].instructions)
            lines=self.call(data,operation,None if tail else live_after,tail=tail)
            word=self.polled_word(data,block_id,position)
            if not word:return lines
            # A word that is the answer itself leaves nothing to ask.
            self.polls[operation.result]=(word,[] if word.startswith(_THREAD_WORD) else lines)
            return []
        if kind=="syscall6":return self.system_call(data,operation,live_after)
        if kind=="binop":lines=self.binop(data)
        elif kind=="icmp":
            if data[2].is_int and data[2].width==1:
                predicate,name,ty,lhs,rhs=data
                data=(one_bit_predicate(predicate),name,ty,lhs,rhs)
            mir_block=self.mir.blocks[block_id]
            leave=next((item for item in mir_block.exits if item.position==position),None)
            plain=(operation.result>=0 and operation.result not in self.pinned
                   and (block_id,position) not in self.suffix_positions)
            if leave is not None:
                index=mir_block.exits.index(leave)
                later=self.allocation.exit_live[block_id][index]|self.allocation.block_body_live[leave.target]
                fused=plain and not later&(1<<operation.result)
            else:fused=(position+1==len(mir_block.instructions)
                   and operation.result>=0
                   and mir_block.terminator_kind==PARSED_INSTRUCTION_KINDS.index("br_cond")
                   and mir_block.terminator_inputs==(operation.result,)
                   and plain
                   and not (self.allocation.live_out[block_id] & (1<<operation.result)))
            chosen=leave is None and not fused and plain and self._read_by_select_only(block_id,position)
            if fused or chosen:
                mask=self.mir.selection.masks.get(ins)
                condition=_CONDITIONS[data[0] if mask is None else mask[3]]
                if leave is not None:self.flag_exits[leave.edge_id]=condition
                elif chosen:self.flag_selects[mir_block.instructions[position+1].instruction_id]=condition
                else:self.flag_branches[block_id]=condition
            lines=self.compare(data,fused=fused or chosen,instruction_id=ins)
            poll=self.polls.pop(operation.inputs[0],None) if operation.inputs else None
            if poll is not None:
                self.exit_polls[leave.edge_id]=(poll[0],poll[1]+lines if poll[1] else [])
                lines=[]
            if fused:
                # The result lives in FLAGS, not its nominal GPR color.
                if live_after is not None:live_after &= ~(1<<operation.result)
        elif kind=="fcmp":
            fused=self._decides_the_end(block_id,position,operation) and data[0] in vector.COMPARISONS
            if fused:self.flag_branches[block_id]=vector.COMPARISONS[data[0]][1]
            lines=vector.comparison(self,data,fused)
            if fused and live_after is not None:live_after &= ~(1<<operation.result)
        elif kind=="fbinop":lines=vector.arithmetic(self,data)
        elif kind=="fneg":lines=vector.negation(self,data)
        elif kind=="cast":
            lines=vector.conversion(self,data) if data[2].is_fp or data[4].is_fp else None
            if lines is None:lines=self.cast(data)
        elif kind=="gep":lines=self.gep(data,ins)
        elif kind=="load" and (data[1].is_struct or data[1].is_array):lines=self.load_record(data,ins)
        elif kind=="store" and (data[0].is_struct or data[0].is_array):lines=self.store_record(data,ins)
        elif kind in ("load","store","load_atomic","store_atomic"):lines=self.loads_stores(kind,data,ins)
        elif kind=="atomicrmw":lines=self.atomic(data,ins)
        elif kind=="cmpxchg":lines=self.compare_exchange(data,ins)
        elif kind=="extractvalue" and ins in self.mir.pair_extracts:
            _pair,component,condition=self.mir.pair_extracts[ins]
            if component==1 and self._decides_the_end(block_id,position,operation):
                # The branch reads the flags of the operation.
                self.flag_branches[block_id]=condition;lines=[]
                if live_after is not None:live_after &= ~(1<<operation.result)
            else:lines=self.extract_pair(data,ins)
        elif kind=="extractvalue":lines=self.extract_part(data)
        elif kind=="insertvalue":lines=self.insert_part(data)
        elif kind=="select":lines=self.select(data,self.flag_selects.get(ins,""))
        elif kind=="freeze":
            name,ty,value=data;dest=self.destination(name,ty);lines=[] if dest is None else self.copy(dest,self.location(value,ty))
        elif kind=="fence":
            # Same legacy x86-TSO seq_cst fence; other orders require none.
            lines=x64._emit_memory_instruction(func,kind,data)
            if lines is None:raise MIRUnsupported("fence form")
        else:raise MIRUnsupported("machine operation "+kind)
        if position>self.last_calls[block_id] and not self._calls_follow(self.mir.blocks[block_id]):
            return lines
        retired=self.retire(operation.inputs,live_after)
        # A test that an exit or the terminator reads, and a pair whose second
        # part is still to be read, left their answer in the flags.
        if kind not in ("icmp","fcmp","cmpxchg","extractvalue"):retired=_without_flags(retired)
        return lines+retired

    def _decides_the_end(self,block_id,position,operation)->bool:
        """Whether the block branches by the comparison at ``position``, its last instruction, and nothing else reads it."""
        block=self.mir.blocks[block_id]
        return (position+1==len(block.instructions) and operation.result>=0
                and block.terminator_kind==PARSED_INSTRUCTION_KINDS.index("br_cond")
                and block.terminator_inputs==(operation.result,)
                and operation.result not in self.pinned and (block_id,position) not in self.suffix_positions
                and all(leave.position!=position for leave in block.exits)
                and not self.allocation.live_out[block_id]&(1<<operation.result))

    def _read_by_select_only(self,block_id,position):
        """Whether the next instruction chooses by the comparison at ``position`` and nothing else reads it."""
        block=self.mir.blocks[block_id];result=block.instructions[position].result
        if position+1>=len(block.instructions) or self.allocation.live_out[block_id]>>result&1 or result in block.terminator_inputs:
            return False
        chooser=block.instructions[position+1]
        if chooser.kind!=_SELECT or chooser.instruction_id in self.mir.selection.absorbed or chooser.inputs.count(result)!=1:
            return False
        _name,_type,condition,yes,no=_interned_operands(self.kernel.instruction_data_by_id(chooser.instruction_id,block_id,position+1))
        return (self.kernel.value_id(condition)==result and _moves_only(yes) and _moves_only(no)
                and all(result not in later.inputs for later in block.instructions[position+2:])
                and all(leave.condition!=result for leave in block.exits))

    def polled_word(self,data,block_id,position):
        """The word that answers the predicate called at ``position``, if the next
        instruction is an exit's test and nothing else reads the answer.

        A program for ELF has the runtime's thread-locals at constant distances
        from its thread pointer, so the thread's own word is one operand and
        is the answer. Elsewhere a word of the process answers while it is 0."""
        _name,_type,callee,indirect,args,_fixed,_vararg,_alignments=data
        if indirect or args or callee not in ZERO_WHILE_CLEAR:return ""
        block=self.mir.blocks[block_id];result=block.instructions[position].result
        index=next((index for index,leave in enumerate(block.exits) if leave.position==position+1),-1)
        if index<0 or any(leave.position==position for leave in block.exits):return ""
        test=block.instructions[position+1];leave=block.exits[index]
        predicate,_test_name,_operand_type,_left,right=_interned_operands(
            self.kernel.instruction_data_by_id(test.instruction_id,block_id,position+1))[:5]
        later=self.allocation.exit_live[block_id][index]|self.allocation.block_body_live[leave.target]
        if (test.kind!=_ICMP or test.inputs!=(result,) or predicate!="ne" or const_int_from_value(right)!=0
                or later&(1<<result|1<<test.result) or result in self.pinned or test.result in self.pinned
                or (block_id,position) in self.suffix_positions or (block_id,position+1) in self.suffix_positions):
            return ""
        if not self.mir.abi.windows and not x64._PIC_OBJECT:
            return f"QWORD PTR {x64.thread_word(IS_THREAD_WORD_SET[callee])}"
        symbol,offset=ZERO_WHILE_CLEAR[callee]
        place=x64._constant_gep_operand(f"gepconst:{symbol}:{offset}")
        return "QWORD PTR "+place if place else ""

    def leave(self,block_id,index,cold_lines):
        """The exit ``index`` of a block: fall through unless its condition holds.

        A shared frame landing gets the number of the raise site in its slot,
        and a pointer that only the other way needs is retired, in a stub
        after the function's blocks.
        """
        block=self.mir.blocks[block_id];leave=block.exits[index];kernel=self.kernel
        after=self.allocation.exit_live[block_id][index]
        entering=self.allocation.block_body_live[leave.target]
        name=kernel.block_names[leave.target]
        target=x64._block_label(self.func.name,name)
        payload=kernel.inline_error_edge_payload(leave.edge_id)
        landing=kernel.inline_error_landing_slot(leave.target) if payload>=0 else -1
        moves=[]
        if landing>=0:
            place=self.locations[landing]
            if place is None or place.kind!="address":raise MIRUnsupported("no frame slot for an error landing")
            moves.append(f"  mov DWORD PTR [rbp - {place.payload}], {payload}")
        if self.calls_ahead[leave.target]:moves.extend(self.retire(_bits(after&self.retirable&~entering),entering))
        if moves:
            stub=x64._block_label(self.func.name,name+".edge."+str(leave.edge_id))
            cold_lines.extend(("",stub+":"));cold_lines.extend(_without_flags(moves));cold_lines.append("  jmp "+target)
            target=stub
        condition=self.flag_exits.get(leave.edge_id,"")
        lines=[]
        poll=self.exit_polls.get(leave.edge_id)
        if poll is not None and not poll[1]:
            lines.extend((f"  cmp {poll[0]}, 0","  jne "+target))
        elif poll is not None:
            # The word is nearly always 0, and the predicate then is not asked.
            word,asked=poll
            asks=x64._block_label(self.func.name,name+".asks."+str(leave.edge_id))
            lines.extend((f"  cmp {word}, 0","  jne "+asks,asks+".no:"))
            cold_lines.extend(("",asks+":"));cold_lines.extend(asked)
            cold_lines.extend(("  j"+condition+" "+target,"  jmp "+asks+".no"))
        elif condition:
            lines.append("  j"+condition+" "+target)
        else:
            value=self.locations[leave.condition]
            if value is None:raise MIRUnsupported("no place for an exit condition")
            if value.kind!="reg":
                temporary=_register(10,1);lines.extend(self.copy(temporary,value));value=temporary
            lines.extend((f"  test {_text(value)}, {_text(value)}","  jne "+target))
        if leave.position<=self.last_calls[block_id] or self._calls_follow(block):
            lines.extend(_without_flags(self.retire(_bits(entering&self.retirable&~after),after)))
        return lines

    def leave_by_edge(self,func,kernel: IndexedFunctionKernel,edge_id,cold_lines):
        block_id=kernel.inline_error_edge_source_block(edge_id)
        span: CompilerInt2=kernel.inline_error_edge_span(block_id)
        return self.leave(block_id,edge_id-span.first,cold_lines)

    def argument_locations(self,types,first=0):
        """Where each argument travels, and the bytes a call pushes."""
        if not self.mir.abi.windows:
            locations,total,_fp=x64._iter_arg_locations(types,gp_index=first)
            return locations,x64._align_to(total,16)
        if any(ty.is_fp or ty.is_struct or ty.is_array for ty in types):
            raise MIRUnsupported("unsupported scalar ABI location")
        registers=self.mir.abi.argument_registers
        return [("reg",_text(_register(registers[index],8))) if index<len(registers) else ("stack_scalar",8*index)
                for index in range(len(types))],0

    def prologue(self):
        from .definition_linkage import checked_function_definition_linkage
        linkage=checked_function_definition_linkage(self.func,self.mir.abi.triple)
        symbol=x64._asm_symbol(self.func.name)
        lines=["",".text",".p2align 4, 0x90"]
        if self.func.is_global:lines.append(".globl "+symbol)
        if linkage=="external_odr":lines.append(".weak "+symbol)
        windows=self.mir.abi.windows
        lines.append(".type "+symbol+", @function")
        if windows:
            lines.extend((".seh_proc "+symbol,symbol+":","  push rbp","  .seh_pushreg rbp","  mov rbp, rsp"))
        else:lines.extend((symbol+":","  push rbp","  mov rbp, rsp"))
        saved=[_text(_register(reg,8)) for reg in self.allocation.saved]
        if not windows:
            # Nothing lies under the saved registers here. Pushed, they take
            # one or two bytes each and not five.
            if self.physical_frame_size:lines.append(f"  sub rsp, {self.physical_frame_size}")
            if len(saved)%2:lines.append("  push 0")
            lines.extend("  push "+reg for reg in reversed(saved))
        else:
            total=self.physical_frame_size+self.saved_area+self.outgoing_area
            if total>=4096:
                lines.extend((f"  mov eax, {total}","  call __pcc_chkstk","  sub rsp, rax"))
            elif total:lines.append(f"  sub rsp, {total}")
            if total:lines.append(f"  .seh_stackalloc {total}")
            for index,reg in enumerate(saved):
                offset=self.outgoing_area+8*index
                lines.extend((f"  mov QWORD PTR [rsp + {offset}], {reg}",f"  .seh_savereg {reg}, {offset}"))
            lines.append("  .seh_endprologue")
            if len(saved)%2:
                lines.append(f"  mov QWORD PTR [rsp + {self.outgoing_area+self.saved_area-8}], 0")
        if self.compact_padding is not None:
            lines.extend(emit_fixed_frame_padding(self.compact_padding))
        else:
            lines.extend(emit_fixed_frame_padding(fixed_frame_padding(self.func,self.plan)))
            # Physical homes retained only as nominal layout until a separate
            # compact-frame proof. Zero complete private qword-only homes when
            # no value sharing the span requires a physical store.
            kept=[]
            omitted=set()
            for value in self.mir.values:
                if value.home<value.width:continue
                if self.allocation.registers[value.value_id]<0:
                    kept.append((value.home-value.width,value.home))
                elif value.width==8:
                    omitted.add(value.home)
            for home in sorted(omitted):
                if not any(home-8<high and low<home for low,high in kept):
                    lines.append(f"  mov QWORD PTR [rbp - {home}], 0")
        hidden=self.func.hidden_sret_slot
        locations,_stack=self.argument_locations([arg.type for arg in self.func.args],0 if hidden is None else 1)
        assignments=[]
        if hidden is not None:assignments.append((self.hidden_place(),_register(7,8)))
        numbers=[]
        for arg,(kind,payload) in zip(self.func.args,locations,strict=True):
            if arg.type.is_struct or arg.type.is_array:
                if arg.name not in self.func.value_slots:continue
                home=self.record(arg.name,arg.type)
                if kind=="stack_byval":
                    assignments.extend((self.part(home,offset),Location("incoming",16+int(payload)+offset,8))
                                       for offset in range(0,arg.type.slot_size,8))
                    continue
                if kind!="aggregate_abi_regs":raise MIRUnsupported("formal record ABI location")
                for text,offset,_size,part_kind in payload:
                    if part_kind=="sse":numbers.append((self.part(home,offset),text))
                    else:assignments.append((self.part(home,offset),_register(_REG_BASE[text],8)))
                continue
            dest=self.destination(arg.name,arg.type)
            if dest is None:continue
            if kind=="reg" and arg.type.is_fp:
                numbers.append((dest,str(payload)))
                continue
            if kind=="reg":source=_register(_REG_BASE[str(payload)],dest.width)
            elif kind=="stack_scalar":source=Location("incoming",16+int(payload),dest.width)
            else:raise MIRUnsupported("formal scalar ABI location")
            assignments.append((dest,source))
        lines.extend(self.parallel(assignments))
        for dest,text in numbers:
            self.vector_arguments=True
            lines.extend(vector.put(dest,text))
        return lines

    def hidden_place(self)->Location:
        """Where the function keeps the address its caller gave for the record it returns."""
        offset=self.func.hidden_sret_slot.offset
        return Location("slot",offset if self.frame_layout is None else self.frame_layout.remap(offset),8)

    def give_back(self,ty: TypeDesc,value)->list[str]:
        """Put a returned record or number where the caller reads it."""
        if ty.is_fp:return vector.take(self,self.location(value,ty),"xmm0")
        home=self.record(value,ty)
        if self.func.hidden_sret_slot is None:
            lines=[]
            for text,offset,_size,part_kind in returned(ty):
                lines.extend(vector.take(self,self.part(home,offset),text) if part_kind=="sse"
                             else self.copy(_register(_REG_BASE[text],8),self.part(home,offset)))
            return lines
        lines=self.copy(_register(0,8),self.hidden_place())
        if home is None:
            return lines+[f"  mov {_WIDTH_NAMES[width]} [rax{_displaced(offset)}], 0" for offset,width in _pieces(ty.slot_size)]
        for offset in range(0,ty.slot_size,8):
            lines.extend((f"  mov r10, {_text(self.part(home,offset))}",f"  mov QWORD PTR [rax{_displaced(offset)}], r10"))
        return lines

    def leave_frame(self):
        if not self.mir.abi.windows:
            lines=["  pop "+_text(_register(reg,8)) for reg in self.allocation.saved]
            lines.append("  leave" if self.physical_frame_size or len(lines)%2 else "  pop rbp")
            return lines
        total=self.physical_frame_size+self.saved_area+self.outgoing_area
        lines=[f"  mov {_text(_register(reg,8))}, QWORD PTR [rsp + {self.outgoing_area+8*index}]"
               for index,reg in enumerate(self.allocation.saved)]
        if total:lines.append(f"  add rsp, {total}")
        lines.append("  pop rbp")
        return lines

    def epilogue(self):
        return self.leave_frame()+["  ret"]

    def edge(self,source,target):
        src_id=self.kernel.block_id(source);dst_id=self.kernel.block_id(target)
        if src_id<0 or dst_id<0:raise MIRUnsupported("unknown phi edge")
        assignments=[]
        for dest_id,type_id,incoming_ref in self.mir.edge_copies.get((src_id,dst_id),()):
            dest=self.locations[dest_id]
            if dest is None:continue
            ty=self.kernel.type_desc(type_id)
            if incoming_ref>=0:
                incoming=self.locations[incoming_ref]
                if incoming is None or incoming.width!=dest.width:
                    raise MIRUnsupported("invalid indexed phi source")
            else:
                incoming=self.location(self.kernel.phi_incoming_value(incoming_ref),ty)
            assignments.append((dest,incoming))
        # The branch to this edge has read the flags.
        lines=self.parallel(assignments)
        if self.calls_ahead[dst_id]:
            lines.extend(self.retire(self.mir.edge_uses.get((src_id,dst_id),()),self.allocation.block_body_live[dst_id]))
        return _without_flags(lines)

    def terminator(self,func,block_name,term):
        kind=term.kind;data=term.data
        if self.tail_blocks and self.kernel.block_id(block_name) in self.tail_blocks:return []
        if kind=="ret_void":return self.epilogue()
        if kind=="ret":
            ty,value=data
            if ty.is_fp or ty.is_struct or ty.is_array:return self.give_back(ty,value)+self.epilogue()
            source=self.location(value,ty);result=_register(0,source.width)
            lines=self.copy(result,source)
            # Nothing of this frame survives the return, and the caller-saved
            # registers are dead in the caller.
            return lines+self.epilogue()
        if kind=="br":
            target=data[0]
            return self.edge(block_name,target)+["  jmp "+x64._block_label(func.name,target)]
        if kind=="br_cond":
            cond,true_target,false_target=data
            fused=self.flag_branches.get(self.kernel.block_id(block_name),"")
            value=self.location(cond,TypeDesc("int",1))
            if true_target==false_target:
                return self.edge(block_name,true_target)+["  jmp "+x64._block_label(func.name,true_target)]
            if value.kind=="imm" and not fused:
                target=true_target if int(value.payload)&1 else false_target
                return self.edge(block_name,target)+["  jmp "+x64._block_label(func.name,target)]
            lines=[]
            true_moves=self.edge(block_name,true_target)
            false_moves=self.edge(block_name,false_target)
            true_block=x64._block_label(func.name,true_target)
            false_block=x64._block_label(func.name,false_target)
            # Only actual parallel-copy/retirement work requires an edge
            # stub. The other edge runs inline, as in the legacy selector.
            true_label=x64._edge_label(func.name,block_name,true_target) if true_moves else true_block
            if not fused:
                if value.kind!="reg":
                    temporary=_register(10,1);lines.extend(self.copy(temporary,value));value=temporary
                lines.append(f"  test {_text(value)}, {_text(value)}")
                fused="ne"
            true_way=([true_label+":"] if true_moves else [])+true_moves+["  jmp "+true_block]
            false_way=false_moves+["  jmp "+false_block]
            if self.kernel.block_id(true_target)==self.next_block:
                # The block that lies next is reached without a jump. What
                # the other edge moves waits behind the function's blocks.
                if false_moves:
                    false_block=x64._edge_label(func.name,block_name,false_target)
                    self.edge_ways.extend(["",false_block+":"]+false_way)
                lines.append("  "+x64._BRANCH_INVERSES["j"+fused]+" "+false_block)
                return lines+true_way
            lines.append("  j"+fused+" "+true_label)
            lines.extend(false_way)
            if true_moves:self.edge_ways.extend([""]+true_way)
            return lines
        if kind=="switch":
            ty,name,default,cases=data
            value=self.location(name,ty)
            lines=[]
            if value.kind!="reg":
                temporary=_register(10,value.width);lines.extend(self.copy(temporary,value));value=temporary
            targets=[];moves_by_target={}
            def target_label(target):
                if target not in moves_by_target:
                    targets.append(target)
                    moves_by_target[target]=self.edge(block_name,target)
                return (x64._edge_label(func.name,block_name,target)
                        if moves_by_target[target] else x64._block_label(func.name,target))
            for case,target in cases:
                right=Location("imm",case,value.width);right=self.right(right,lines)
                lines.append(f"  cmp {_text(value)}, {_text(right)}")
                lines.append("  je "+target_label(target))
            lines.append("  jmp "+target_label(default))
            for target in targets:
                moves=moves_by_target[target]
                if not moves:continue
                lines.extend(("",x64._edge_label(func.name,block_name,target)+":"))
                lines.extend(moves)
                lines.append("  jmp "+x64._block_label(func.name,target))
            return lines
        if kind=="unreachable":return ["  ud2"]
        raise MIRUnsupported("unsupported terminator")


def _emit_exact_indexed_mir_blocks(lowerer:Lowerer)->list[str]:
    from .self_backend_emit import _x86_block_id_route_indexes,_record_call_safepoint_at_return
    func=lowerer.func;kernel=lowerer.kernel;plan=lowerer.plan
    entry,suffix,terminator=_x86_block_id_route_indexes(plan,kernel)
    lines=[];cold_lines=lowerer.cold_lines
    order=ordered_blocks(kernel,lowerer.mir.blocks)
    for place,block in enumerate(order):
        block_id=block.block_id;name=kernel.block_names[block_id]
        lowerer.next_block=order[place+1].block_id if place+1<len(order) else -1
        if block_id:lines.append("")
        lines.append(x64._block_label(func.name,name)+":")
        block_entry=entry.get(block_id)
        if block_entry is not None:lines.extend(block_entry)
        block_suffix=suffix.get(block_id)
        leaving=0
        stored=-1
        for position,operation in enumerate(block.instructions):
            instruction_start=len(lines)
            # MIR owns the exact absolute instruction identity and kind;
            # no second metadata/legacy instruction or block projection.
            data=kernel.instruction_data_by_id(operation.instruction_id,block_id,position)
            lines.extend(lowerer.instruction(func,None,kernel,block_id,position,
                operation.instruction_id,operation.kind,data,operation.volatile))
            suffix_start=len(lines)
            if operation.kind==_STORE and not operation.volatile and stored==instruction_start and suffix_start==stored+1:
                # Two stores of the same place, one right after the other.
                place,separator,value=lines[stored].rpartition(", ")
                if "[" not in value and lines[stored-1].startswith(place+separator):
                    lines[stored-1]=lines.pop();suffix_start-=1
            stored=suffix_start if operation.kind==_STORE and not operation.volatile else -1
            if block_suffix is not None and position in block_suffix:
                lines.extend(block_suffix[position])
            _record_call_safepoint_at_return(lines,instruction_start,suffix_start)
            if leaving<len(block.exits) and block.exits[leaving].position==position:
                lines.extend(lowerer.leave(block_id,leaving,cold_lines));leaving+=1
        term_prefix=terminator.get(block_id)
        if term_prefix is not None:lines.extend(term_prefix)
        term=kernel.diagnostic_terminator(block_id)
        lines.extend(lowerer.terminator(func,name,term))
    lines.extend(lowerer.edge_ways)
    lines.extend(cold_lines)
    return lines


_FRAME_ENTRY=("  push rbp","  .seh_pushreg rbp","  mov rbp, rsp")


def _without_unused_frame(lowerer:Lowerer,lines:list[str])->list[str]:
    """Drop the frame record of a function that stores nothing in its frame
    and calls nothing: no return address below it is ever looked up. Source
    debug builds keep the whole frame chain, as on AArch64."""
    if lowerer.physical_frame_size or lowerer.saved_area or lowerer.outgoing_area:return lines
    func=lowerer.func
    if (func.type_context is not None and func.type_context.debug_info is not None
            and func.name in func.type_context.debug_info.functions):return lines
    entry=lines.index(_FRAME_ENTRY[0])
    first=entry
    while lines[first] in _FRAME_ENTRY:first+=1
    body=[line for line in lines[first:] if line!="  pop rbp"]
    if any("rbp" in line or line.startswith("  call ") for line in body):return lines
    return lines[:entry]+body


def _emit_lowered(func,plan,mir,allocation,compact_padding=None,diagnostic_out=None,frame_layout=None):
    lowerer=Lowerer(func,plan,mir,allocation,compact_padding,frame_layout)
    original_blocks,original_map=func.blocks,func.block_map
    try:
        if original_blocks:
            return None
        lines=lowerer.prologue()
        from . import self_backend_emit as shared
        from .self_backend_precise_stackmaps import FunctionStackMapPlan
        from .self_backend_kernel import IndexedFunctionKernel
        exact_plain=(type(plan) is FunctionStackMapPlan and plan.target=="x86_64-linux"
            and plan.packed_records is None and type(lowerer.kernel) is IndexedFunctionKernel
            and shared._ORIGINAL_PLAN_LINE_INDEX is not None
            and getattr(FunctionStackMapPlan,"build_line_index",None) is shared._ORIGINAL_PLAN_LINE_INDEX
            and shared._ORIGINAL_KERNEL_BLOCK_ID is not None
            and getattr(IndexedFunctionKernel,"block_id",None) is shared._ORIGINAL_KERNEL_BLOCK_ID
            and shared._block_line_index_get is shared._ORIGINAL_BLOCK_LINE_GET)
        if exact_plain:
            lines.extend(_emit_exact_indexed_mir_blocks(lowerer))
        else:
            x64._materialize_indexed_control_flow(func,lowerer.kernel)
            lines.extend(shared.emit_function_blocks(
                func,block_label=x64._block_label,
                emit_instruction=x64._emit_instruction,
                emit_terminator=lambda f,b,t:lowerer.terminator(f,b.name,t),
                stack_map_plan=plan,indexed_kernel=lowerer.kernel,
                emit_indexed_instruction=lowerer.instruction,
                emit_indexed_error_edge=lowerer.leave_by_edge,
                _indexed_x86_routes=True,
            ))
        clears=cleared_at_once(_without_unused_frame(lowerer,lines),"xmm15" if lowerer.vector_arguments else "xmm0")
        clears=roots_cleared_at_once(clears,*(("rcx","edx") if mir.abi.windows else ("rdi","esi")))
        lines=x64._thread_x86_jumps(x64._thread_x86_jumps(clears))
        lines.append(plan.end_label+":")
        lines.append(f".size {x64._asm_symbol(func.name)}, .-{x64._asm_symbol(func.name)}")
        if mir.abi.windows:lines.append(".seh_endproc")
        return lines
    except MIRUnsupported as error:
        if diagnostic_out is not None:diagnostic_out["reason"]=str(error)
        return None
    finally:
        func.blocks=original_blocks
        func.block_map=original_map


def emit_x86_mir_function(func,plan,diagnostic_out=None):
    mir=build_x86_mir(func,plan,WIN64_ABI if x64._WINDOWS_ABI else SYSV_ABI)
    if mir is None:
        if diagnostic_out is not None:diagnostic_out["reason"]="admission"
        return None
    from .self_backend_x86_mir_frame import homes_apart
    allocation=allocate_x86_mir(mir,keep_diagnostics=False)
    if allocation.apart is None:
        if diagnostic_out is not None:diagnostic_out["reason"]="pinned values at one home"
        return None
    frame_size=func.frame_size
    mir,func.frame_size=homes_apart(func,mir,allocation)
    try:return _emit_lowered(func,plan,mir,allocation,diagnostic_out=diagnostic_out)
    finally:func.frame_size=frame_size


def emit_x86_mir_compacted(func,plan,globals_,globals_index,diagnostic_out=None,published=True):
    """Emit ``func`` with a compact frame, or return None and leave it as it was.

    The plan of a module without a stack-map table (``published`` is False)
    has no record that a tail call could take away.
    """
    from .self_backend_precise_stackmaps import build_function_stack_map_plan
    ordinary=plan
    abi=WIN64_ABI if x64._WINDOWS_ABI else SYSV_ABI
    plan_aarch64_tail_calls(func,plan,enabled=True,argument_registers=len(abi.argument_registers))
    if func.aarch64_tail_call_ids and published:
        # A tail call leaves no return address here, so it has no record.
        plan=build_function_stack_map_plan(
            func,globals_,target="x86_64-linux",identity_name=x64._stack_map_identity(func.name),
            _globals_index=globals_index,
        )
    result=_emit_x86_mir_compacted(func,plan,globals_,globals_index,diagnostic_out)
    if result is None:func.aarch64_tail_call_ids=[]
    else:require_planned_tail_calls(func)
    if plan is not ordinary:
        discarded=plan if result is None else ordinary
        if discarded.packed_records is not None:discarded.packed_records.close()
    return result


def _emit_x86_mir_compacted(func,plan,globals_,globals_index,diagnostic_out=None):
    from .self_backend_x86_mir_frame import (
        compact_x86_mir_frame,homes_apart,plan_x86_mir_frame,remapped_mir_values,stack_map_remap_is_exact,
        remap_plain_stack_map,
    )
    from .self_backend_precise_stackmaps import build_function_stack_map_plan
    mir=build_x86_mir(func,plan,WIN64_ABI if x64._WINDOWS_ABI else SYSV_ABI)
    if mir is None:
        if diagnostic_out is not None:diagnostic_out["reason"]="admission"
        return None
    allocation=allocate_x86_mir(mir,keep_diagnostics=False)
    if allocation.apart is None:
        if diagnostic_out is not None:diagnostic_out["reason"]="pinned values at one home"
        return None
    mir,_nominal=homes_apart(func,mir,allocation)
    pure_layout=plan_x86_mir_frame(func,plan,mir,allocation)
    pure_plan=remap_plain_stack_map(plan,pure_layout)
    if pure_plan is not None:
        lines=_emit_lowered(
            func,pure_plan,remapped_mir_values(mir,pure_layout,allocation),allocation,
            compact_padding=pure_layout.padding,diagnostic_out=diagnostic_out,frame_layout=pure_layout,
        )
        if lines is None:return None
        if diagnostic_out is not None:
            diagnostic_out["frame_old"]=pure_layout.original_size
            diagnostic_out["frame_new"]=pure_layout.new_size
        return lines,pure_plan
    # Packed/custom route retains the checked mutating oracle.
    layout=compact_x86_mir_frame(func,plan,mir,allocation)
    new_plan=plan
    completed=False
    try:
        if layout.moved:
            new_plan=build_function_stack_map_plan(
                func,globals_,target="x86_64-linux",identity_name=x64._stack_map_identity(func.name),
                _globals_index=globals_index,
            )
            if not stack_map_remap_is_exact(plan,new_plan,layout):
                if diagnostic_out is not None:diagnostic_out["reason"]="stackmap remap mismatch"
                return None
        lines=_emit_lowered(func,new_plan,remapped_mir_values(mir,layout),allocation,
                            compact_padding=layout.padding,diagnostic_out=diagnostic_out)
        if lines is None:return None
        completed=True
        if diagnostic_out is not None:
            diagnostic_out["frame_old"]=layout.original_size
            diagnostic_out["frame_new"]=layout.new_size
        return lines,new_plan
    finally:
        layout.restore(func)
        if new_plan is not plan:
            if completed:
                if plan.packed_records is not None:plan.packed_records.close()
            elif new_plan.packed_records is not None:new_plan.packed_records.close()
