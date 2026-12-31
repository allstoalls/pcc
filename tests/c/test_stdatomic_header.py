"""<stdatomic.h>: C17 7.17, its generic functions and type names, also with a reference compiler."""
import os
import subprocess
import sys

import pytest

from tests.owned_c_execution import compile_and_run_owned_c

NAMES = (
    "bool char schar uchar short ushort int uint long ulong llong ullong char16_t char32_t wchar_t intptr_t uintptr_t "
    "size_t ptrdiff_t intmax_t uintmax_t " + " ".join(
        sign + "int_" + kind + width + "_t" for sign in ("", "u") for kind in ("least", "fast")
        for width in ("8", "16", "32", "64"))).split()
CHECKS = """
atomic_exchange(&number, 6) == 5
atomic_exchange_explicit(&number, 7, memory_order_acq_rel) == 6
atomic_load(&number) == 7
atomic_exchange(counted(&number), 8) == 7 && calls == 1
atomic_load_explicit(&number, memory_order_acquire) == 8
(atomic_store(&current, &first), atomic_exchange_explicit(&current, &second, memory_order_acquire)->number) == 1
atomic_load(&current)->number == 2
_Generic(atomic_exchange(&current, &second), struct message *: 1, default: 0) && calls == 1
sizeof atomic_load(&narrow) == 2 && sizeof atomic_fetch_add(counted(&number), 1) == 4 && calls == 1
_Generic(atomic_fetch_sub(&number, 1), int: 1, default: 0) && _Generic(atomic_load(&wide), uint_least64_t: 1, default: 0)
atomic_exchange(&current, 0) == &second && !atomic_load(&current)
!atomic_exchange(&ready, true) && atomic_exchange(&ready, false) && !atomic_load(&ready)
atomic_fetch_add(&narrow, 2) == 65535 && atomic_exchange(&narrow, 40000) == 1 && atomic_load(&narrow) == 40000
atomic_exchange(&wide, 3) == 1ull << 40 && atomic_fetch_or(&wide, 4) == 3 && atomic_load(&wide) == 7
!atomic_compare_exchange_strong(&number, &expected, 9) && expected == 8
atomic_compare_exchange_strong(&number, &expected, 9) && atomic_load(&number) == 9
!atomic_flag_test_and_set(&flag) && atomic_flag_test_and_set_explicit(&flag, memory_order_acquire)
(atomic_flag_clear(&flag), !atomic_flag_test_and_set(&flag))
atomic_is_lock_free(&number) && atomic_is_lock_free(&current)
ATOMIC_BOOL_LOCK_FREE == 2 && ATOMIC_INT_LOCK_FREE == 2 && ATOMIC_LLONG_LOCK_FREE == 2 && ATOMIC_POINTER_LOCK_FREE == 2
""".strip().splitlines()
SOURCE = r"""
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stddef.h>
struct message { int number; };
static struct message first = {1}, second = {2};
static _Atomic(struct message *) current;
static atomic_flag flag = ATOMIC_FLAG_INIT;
static int calls;
static atomic_int *counted(atomic_int *object) { ++calls; return object; }
int main(void) {
    atomic_int number;
    atomic_init(&number, 5);
    atomic_bool ready = false;
    atomic_ushort narrow = 65535;
    atomic_uint_least64_t wide = 1ull << 40;
    int expected = 1;
""" + "\n".join(
    "    if (!(%s)) return %d;" % (check, number) for number, check in enumerate(CHECKS, 1)) + "\n" + "\n".join(
    "    { static atomic_%s x; atomic_store(&x, 1); if (sizeof x != sizeof(%s) || atomic_exchange(&x, 0) != 1) return %d; }"
    % (name, {"bool": "_Bool", "schar": "signed char", "uchar": "unsigned char", "ushort": "unsigned short",
              "uint": "unsigned int", "ulong": "unsigned long", "llong": "long long",
              "ullong": "unsigned long long", "char16_t": "uint_least16_t", "char32_t": "uint_least32_t"}.get(name, name), number)
    for number, name in enumerate(NAMES, 100)) + "\n    return 0;\n}\n"


def test_the_operations_and_the_types():
    run = compile_and_run_owned_c(SOURCE)
    assert (run.returncode, run.stdout, run.stderr) == (0, "", "")


@pytest.mark.skipif(sys.platform not in ("darwin", "linux"), reason="needs a C compiler with <stdatomic.h>")
def test_the_reference_compiler_agrees(tmp_path):
    source, binary = tmp_path / "program.c", tmp_path / "program"
    source.write_text(SOURCE)
    subprocess.run([os.environ.get("CC", "cc"), "-std=c17", "-w", str(source), "-o", str(binary)], check=True, timeout=60)
    assert subprocess.run([str(binary)], timeout=30).returncode == 0
