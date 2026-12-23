"""Random LLVM IR functions for comparing two compilations of one program.

``program(seed, triple)`` returns a module whose ``checksum()`` calls every
generated function with fixed inputs and folds the results and the final
contents of the globals into one number. The functions cover what runtime
modules use: integer arithmetic of every width, comparisons that feed
branches and values, loops with phi nodes, loads and stores through folded
addresses, stack slots, thread-local and atomic accesses, direct, indirect
and tail calls with register and stack arguments.
"""

from __future__ import annotations

import random


WIDTHS = (8, 16, 32, 64)
_ORDERS = ("eq", "ne", "slt", "sle", "sgt", "sge", "ult", "ule", "ugt", "uge")
CELLS = 16


class _Function:
    def __init__(self, rng, name, arity, callees):
        self.rng = rng
        self.name = name
        self.arity = arity
        self.callees = callees
        self.lines = []
        self.count = 0
        self.values = {width: [] for width in WIDTHS}
        self.pointers = []

    def fresh(self, prefix="v"):
        self.count += 1
        return f"%{prefix}{self.count}"

    def emit(self, text):
        self.lines.append("  " + text)

    def value(self, width):
        rng = self.rng
        known = self.values[width]
        if known and rng.random() < 0.8:
            return rng.choice(known[-6:] if rng.random() < 0.6 else known)
        bits = rng.choice((3, width - 1, width))
        number = rng.getrandbits(bits)
        if number >= 1 << (width - 1):
            number -= 1 << width
        return str(number)

    def define(self, width, text):
        name = self.fresh()
        self.emit(f"{name} = {text}")
        self.values[width].append(name)
        return name

    def wide(self):
        """An i64 made from any known value."""
        width = self.rng.choice(WIDTHS)
        value = self.value(width)
        if width == 64 or not value.startswith("%"):
            return value if width == 64 else str(int(value))
        return self.define(64, f"{self.rng.choice(('sext', 'zext'))} i{width} {value} to i64")

    def address(self, width):
        """A pointer to one naturally aligned cell of ``width`` bits."""
        rng = self.rng
        base = rng.choice(self.pointers + ["@cells"])
        if rng.random() < 0.3:
            return base
        index = self.define(64, f"and i64 {self.wide()}, {CELLS * 64 // width - 1}")
        pointer = self.fresh("p")
        if rng.random() < 0.5:
            self.emit(f"{pointer} = getelementptr i{width}, ptr {base}, i64 {index}")
            return pointer
        offset = self.define(64, f"mul i64 {index}, {width // 8}")
        self.emit(f"{pointer} = getelementptr i8, ptr {base}, i64 {offset}")
        if rng.random() < 0.5:
            # Images place their globals differently: an address must never
            # reach a value.
            number = self.fresh("n")
            self.emit(f"{number} = ptrtoint ptr {pointer} to i64")
            pointer = self.fresh("p")
            self.emit(f"{pointer} = inttoptr i64 {number} to ptr")
        return pointer

    def condition(self):
        width = self.rng.choice(WIDTHS)
        left = self.value(width)
        if self.rng.random() < 0.3:
            left = self.define(width, f"and i{width} {left}, {self.value(width)}")
            right = "0"
        else:
            right = self.value(width)
        name = self.fresh("c")
        self.emit(f"{name} = icmp {self.rng.choice(_ORDERS)} i{width} {left}, {right}")
        return name

    def step(self):
        rng = self.rng
        width = rng.choice(WIDTHS)
        kind = rng.random()
        if kind < 0.34:
            # Byte products and narrow quotients have no typed route; keep
            # them rare so that most functions take it.
            operation = rng.choice(("add", "sub", "mul", "and", "or", "xor"))
            if operation == "mul" and width == 8 and rng.random() < 0.9:
                operation = "add"
            self.define(width, f"{operation} i{width} {self.value(width)}, {self.value(width)}")
        elif kind < 0.42:
            amount = str(rng.randrange(width))
            if rng.random() < 0.4:
                amount = self.define(width, f"and i{width} {self.value(width)}, {width - 1}")
            self.define(width, f"{rng.choice(('shl', 'lshr', 'ashr'))} i{width} {self.value(width)}, {amount}")
        elif kind < 0.46:
            if width < 32 and rng.random() < 0.9:
                width = rng.choice((32, 64))
            # A divisor in [1, 64] neither traps nor overflows.
            small = self.define(width, f"and i{width} {self.value(width)}, 63")
            divisor = self.define(width, f"add i{width} {small}, 1")
            self.define(width, f"{rng.choice(('sdiv', 'udiv', 'srem', 'urem'))} i{width} {self.value(width)}, {divisor}")
        elif kind < 0.54:
            target = rng.choice(WIDTHS)
            value = self.value(width)
            if target > width:
                self.define(target, f"{rng.choice(('sext', 'zext'))} i{width} {value} to i{target}")
            elif target < width:
                self.define(target, f"trunc i{width} {value} to i{target}")
        elif kind < 0.62:
            condition = self.condition()
            if rng.random() < 0.5:
                self.define(width, f"select i1 {condition}, i{width} {self.value(width)}, i{width} {self.value(width)}")
            else:
                self.define(width, f"zext i1 {condition} to i{width}")
        elif kind < 0.74:
            self.define(width, f"load i{width}, ptr {self.address(width)}, align {width // 8}")
        elif kind < 0.84:
            value = self.value(width)
            self.emit(f"store i{width} {value}, ptr {self.address(width)}, align {width // 8}")
        elif kind < 0.88:
            size = rng.choice((32, 64))
            value = self.value(size)
            operation = rng.choice(("add", "sub", "and", "or", "xor", "xchg"))
            self.define(size, f"atomicrmw {operation} ptr {self.address(size)}, i{size} {value} seq_cst")
        elif kind < 0.91:
            size = rng.choice((32, 64))
            expected, new = self.value(size), self.value(size)
            pair = self.fresh("x")
            self.emit(f"{pair} = cmpxchg ptr {self.address(size)}, i{size} {expected}, i{size} {new} seq_cst seq_cst")
            self.define(size, f"extractvalue {{ i{size}, i1 }} {pair}, 0")
        elif kind < 0.94:
            local = self.fresh("t")
            self.emit(f"{local} = call ptr @llvm.threadlocal.address.p0(ptr @local_cell)")
            old = self.define(64, f"load i64, ptr {local}, align 8")
            new = self.define(64, f"add i64 {old}, {self.wide()}")
            self.emit(f"store i64 {new}, ptr {local}, align 8")
        elif self.callees:
            self.call()

    def call(self, tail=False):
        name, arity = self.rng.choice(self.callees)
        arguments = ", ".join(f"i64 {self.wide()}" for _ in range(arity))
        if self.rng.random() < 0.3:
            index = [callee for callee, _ in self.callees].index(name)
            slot = self.fresh("p")
            self.emit(f"{slot} = getelementptr ptr, ptr @table, i64 {index}")
            target = self.fresh("f")
            self.emit(f"{target} = load ptr, ptr {slot}, align 8")
            name = target
        else:
            name = "@" + name
        return self.define(64, f"call i64 {name}({arguments})")

    def block(self, label):
        self.lines.append(label + ":")

    def text(self):
        rng = self.rng
        arguments = [f"%a{index}" for index in range(self.arity)]
        self.block("entry")
        for _ in range(rng.randrange(3)):
            cell = self.fresh("s")
            self.emit(f"{cell} = alloca [{CELLS} x i64], align 16")
            self.emit(f"call void @llvm.memset.p0.i64(ptr {cell}, i8 {rng.randrange(128)}, i64 {CELLS * 8}, i1 false)")
            self.pointers.append(cell)
        self.values[64].extend(arguments)
        for _ in range(rng.randrange(2, 9)):
            self.step()
        if rng.random() < 0.8:
            self.loop()
        for _ in range(rng.randrange(1, 6)):
            self.step()
        if self.callees and rng.random() < 0.4:
            result = self.call()
        else:
            result = self.wide()
        self.emit(f"ret i64 {result}")
        signature = ", ".join("i64 " + name for name in arguments)
        return f"define i64 @{self.name}({signature}) {{\n" + "\n".join(self.lines) + "\n}\n"

    def loop(self):
        """entry -> head(phi) -> body [-> then | else -> join] -> head -> done."""
        rng = self.rng
        number = self.count
        source = f"before{number}"
        self.emit(f"br label %{source}")
        self.block(source)
        first = self.wide()
        second = self.wide()
        limit = rng.randrange(1, 9)
        saved = {width: list(names) for width, names in self.values.items()}
        pointers = list(self.pointers)
        self.emit(f"br label %head{number}")
        self.block(f"head{number}")
        counter, left, right = (f"%{name}{number}" for name in ("i", "l", "r"))
        self.lines.append(f"  {counter} = phi i64 [ 0, %{source} ], [ {counter}n, %latch{number} ]")
        self.lines.append(f"  {left} = phi i64 [ {first}, %{source} ], [ {left}n, %latch{number} ]")
        self.lines.append(f"  {right} = phi i64 [ {second}, %{source} ], [ {right}n, %latch{number} ]")
        more = self.fresh("c")
        self.emit(f"{more} = icmp slt i64 {counter}, {limit}")
        self.emit(f"br i1 {more}, label %body{number}, label %done{number}")
        self.block(f"body{number}")
        self.values[64].extend((counter, left, right))
        for _ in range(rng.randrange(1, 7)):
            self.step()
        condition = self.condition()
        self.emit(f"br i1 {condition}, label %then{number}, label %else{number}")
        inner = {width: list(names) for width, names in self.values.items()}
        self.block(f"then{number}")
        for _ in range(rng.randrange(1, 5)):
            self.step()
        one = self.wide()
        self.emit(f"br label %latch{number}")
        self.values = {width: list(names) for width, names in inner.items()}
        self.pointers = list(pointers)
        self.block(f"else{number}")
        for _ in range(rng.randrange(1, 5)):
            self.step()
        other = self.wide()
        self.emit(f"br label %latch{number}")
        self.values = inner
        self.pointers = list(pointers)
        self.block(f"latch{number}")
        joined = self.fresh()
        self.lines.append(f"  {joined} = phi i64 [ {one}, %then{number} ], [ {other}, %else{number} ]")
        # Exchanging the two carried values makes the back edge a parallel copy.
        swap = rng.random() < 0.5
        self.emit(f"{left}n = add i64 {right if swap else left}, {joined}")
        self.emit(f"{right}n = xor i64 {left if swap else right}, {self.value(64)}")
        self.emit(f"{counter}n = add i64 {counter}, 1")
        self.emit(f"br label %head{number}")
        self.values = saved
        self.pointers = pointers
        self.block(f"done{number}")
        self.values[64].extend((counter, left, right))


def program(seed: int, triple: str, functions: int = 12) -> str:
    rng = random.Random(seed)
    parts = []
    known = []
    for index in range(functions):
        arity = rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 9))
        name = f"f{index}"
        parts.append(_Function(rng, name, arity, list(known)).text())
        known.append((name, arity))
    table = ", ".join(f"ptr @{name}" for name, _ in known)
    lines = [
        f'target triple = "{triple}"',
        f"@cells = global [{CELLS} x i64] [" + ", ".join(f"i64 {rng.getrandbits(62)}" for _ in range(CELLS)) + "], align 16",
        "@local_cell = thread_local global i64 0, align 8",
        f"@table = global [{len(known)} x ptr] [{table}], align 8",
        "declare ptr @llvm.threadlocal.address.p0(ptr)",
        "declare void @llvm.memset.p0.i64(ptr, i8, i64, i1)",
        "",
        *parts,
        "define i64 @checksum() {",
        "entry:",
    ]
    total = "0"
    for index, (name, arity) in enumerate(known):
        for call in range(2):
            arguments = ", ".join(f"i64 {rng.getrandbits(rng.choice((4, 33, 63)))}" for _ in range(arity))
            lines.append(f"  %q{index}_{call} = call i64 @{name}({arguments})")
            lines.append(f"  %m{index}_{call} = mul i64 {total}, 1000003")
            lines.append(f"  %t{index}_{call} = xor i64 %m{index}_{call}, %q{index}_{call}")
            total = f"%t{index}_{call}"
    for cell in range(CELLS):
        lines.append(f"  %cp{cell} = getelementptr i64, ptr @cells, i64 {cell}")
        lines.append(f"  %cv{cell} = load i64, ptr %cp{cell}, align 8")
        lines.append(f"  %cm{cell} = mul i64 {total}, 1000003")
        lines.append(f"  %ct{cell} = xor i64 %cm{cell}, %cv{cell}")
        total = f"%ct{cell}"
    lines.append(f"  ret i64 {total}")
    lines.append("}")
    return "\n".join(lines) + "\n"


LINUX_START = """.intel_syntax noprefix
.text
.globl _start
.type _start, @function
_start:
  lea rsi, thread_block[rip]
  add rsi, 64
  mov QWORD PTR [rsi], rsi
  mov edi, 4098
  mov eax, 158
  syscall
  mov ebx, 11
  mov r12d, 12
  mov r13d, 13
  mov r14d, 14
  mov r15d, 15
  call checksum
  add rbx, r12
  add rbx, r13
  add rbx, r14
  add rbx, r15
  sub rsp, 16
  mov QWORD PTR [rsp], rax
  mov QWORD PTR [rsp + 8], rbx
  mov edi, 1
  mov rsi, rsp
  mov edx, 16
  mov eax, 1
  syscall
  xor edi, edi
  mov eax, 60
  syscall
.size _start, .-_start
.data
.p2align 4
.type thread_block, @object
.size thread_block, 80
thread_block:
  .zero 80
"""

WINDOWS_START = """.intel_syntax noprefix
.text
.globl random_start
.type random_start, @function
random_start:
  sub rsp, 72
  mov ebx, 11
  mov esi, 12
  mov edi, 13
  mov r12d, 14
  mov r15d, 15
  call checksum
  add rbx, rsi
  add rbx, rdi
  add rbx, r12
  add rbx, r15
  mov QWORD PTR [rsp + 40], rax
  mov QWORD PTR [rsp + 48], rbx
  mov ecx, -11
  call GetStdHandle
  mov rcx, rax
  lea rdx, [rsp + 40]
  mov r8d, 16
  lea r9, [rsp + 56]
  mov QWORD PTR [rsp + 32], 0
  call WriteFile
  xor ecx, ecx
  call ExitProcess
.size random_start, .-random_start
"""


def executable(seed: int, target: str, typed: bool) -> bytes:
    """The image that writes ``checksum()`` and the sum of the registers a
    callee must preserve (65)."""
    import os

    from pcc.backend.owned_object_emit import emit_owned_object

    keys = ("PCC_SELF_X86_TYPED_MIR", "PCC_SELF_X86_TYPED_MIR_COMPACT")
    previous = {key: os.environ.get(key) for key in keys}
    try:
        for key in keys:
            os.environ[key] = "1" if typed else "0"
        data = emit_owned_object(program(seed, target), target)
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    if "windows" in target:
        from pcc.backend import coff_x86_64 as coff
        from pcc.backend.pe_x86_64 import link_executable

        return link_executable([coff.assemble(WINDOWS_START), coff.parse_object(data)],
                               archives=[], entry="random_start")
    from pcc.backend.elf_x86_64 import link_static_executable, parse_relocatable
    from pcc.backend.x86_64_asm_driver import assemble_file

    return link_static_executable([assemble_file(LINUX_START), parse_relocatable(data)])
