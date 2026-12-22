# Kernels in Python

`pcc kernel-image` compiles a Python module, and the modules it imports, into a
bootable AArch64 kernel. The kernel source is Python only. pcc generates the entry point and exception
vectors, assembles them itself and links a static ELF image, so no assembly
file, C compiler, external linker or runtime library is involved.

This is a pcc extension: CPython cannot run these modules. They use pcc's
freestanding subset, described [below](#the-freestanding-subset).

## A first kernel

```python
from pcc import i64
from pcc.extern import c_abi_export, c_ptr
from pcc.unsafe import aarch64_hypervisor_call, cstr, int_to_ptr, load_i8, volatile_store_i32

__pcc_freestanding__ = True

UART = 0x09000000


@c_abi_export("put_text")
def put_text(text: c_ptr) -> None:
    index: i64 = 0
    while load_i8(text, index) != 0:
        volatile_store_i32(int_to_ptr(UART), 0, load_i8(text, index))
        index = index + 1


@c_abi_export("kernel_trap")
def kernel_trap(frame: c_ptr, vector: i64) -> c_ptr:
    return frame


@c_abi_export("kernel_main")
def kernel_main(boot_argument: c_ptr, image_end: i64) -> None:
    put_text(cstr("hello from Python\n"))
    aarch64_hypervisor_call(0x84000008, 0, 0, 0)  # PSCI SYSTEM_OFF
```

```sh
pcc kernel-image kernel.py -o kernel.elf
qemu-system-aarch64 -M virt -cpu cortex-a72 -m 256M -nographic -kernel kernel.elf
```

The [acceptance kernel](../tests/python/fixtures/kernel_image/kernel.py) is a
larger example. It turns on paging, preempts two user tasks with the timer and
stops a third that reads kernel memory.

## Command

`pcc kernel-image FILE.py -o OUT [--load-address ADDRESS] [--stack-size BYTES]`

- `--load-address` is the physical address the image runs at. It must be a
  multiple of 4096 and defaults to `0x40200000`, which suits the QEMU `virt`
  board.
- `--stack-size` sets the boot stack and defaults to 65536 bytes.

## Several modules

Name only the entry module on the command line. pcc follows its imports, and a
kernel is usually a package:

```python
from kernel.console import UART, put_text
from .memory import allocate as take
```

- Another module can import functions and integer constants. A freestanding
  module runs no initialization, so nothing else exists to import, and import
  cycles are allowed.
- An imported function needs a complete raw signature: plain positional
  parameters annotated `i64`, `float`, `bool` or `c_ptr`, and one of these or
  `None` as the result.
- `@c_abi_export` is optional in a kernel image, except for the two functions
  below and for functions named by `function_addr`. Without it, functions with
  the same name in two modules do not clash.
- Mutable globals stay inside their module. Export a function that reads or
  changes them.

## The two functions a kernel defines

They may be in any module of the image.

`kernel_main(boot_argument: c_ptr, image_end: i64) -> None` runs once, at EL1
on the boot stack, with interrupts masked and paging off. `boot_argument` is
x0 as the loader left it. `image_end` is the first address after the image, its
zero-filled data and the boot stack, so free memory starts there. If the
function returns, the core sleeps.

Until the kernel turns on paging, AArch64 treats all memory as device memory.
Every access must be naturally aligned, and the `atomic_*` intrinsics are not
usable. `memset`, `memcpy` and `memmove` copy whole words, so before paging use
them only with addresses and sizes that are multiples of 8.

`kernel_trap(frame: c_ptr, vector: i64) -> c_ptr` handles every exception with
interrupts masked. `vector` is the architectural vector index:

| Taken from | Synchronous | IRQ | FIQ | SError |
| --- | --- | --- | --- | --- |
| EL1, using SP_EL0 | 0 | 1 | 2 | 3 |
| EL1 | 4 | 5 | 6 | 7 |
| EL0, AArch64 | 8 | 9 | 10 | 11 |
| EL0, AArch32 | 12 | 13 | 14 | 15 |

The returned frame is the one that resumes. Return `frame` to continue, or the
saved frame of another task to switch to it.

### Trap frame

The frame holds the complete interrupted state in 816 bytes. The kernel stack
in use after it resumes is the address just past the frame, so give each task a
kernel stack of its own.

| Offset | Contents |
| --- | --- |
| 0 | x0 to x30, 8 bytes each |
| 248 | SP_EL0 |
| 256 | ELR_EL1, the address to resume at |
| 264 | SPSR_EL1 |
| 272 | ESR_EL1, the reason |
| 280 | FAR_EL1, the faulting address |
| 288 | FPCR |
| 296 | FPSR |
| 304 | q0 to q31, 16 bytes each |

ESR_EL1 and FAR_EL1 are information for the handler and are not restored. To
start a task, zero a frame at the top of its kernel stack, set its registers,
SP_EL0, ELR_EL1 and SPSR_EL1 (0 selects EL0 with interrupts enabled), then pass
it to `aarch64_resume_frame`.

## Intrinsics

Import these from `pcc.unsafe`. Names in quotes must be string literals, and an
unlisted name is a compile error.

| Intrinsic | Effect |
| --- | --- |
| `volatile_load_i8/i16/i32/i64(ptr, offset)` | One device read of exactly this width, sign-extended |
| `volatile_store_i8/i16/i32/i64(ptr, offset, value)` | One device write of exactly this width |
| `aarch64_sysreg_read("name")` | Read a system register |
| `aarch64_sysreg_write("name", value)` | Write a system register, then `isb` |
| `aarch64_barrier("kind")` | `isb`, `dsb_sy`, `dsb_ish`, `dsb_ishst` or `dmb_ish` |
| `aarch64_wait_for_interrupt()` | `dsb sy`, then `wfi` |
| `aarch64_tlb_invalidate_all()` | Publish page-table writes and drop all EL1 and EL0 translations |
| `aarch64_tlb_invalidate_page(address)` | The same for one virtual address |
| `aarch64_hypervisor_call(function, a1, a2, a3)` | `hvc #0`; returns x0 |
| `aarch64_secure_monitor_call(function, a1, a2, a3)` | `smc #0`; returns x0 |
| `aarch64_resume_frame(frame)` | Resume a trap frame; never returns |

The register names are the keys of `SYSTEM_REGISTERS` in
[aarch64_system.py](../pcc/backend/aarch64_system.py). They cover exception
state, paging, the generic timers, thread pointers and CPU identification.
Write `daif` to mask or unmask interrupts.

Volatile accesses also work in other freestanding modules and on x86-64. The
`aarch64_*` operations are linked only into kernel images. A volatile access is
not a barrier for other memory.

## The freestanding subset

A freestanding module has no runtime: no objects, strings, lists, exceptions or
garbage collection. It works with `i64`, `float` and raw pointers. Module
constants must be integer literals, or integer arithmetic on literals and on
constants defined or imported earlier. Mutable globals come from
`define_global_i64` and its siblings. A call that leaves the module is
rejected at compile time.

## Current limits

- AArch64 only, entered at EL1 on one core. If the loader starts the image at
  another exception level, the core sleeps without running `kernel_main`.
- `--target` is not accepted. pcc uses the ELF and procedure-call conventions of
  `aarch64-unknown-linux-gnu`, so `syscall6` emits `svc #0`, which is how the
  acceptance kernel's user tasks call it.
- The Python runtime does not run on bare metal, so ordinary Python objects are
  unavailable inside a kernel.
- Tested on QEMU `virt` with a Cortex-A72. `aarch64_secure_monitor_call` is
  checked by encoding only, because that board has no secure monitor.
