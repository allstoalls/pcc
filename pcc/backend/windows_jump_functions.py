"""Owned setjmp and longjmp for Windows programs on x86-64.

The buffer is the ``_JUMP_BUFFER`` of the Windows C library headers, 256 bytes
with the registers that a call preserves. ``longjmp`` restores them and does
not unwind: pcc's C functions have no termination handlers to run. The linker
adds this object to a program that names one of these functions and does not
define it.
"""

JUMP_FUNCTIONS = ("setjmp", "_setjmp", "longjmp", "_longjmp")

_ASSEMBLY = """.intel_syntax noprefix
.text
.globl setjmp
setjmp:
.globl _setjmp
_setjmp:
  xor eax, eax
  mov QWORD PTR [rcx], rax
  mov QWORD PTR [rcx + 8], rbx
  lea rdx, [rsp + 8]
  mov QWORD PTR [rcx + 16], rdx
  mov QWORD PTR [rcx + 24], rbp
  mov QWORD PTR [rcx + 32], rsi
  mov QWORD PTR [rcx + 40], rdi
  mov QWORD PTR [rcx + 48], r12
  mov QWORD PTR [rcx + 56], r13
  mov QWORD PTR [rcx + 64], r14
  mov QWORD PTR [rcx + 72], r15
  mov rdx, QWORD PTR [rsp]
  mov QWORD PTR [rcx + 80], rdx
  mov QWORD PTR [rcx + 88], rax
  stmxcsr DWORD PTR [rcx + 88]
  fnstcw WORD PTR [rcx + 92]
  movups XMMWORD PTR [rcx + 96], xmm6
  movups XMMWORD PTR [rcx + 112], xmm7
  movups XMMWORD PTR [rcx + 128], xmm8
  movups XMMWORD PTR [rcx + 144], xmm9
  movups XMMWORD PTR [rcx + 160], xmm10
  movups XMMWORD PTR [rcx + 176], xmm11
  movups XMMWORD PTR [rcx + 192], xmm12
  movups XMMWORD PTR [rcx + 208], xmm13
  movups XMMWORD PTR [rcx + 224], xmm14
  movups XMMWORD PTR [rcx + 240], xmm15
  ret
.globl longjmp
longjmp:
.globl _longjmp
_longjmp:
  mov eax, edx
  test eax, eax
  jne .Lpcc_longjmp_registers
  mov eax, 1
.Lpcc_longjmp_registers:
  mov rbx, QWORD PTR [rcx + 8]
  mov rbp, QWORD PTR [rcx + 24]
  mov rsi, QWORD PTR [rcx + 32]
  mov rdi, QWORD PTR [rcx + 40]
  mov r12, QWORD PTR [rcx + 48]
  mov r13, QWORD PTR [rcx + 56]
  mov r14, QWORD PTR [rcx + 64]
  mov r15, QWORD PTR [rcx + 72]
  ldmxcsr DWORD PTR [rcx + 88]
  fldcw WORD PTR [rcx + 92]
  movups xmm6, XMMWORD PTR [rcx + 96]
  movups xmm7, XMMWORD PTR [rcx + 112]
  movups xmm8, XMMWORD PTR [rcx + 128]
  movups xmm9, XMMWORD PTR [rcx + 144]
  movups xmm10, XMMWORD PTR [rcx + 160]
  movups xmm11, XMMWORD PTR [rcx + 176]
  movups xmm12, XMMWORD PTR [rcx + 192]
  movups xmm13, XMMWORD PTR [rcx + 208]
  movups xmm14, XMMWORD PTR [rcx + 224]
  movups xmm15, XMMWORD PTR [rcx + 240]
  mov r11, QWORD PTR [rcx + 80]
  mov rsp, QWORD PTR [rcx + 16]
  jmp r11
"""


def jump_object():
    from .coff_x86_64_layout import assemble_text

    return assemble_text(_ASSEMBLY)
