"""Owned setjmp and longjmp for static Linux programs.

The buffer is the ``jmp_buf`` of the GNU C library headers: the registers
that a call preserves, then whether the signal mask was saved, then the mask.
``setjmp`` and ``_setjmp`` leave the mask alone, ``sigsetjmp`` saves it when
its second argument is not zero. The linker adds this object to a program
that names one of these functions and does not define it.
"""

from __future__ import annotations

from .arm64_jump_intrinsics import RESTORE, SAVE

JUMP_FUNCTIONS = (
    "setjmp", "_setjmp", "sigsetjmp", "__sigsetjmp", "longjmp", "_longjmp", "siglongjmp",
)

_AARCH64 = """.section __TEXT,__text,regular,pure_instructions
.globl setjmp
setjmp:
.globl _setjmp
_setjmp:
  mov w1, #0
.globl sigsetjmp
sigsetjmp:
.globl __sigsetjmp
__sigsetjmp:
""" + SAVE + """  str w1, [x0, #176]
  cbz w1, L_pcc_setjmp_done
  add x2, x0, #184
  mov x0, #0
  mov x1, #0
  mov x3, #8
  mov x8, #135
  svc #0
L_pcc_setjmp_done:
  mov w0, #0
  ret
.globl longjmp
longjmp:
.globl _longjmp
_longjmp:
.globl siglongjmp
siglongjmp:
  mov x9, x0
  mov w10, w1
  cbnz w10, L_pcc_longjmp_mask
  mov w10, #1
L_pcc_longjmp_mask:
  ldr w11, [x9, #176]
  cbz w11, L_pcc_longjmp_registers
  add x1, x9, #184
  mov x0, #2
  mov x2, #0
  mov x3, #8
  mov x8, #135
  svc #0
L_pcc_longjmp_registers:
""" + RESTORE

_X86_64 = """.intel_syntax noprefix
.text
.globl setjmp
setjmp:
.globl _setjmp
_setjmp:
  xor esi, esi
.globl sigsetjmp
sigsetjmp:
.globl __sigsetjmp
__sigsetjmp:
  mov QWORD PTR [rdi], rbx
  mov QWORD PTR [rdi + 8], rbp
  mov QWORD PTR [rdi + 16], r12
  mov QWORD PTR [rdi + 24], r13
  mov QWORD PTR [rdi + 32], r14
  mov QWORD PTR [rdi + 40], r15
  lea rdx, [rsp + 8]
  mov QWORD PTR [rdi + 48], rdx
  mov rdx, QWORD PTR [rsp]
  mov QWORD PTR [rdi + 56], rdx
  mov DWORD PTR [rdi + 64], esi
  test esi, esi
  je .Lpcc_setjmp_done
  lea rdx, [rdi + 72]
  xor edi, edi
  xor esi, esi
  mov r10d, 8
  mov eax, 14
  syscall
.Lpcc_setjmp_done:
  xor eax, eax
  ret
.globl longjmp
longjmp:
.globl _longjmp
_longjmp:
.globl siglongjmp
siglongjmp:
  mov r8, rdi
  mov r9d, esi
  test r9d, r9d
  jne .Lpcc_longjmp_mask
  mov r9d, 1
.Lpcc_longjmp_mask:
  mov eax, DWORD PTR [r8 + 64]
  test eax, eax
  je .Lpcc_longjmp_registers
  lea rsi, [r8 + 72]
  mov edi, 2
  xor edx, edx
  mov r10d, 8
  mov eax, 14
  syscall
.Lpcc_longjmp_registers:
  mov rbx, QWORD PTR [r8]
  mov rbp, QWORD PTR [r8 + 8]
  mov r12, QWORD PTR [r8 + 16]
  mov r13, QWORD PTR [r8 + 24]
  mov r14, QWORD PTR [r8 + 32]
  mov r15, QWORD PTR [r8 + 40]
  mov eax, r9d
  mov rsp, QWORD PTR [r8 + 48]
  mov r11, QWORD PTR [r8 + 56]
  jmp r11
"""


def assembly(aarch64: bool) -> str:
    return _AARCH64 if aarch64 else _X86_64


def jump_object(aarch64: bool):
    from .owned_elf_link import assemble

    return assemble(assembly(aarch64), ("aarch64" if aarch64 else "x86_64") + "-unknown-linux-gnu")
