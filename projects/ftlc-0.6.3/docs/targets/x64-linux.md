# x86-64 Linux

Stable: the main target, the most optimized and the most tested.

- Output: a static ELF executable; with `-pie` a static PIE, which the kernel loads at a random address; with `-fdlopen`
  (experimental) one that can open [shared libraries](../shared-libraries.md).
- The default CPU is Haswell (AVX2). `-march=x86-64` targets any x86-64 CPU, `-march=native` this one; AVX-512
  intrinsics compile under every `-march`, so code that uses them runs only on AVX-512 CPUs.
- A program checks at start that the CPU has the instruction sets its `-march` enables, up to the default's (AVX2);
  on a CPU without, it says so and exits 1, not SIGILL. Newer sets (`-mavx512f`, `-march=znver4` ...) are not
  checked: code that uses them often asks the CPU itself. `-march=x86-64` programs have no check.
- Inline asm (AT&T syntax) and the `<immintrin.h>` intrinsics up to AVX-512 work. Inline asm takes no x87
  constraints (`t`, `u`).
- `-S`, `-g`, `ftlc run` and `--diff-opt` work. With `-g -O0`, gdb breaks at functions and at `file:line`, `bt`
  shows names and lines, and locals, arguments and class members print; library types such as `std::vector` show
  their raw fields.
