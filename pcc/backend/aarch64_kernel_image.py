"""Link freestanding AArch64 objects into a bootable EL1 kernel image.

A kernel written in pcc-Python defines two functions:

``kernel_main(boot_argument, image_end)``
    Runs once on the boot stack with interrupts masked. ``boot_argument`` is
    x0 as the loader left it; ``image_end`` is the first address after the
    image, its zero-filled data and the boot stack.
``kernel_trap(frame, vector) -> frame``
    Runs for every exception with interrupts masked. ``vector`` is the
    architectural vector index, 0 to 15. The returned frame is resumed, so a
    handler switches tasks by returning another task's frame.

Machine code that Python cannot express is generated here, assembled by pcc's
own assembler and linked as ordinary objects: the entry point, the exception
vectors and the leaf routines behind the ``pcc.unsafe`` kernel intrinsics.
Only the routines a kernel references are linked.
"""
from __future__ import annotations

from .aarch64_system import (
    KERNEL_BARRIERS,
    KERNEL_READABLE_REGISTERS,
    KERNEL_WRITABLE_REGISTERS,
)
from .elf_x86_64 import (
    EM_AARCH64, SHF_ALLOC, SHF_WRITE, SHN_UNDEF, SHT_NOBITS, STB_GLOBAL,
    STT_OBJECT, ElfError, ElfObject, ElfSection, ElfSymbol,
    link_static_executable, parse_static_executable,
)

KERNEL_MAIN = "kernel_main"
KERNEL_TRAP = "kernel_trap"
_ENTRY = "_start"
_VECTORS = "pcc_aarch64_vectors"
_TRAP_ENTRY = "pcc_aarch64_trap_entry"
_RESUME = "pcc_aarch64_resume_frame"
_STACK = "pcc_aarch64_boot_stack"
_IMAGE_END = "pcc_aarch64_image_end"

# The trap frame, in bytes from the frame pointer. x0 to x30 come first at
# 8 bytes each; q0 to q31 come last at 16 bytes each.
FRAME_SP_EL0 = 248
FRAME_ELR = 256
FRAME_SPSR = 264
FRAME_ESR = 272
FRAME_FAR = 280
FRAME_FPCR = 288
FRAME_FPSR = 296
FRAME_VECTORS = 304
FRAME_SIZE = 816

DEFAULT_STACK_SIZE = 65536
_PAGE = 4096
_TEXT = ".section __TEXT,__text,regular,pure_instructions\n"


def _leaf_routines() -> dict[str, str]:
    """Bodies of the finite kernel intrinsic set, by linked symbol."""
    routines = {}
    for register in KERNEL_READABLE_REGISTERS:
        routines["pcc_aarch64_read_" + register] = "  mrs x0, " + register + "\n  ret\n"
    for register in KERNEL_WRITABLE_REGISTERS:
        # A system-register write takes effect only after a context
        # synchronization event; including it leaves no window to forget.
        routines["pcc_aarch64_write_" + register] = (
            "  msr " + register + ", x0\n  isb\n  ret\n"
        )
    for barrier in KERNEL_BARRIERS:
        routines["pcc_aarch64_barrier_" + barrier] = (
            "  " + barrier.replace("_", " ") + "\n  ret\n"
        )
    routines["pcc_aarch64_wait_for_interrupt"] = "  dsb sy\n  wfi\n  ret\n"
    # SMC Calling Convention: x0 to x3 are arguments, x0 is the result, and
    # x4 to x17 are caller-saved under AAPCS64 too.
    routines["pcc_aarch64_hypervisor_call"] = "  hvc #0\n  ret\n"
    routines["pcc_aarch64_secure_monitor_call"] = "  smc #0\n  ret\n"
    routines["pcc_aarch64_tlb_invalidate_all"] = (
        "  dsb ishst\n  tlbi vmalle1is\n  dsb ish\n  isb\n  ret\n"
    )
    # The operand is VA[55:12]; bits 63:44 are not part of the address.
    routines["pcc_aarch64_tlb_invalidate_page"] = (
        "  lsl x0, x0, #8\n  lsr x0, x0, #20\n"
        "  dsb ishst\n  tlbi vaae1is, x0\n  dsb ish\n  isb\n  ret\n"
    )
    return routines


def _function(symbol: str, body: str) -> str:
    return ".globl " + symbol + "\n.p2align 2\n" + symbol + ":\n" + body


def _entry_assembly() -> str:
    return _TEXT + _function(_ENTRY, (
        "  msr daifset, #15\n"
        "  mrs x9, currentel\n"
        "  cmp x9, #4\n"
        "  b.ne L_pcc_kernel_park\n"
        "  msr spsel, #1\n"
        # The boot stack sits directly below the end of the image.
        "  adrp x9, " + _IMAGE_END + "@PAGE\n"
        "  add x9, x9, " + _IMAGE_END + "@PAGEOFF\n"
        "  mov sp, x9\n"
        # Compiled code may use vector registers for ordinary copies.
        "  movz x9, #48, lsl #16\n"
        "  msr cpacr_el1, x9\n"
        "  adrp x9, " + _VECTORS + "@PAGE\n"
        "  add x9, x9, " + _VECTORS + "@PAGEOFF\n"
        "  msr vbar_el1, x9\n"
        "  isb\n"
        "  mov x1, sp\n"
        "  mov x29, xzr\n"
        "  mov x30, xzr\n"
        "  bl " + KERNEL_MAIN + "\n"
        "  msr daifset, #15\n"
        "L_pcc_kernel_park:\n"
        "  wfi\n"
        "  b L_pcc_kernel_park\n"
    ))


def _trap_assembly() -> str:
    save = []
    restore = []
    for register in range(2, 30, 2):
        pair = "x" + str(register) + ", x" + str(register + 1) + ", [sp, #" + str(register * 8) + "]\n"
        save.append("  stp " + pair)
        restore.append("  ldp " + pair)
    for register in range(0, 32, 2):
        pair = ("q" + str(register) + ", q" + str(register + 1) + ", [sp, #"
                + str(FRAME_VECTORS + register * 16) + "]\n")
        save.append("  stp " + pair)
        restore.append("  ldp " + pair)
    state = (
        ("sp_el0", "elr_el1", FRAME_SP_EL0),
        ("spsr_el1", "esr_el1", FRAME_SPSR),
        ("far_el1", "fpcr", FRAME_FAR),
    )
    save.append("  str x30, [sp, #240]\n")
    for first, second, offset in state:
        save.append("  mrs x2, " + first + "\n  mrs x3, " + second + "\n"
                    "  str x2, [sp, #" + str(offset) + "]\n"
                    "  str x3, [sp, #" + str(offset + 8) + "]\n")
    save.append("  mrs x2, fpsr\n  str x2, [sp, #" + str(FRAME_FPSR) + "]\n")
    entry = _function(_TRAP_ENTRY, (
        # The vector slot reserved the frame, saved x0 and x1 and put its
        # index in x1.
        "".join(save)
        + "  mov x0, sp\n"
        # Frame records end here: a stack walk must not cross into the
        # interrupted context.
        + "  mov x29, xzr\n"
        + "  mov x30, xzr\n"
        + "  bl " + KERNEL_TRAP + "\n"
        + "  b " + _RESUME + "\n"
    ))
    # A handler may have unmasked interrupts, and a taken one would overwrite
    # ELR_EL1 and SPSR_EL1 between these writes and ERET.
    resume = _function(_RESUME, (
        "  msr daifset, #15\n"
        "  mov sp, x0\n"
        + "".join(
            "  ldr x2, [sp, #" + str(offset) + "]\n  msr " + register + ", x2\n"
            for register, offset in (
                ("sp_el0", FRAME_SP_EL0), ("elr_el1", FRAME_ELR),
                ("spsr_el1", FRAME_SPSR), ("fpcr", FRAME_FPCR), ("fpsr", FRAME_FPSR),
            )
        )
        + "".join(restore)
        + "  ldr x30, [sp, #240]\n"
        "  ldp x0, x1, [sp]\n"
        "  add sp, sp, #" + str(FRAME_SIZE) + "\n"
        "  eret\n"
    ))
    return _TEXT + entry + resume


def _vector_assembly() -> str:
    lines = [_TEXT, ".globl " + _VECTORS + "\n.p2align 2\n" + _VECTORS + ":\n"]
    for index in range(16):
        slot = [
            "  sub sp, sp, #" + str(FRAME_SIZE) + "\n",
            "  stp x0, x1, [sp]\n",
            "  movz x1, #" + str(index) + "\n",
            "  b " + _TRAP_ENTRY + "\n",
        ]
        slot += ["  nop\n"] * (32 - len(slot))
        lines += slot
    return "".join(lines)


def _aligned_vectors(assembled: ElfObject) -> ElfObject:
    """VBAR_EL1 ignores its low 11 bits, so the table's section carries that alignment."""
    sections = []
    for section in assembled.sections:
        align = section.align
        if section.name == ".text":
            if len(section.data) != 2048:
                raise ElfError("exception vector table has the wrong size")
            align = 2048
        sections.append(ElfSection(
            section.name, section.type, section.flags, align,
            section.data, section.mem_size, section.relocations,
        ))
    return ElfObject(tuple(sections), assembled.symbols, assembled.machine)


def _stack_object(stack_size: int) -> ElfObject:
    """The zero-filled boot stack. Linked last, it also marks the image end."""
    return ElfObject(
        (ElfSection(".bss", SHT_NOBITS, SHF_ALLOC | SHF_WRITE, _PAGE, b"", stack_size),),
        (
            ElfSymbol.null(),
            ElfSymbol(_STACK, 1, 0, stack_size, STB_GLOBAL, STT_OBJECT),
            ElfSymbol(_IMAGE_END, 1, stack_size, 0, STB_GLOBAL, STT_OBJECT),
        ),
        EM_AARCH64,
    )


def symbol_references(objects) -> tuple[set[str], set[str]]:
    """The global symbols OBJECTS define, and those they need from elsewhere."""
    defined = set()
    undefined = set()
    for obj in objects:
        for symbol in obj.symbols:
            if not symbol.name:
                continue
            if symbol.section_index == SHN_UNDEF:
                undefined.add(symbol.name)
            elif symbol.binding == STB_GLOBAL:
                defined.add(symbol.name)
    return defined, undefined - defined


def link_kernel_image(objects, *, load_address: int,
                      stack_size: int = DEFAULT_STACK_SIZE) -> bytearray:
    """Link kernel objects for LOAD_ADDRESS, with identical virtual and physical addresses."""
    from .arm64_elf_driver import assemble_file

    if stack_size < _PAGE or stack_size % 16:
        raise ElfError("kernel boot stack must be a multiple of 16 of at least 4096 bytes")
    objects = list(objects)
    if any(obj.machine != EM_AARCH64 for obj in objects):
        raise ElfError("kernel images require AArch64 objects")
    defined, undefined = symbol_references(objects)
    for symbol in (KERNEL_MAIN, KERNEL_TRAP):
        if symbol not in defined:
            raise ElfError("kernel image does not define " + symbol)
    reserved = sorted(name for name in defined if name == _ENTRY or name.startswith("pcc_aarch64_"))
    if reserved:
        raise ElfError("kernel image redefines the generated symbol " + reserved[0])
    routines = _leaf_routines()
    selected = "".join(
        _function(symbol, routines[symbol]) for symbol in sorted(undefined) if symbol in routines
    )
    objects.append(assemble_file(_entry_assembly()))
    objects.append(_aligned_vectors(assemble_file(_vector_assembly())))
    objects.append(assemble_file(_trap_assembly()))
    if selected:
        objects.append(assemble_file(_TEXT + selected))
    objects.append(_stack_object(stack_size))
    image = link_static_executable(objects, entry=_ENTRY, base_address=load_address)
    parse_static_executable(image)
    return image
