# arm64 Linux

Experimental: a cross compiler, and a compiler that runs on arm64 Linux itself.

- Install the arm64 `ftlc`: `curl -fsSL https://ftlc.sh | bash`; `ftlc upgrade` works too.
- Output: a static ELF executable.
- The arm64 `ftlc` needs ARMv8.1 (LSE atomics): on Cortex-A53, A57 or A72 class chips such as the Raspberry Pi 3
  and 4 it says so and exits 1. A program it builds runs there until it executes an atomic operation
  (then SIGILL).
- `long double` has `double`'s precision in 16 bytes, not the 128-bit format GCC uses on arm64 Linux.
- Float loops use NEON; no `<arm_neon.h>`.
- No inline asm beyond a few barrier instructions, and no x86 intrinsics.
- `-g` writes the symbol table and the types, but no function or line information yet.
- Plain `char` is unsigned, as with GCC.
