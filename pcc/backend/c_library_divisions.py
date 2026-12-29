"""The C functions whose result is a structure, as machine code for each native target.

A linker adds the ones that a program names and does not define. They are written
as assembly, so that a link does not depend on the code generators.
"""

from .c_library_names import AARCH64_DIVISIONS, division_assembly

_X86_64_LINUX = ("""  mov eax, edi
  cdq
  idiv esi
  shl rdx, 32
  or rax, rdx
  ret
""", """  mov rax, rdi
  cqo
  idiv rsi
  ret
""")
# A structure of 16 bytes goes to the address in RCX, which the function returns.
_X86_64_WINDOWS = ("""  mov eax, ecx
  mov r8d, edx
  cdq
  idiv r8d
  shl rdx, 32
  or rax, rdx
  ret
""", """  mov rax, rdx
  cqo
  idiv r8
  mov QWORD PTR [rcx], rax
  mov QWORD PTR [rcx + 8], rdx
  mov rax, rcx
  ret
""")


def elf_division_object(names, aarch64: bool):
    """An ELF object with the functions of ``names``."""
    from .owned_elf_link import assemble

    if aarch64:
        return assemble(".text\n" + division_assembly(names, AARCH64_DIVISIONS), "aarch64-unknown-linux-gnu")
    return assemble(".intel_syntax noprefix\n.text\n" + division_assembly(names, _X86_64_LINUX),
                    "x86_64-unknown-linux-gnu")


def windows_division_object(names):
    """A COFF object with the functions of ``names``. ``long`` has 32 bits there."""
    from .coff_x86_64_layout import assemble_text

    return assemble_text(".intel_syntax noprefix\n.text\n" + division_assembly(names, _X86_64_WINDOWS, long_is_int=True))
