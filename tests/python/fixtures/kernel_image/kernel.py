"""A preemptive AArch64 kernel for the QEMU ``virt`` board, in Python only.

It turns on paging, runs two user tasks under timer preemption, and stops a
third one that reads kernel memory. User tasks reach the kernel through the
Linux AArch64 system-call numbers that ``pcc.unsafe`` already emits.
"""
from pcc import i64
from pcc.extern import c_abi_export, c_ptr
from pcc.unsafe import (
    aarch64_barrier,
    aarch64_hypervisor_call,
    aarch64_resume_frame,
    aarch64_sysreg_read,
    aarch64_sysreg_write,
    aarch64_tlb_invalidate_all,
    aarch64_tlb_invalidate_page,
    aarch64_wait_for_interrupt,
    cstr,
    define_global_i64,
    float_to_i64,
    function_addr,
    global_addr,
    i64_to_float,
    int_to_ptr,
    load_i8,
    load_i64,
    ptr_to_int,
    store_i64,
    syscall6,
    volatile_load_i32,
    volatile_store_i32,
    write,
)

__pcc_freestanding__ = True

UART = 0x09000000
GIC_DISTRIBUTOR = 0x08000000
GIC_CPU = 0x08010000
TIMER_INTERRUPT = 30
TIMER_ENABLE = 0x40000000
RAM = 0x40000000
RAM_END = 0x50000000
LOAD_ADDRESS = 0x40200000
BLOCK = 0x200000

# Trap frame offsets; see docs/kernel-images.md.
FRAME_SIZE = 816
FRAME_SP_EL0 = 248
FRAME_ELR = 256
FRAME_SPSR = 264
FRAME_ESR = 272
FRAME_FAR = 280

# Page-table descriptor bits. A data block is executable at no level.
VALID_TABLE = 3
VALID_DEVICE = 0x60000000000405
VALID_BLOCK = 0x701
DATA = 0x60000000000000
USER_ACCESS = 0x40

# TCR_EL1: 39-bit addresses, 4 KiB granule, cached walks, no TTBR1 walks.
TRANSLATION = 0x803519
# SCTLR_EL1: MMU, data cache and instruction cache.
PAGING = 0x1005

# Three spare blocks that check_remap uses.
WINDOW = 0x4F000000
FIRST = 0x4F200000
SECOND = 0x4F400000

TASKS = 3

define_global_i64("next_free", 0)
define_global_i64("ticks", 0)
define_global_i64("kernel_calls", 0)
define_global_i64("switches", 0)
define_global_i64("current", 0)
define_global_i64("running", 0)
define_global_i64("task_table", 0)
define_global_i64("ram_table", 0)


@c_abi_export("get")
def get(cell: c_ptr) -> i64:
    return load_i64(cell, 0)


@c_abi_export("add")
def add(cell: c_ptr, amount: i64) -> None:
    store_i64(cell, 0, load_i64(cell, 0) + amount)


@c_abi_export("put_char")
def put_char(ch: i64) -> None:
    while (volatile_load_i32(int_to_ptr(UART), 0x18) & 32) != 0:
        pass
    volatile_store_i32(int_to_ptr(UART), 0, ch)


@c_abi_export("put_text")
def put_text(text: c_ptr) -> None:
    index: i64 = 0
    ch: i64 = load_i8(text, 0)
    while ch != 0:
        put_char(ch)
        index = index + 1
        ch = load_i8(text, index)


@c_abi_export("put_number")
def put_number(value: i64) -> None:
    if value >= 10:
        put_number(value // 10)
    put_char(48 + value % 10)


@c_abi_export("put_field")
def put_field(name: c_ptr, value: i64) -> None:
    put_text(name)
    put_number(value)


@c_abi_export("power_off")
def power_off() -> None:
    aarch64_hypervisor_call(0x84000008, 0, 0, 0)


@c_abi_export("allocate")
def allocate(size: i64, align: i64) -> i64:
    """Take zeroed memory above the image; nothing is ever freed."""
    cell = global_addr("next_free")
    start: i64 = (load_i64(cell, 0) + align - 1) & (0 - align)
    store_i64(cell, 0, start + size)
    offset: i64 = 0
    while offset < size:
        store_i64(int_to_ptr(start), offset, 0)
        offset = offset + 8
    return start


@c_abi_export("map_block")
def map_block(address: i64, physical: i64, attributes: i64) -> None:
    table = int_to_ptr(get(global_addr("ram_table")))
    index: i64 = (address - RAM) // BLOCK
    store_i64(table, index * 8, physical | attributes | VALID_BLOCK)


@c_abi_export("enable_paging")
def enable_paging(image_end: i64) -> None:
    """Identity-map RAM for the kernel only, with 2 MiB blocks and 39-bit addresses."""
    root: i64 = allocate(4096, 4096)
    ram: i64 = allocate(4096, 4096)
    store_i64(global_addr("ram_table"), 0, ram)
    store_i64(int_to_ptr(root), 0, VALID_DEVICE)
    store_i64(int_to_ptr(root), 8, ram | VALID_TABLE)
    address: i64 = RAM
    while address < RAM_END:
        if address < image_end and address >= LOAD_ADDRESS:
            # Tasks share the kernel image: they may execute it, not read it.
            map_block(address, address, 0)
        else:
            map_block(address, address, DATA)
        address = address + BLOCK
    aarch64_sysreg_write("mair_el1", 0xFF)
    physical_size: i64 = aarch64_sysreg_read("id_aa64mmfr0_el1") & 7
    aarch64_sysreg_write("tcr_el1", TRANSLATION | physical_size << 32)
    aarch64_sysreg_write("ttbr0_el1", root)
    aarch64_tlb_invalidate_all()
    aarch64_sysreg_write("sctlr_el1", aarch64_sysreg_read("sctlr_el1") | PAGING)


@c_abi_export("check_remap")
def check_remap() -> i64:
    """Point one virtual block at two physical blocks in turn."""
    store_i64(int_to_ptr(FIRST), 0, 11)
    store_i64(int_to_ptr(SECOND), 0, 22)
    map_block(WINDOW, FIRST, DATA)
    aarch64_tlb_invalidate_page(WINDOW)
    before: i64 = load_i64(int_to_ptr(WINDOW), 0)
    map_block(WINDOW, SECOND, DATA)
    aarch64_tlb_invalidate_page(WINDOW)
    return before * 100 + load_i64(int_to_ptr(WINDOW), 0)


@c_abi_export("arm_timer")
def arm_timer() -> None:
    aarch64_sysreg_write("cntp_tval_el0", aarch64_sysreg_read("cntfrq_el0") // 1000)
    aarch64_sysreg_write("cntp_ctl_el0", 1)


@c_abi_export("start_interrupts")
def start_interrupts() -> None:
    volatile_store_i32(int_to_ptr(GIC_DISTRIBUTOR), 0, 1)
    volatile_store_i32(int_to_ptr(GIC_DISTRIBUTOR), 0x100, TIMER_ENABLE)
    volatile_store_i32(int_to_ptr(GIC_CPU), 4, 255)
    volatile_store_i32(int_to_ptr(GIC_CPU), 0, 1)
    aarch64_barrier("dsb_sy")
    arm_timer()


@c_abi_export("create_task")
def create_task(task: i64, entry: c_ptr, argument: i64) -> None:
    stack: i64 = allocate(BLOCK, BLOCK)
    map_block(stack, stack, USER_ACCESS | DATA)
    aarch64_tlb_invalidate_page(stack)
    frame: i64 = allocate(16384, 16) + 16384 - FRAME_SIZE
    store_i64(int_to_ptr(frame), 0, argument)
    store_i64(int_to_ptr(frame), FRAME_SP_EL0, stack + BLOCK)
    store_i64(int_to_ptr(frame), FRAME_ELR, ptr_to_int(entry))
    store_i64(int_to_ptr(frame), FRAME_SPSR, 0)
    store_i64(int_to_ptr(get(global_addr("task_table"))), task * 8, frame)
    add(global_addr("running"), 1)


@c_abi_export("next_task")
def next_task() -> c_ptr:
    """Round robin over the live tasks; the last one to stop ends the run."""
    if get(global_addr("running")) == 0:
        put_field(cstr("done kernel_calls="), get(global_addr("kernel_calls")))
        put_field(cstr(" ticks="), get(global_addr("ticks")))
        put_field(cstr(" switches="), get(global_addr("switches")))
        put_text(cstr("\n"))
        power_off()
    table = int_to_ptr(get(global_addr("task_table")))
    task: i64 = get(global_addr("current"))
    frame: i64 = 0
    while frame == 0:
        task = (task + 1) % TASKS
        frame = load_i64(table, task * 8)
    if task != get(global_addr("current")):
        add(global_addr("switches"), 1)
    store_i64(global_addr("current"), 0, task)
    return int_to_ptr(frame)


@c_abi_export("stop_task")
def stop_task() -> c_ptr:
    table = int_to_ptr(get(global_addr("task_table")))
    store_i64(table, get(global_addr("current")) * 8, 0)
    add(global_addr("running"), 0 - 1)
    return next_task()


@c_abi_export("system_call")
def system_call(frame: c_ptr) -> c_ptr:
    number: i64 = load_i64(frame, 64)
    if number == 64:
        data = int_to_ptr(load_i64(frame, 8))
        size: i64 = load_i64(frame, 16)
        index: i64 = 0
        while index < size:
            put_char(load_i8(data, index))
            index = index + 1
        store_i64(frame, 0, size)
        return frame
    if number == 93:
        put_field(cstr("task "), get(global_addr("current")))
        put_field(cstr(" exit="), load_i64(frame, 0))
        put_text(cstr("\n"))
        return stop_task()
    store_i64(frame, 0, 0 - 38)
    return frame


@c_abi_export("kernel_trap")
def kernel_trap(frame: c_ptr, vector: i64) -> c_ptr:
    if vector == 5 or vector == 9:
        interrupt: i64 = volatile_load_i32(int_to_ptr(GIC_CPU), 12)
        if interrupt & 1023 == TIMER_INTERRUPT:
            add(global_addr("ticks"), 1)
            arm_timer()
        volatile_store_i32(int_to_ptr(GIC_CPU), 16, interrupt)
        if vector == 5:
            return frame
        store_i64(
            int_to_ptr(get(global_addr("task_table"))),
            get(global_addr("current")) * 8, ptr_to_int(frame),
        )
        return next_task()
    reason: i64 = (load_i64(frame, FRAME_ESR) >> 26) & 63
    if reason == 0x15:
        if vector == 4:
            add(global_addr("kernel_calls"), 1)
        return system_call(frame)
    if vector == 8 and reason == 0x24:
        put_field(cstr("task "), get(global_addr("current")))
        put_field(cstr(" stopped: no access to "), load_i64(frame, FRAME_FAR))
        put_text(cstr("\n"))
        return stop_task()
    put_field(cstr("panic vector="), vector)
    put_field(cstr(" reason="), reason)
    put_field(cstr(" pc="), load_i64(frame, FRAME_ELR))
    put_text(cstr("\n"))
    power_off()
    return frame


@c_abi_export("exit_task")
def exit_task(status: i64) -> None:
    syscall6(93, status, 0, 0, 0, 0, 0)


@c_abi_export("worker")
def worker(seed: i64) -> None:
    """Runs at EL0. Integer and floating state must both survive preemption."""
    checksum: i64 = seed
    halves: float = i64_to_float(seed)
    count: i64 = 0
    while count < 4000000:
        checksum = (checksum * 31 + count) & 0xFFFFFFFF
        halves = halves + 0.5
        count = count + 1
    exit_task(checksum * 10000000 + float_to_i64(halves))


@c_abi_export("intruder")
def intruder(address: i64) -> None:
    write(1, cstr("intruder reads kernel memory\n"), 29)
    exit_task(load_i64(int_to_ptr(address), 0))


@c_abi_export("kernel_main")
def kernel_main(boot_argument: c_ptr, image_end: i64) -> None:
    put_field(cstr("EL"), aarch64_sysreg_read("currentel") >> 2)
    put_field(cstr(" image_end="), image_end)
    put_text(cstr("\n"))
    store_i64(global_addr("next_free"), 0, image_end)
    enable_paging(image_end)
    put_field(cstr("paging="), aarch64_sysreg_read("sctlr_el1") & 1)
    put_field(cstr(" remap="), check_remap())
    put_text(cstr("\n"))
    write(1, cstr("a system call from EL1\n"), 23)
    start_interrupts()
    aarch64_sysreg_write("daif", 0)
    while get(global_addr("ticks")) == 0:
        aarch64_wait_for_interrupt()
    aarch64_sysreg_write("daif", 0x3C0)
    put_text(cstr("timer interrupt taken at EL1\n"))
    store_i64(global_addr("task_table"), 0, allocate(64, 16))
    create_task(0, function_addr("worker"), 1)
    create_task(1, function_addr("worker"), 2)
    create_task(2, function_addr("intruder"), get(global_addr("ram_table")))
    aarch64_resume_frame(int_to_ptr(load_i64(int_to_ptr(get(global_addr("task_table"))), 0)))
