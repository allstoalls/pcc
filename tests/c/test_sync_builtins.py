"""The GNU `__sync` builtins return values, widths and pointers like the platform compiler."""
import pytest

from tests.owned_c_execution import compile_and_run_owned_c
from pcc.frontends.c.evaluator.c_evaluator import CEvaluator


def test_sync_fetch_and_add_returns_previous_value():
    src = r"""
        int main(void) {
            int value = 3;
            int old = __sync_fetch_and_add(&value, 4);
            if (old != 3) return 1;
            if (value != 7) return 2;
            return 0;
        }
    """

    assert CEvaluator().evaluate(src) == 0


def test_sync_bool_compare_and_swap_updates_on_match():
    src = r"""
        int main(void) {
            int value = 5;
            int ok1 = __sync_bool_compare_and_swap(&value, 5, 9);
            int ok2 = __sync_bool_compare_and_swap(&value, 5, 11);
            if (ok1 != 1) return 1;
            if (ok2 != 0) return 2;
            if (value != 9) return 3;
            return 0;
        }
    """

    assert CEvaluator().evaluate(src) == 0


FAMILY = """
typedef TYPE word;
struct box { word before, value, after; };
static int lock;
static int exercise(struct box *box) {
    word five = (word)-5;
    box->value = five;
    if (__sync_fetch_and_add(&box->value, 7) != five || box->value != 2) return 1;
    if (__sync_fetch_and_sub(&box->value, 3) != 2 || box->value != (word)-1) return 2;
    if (__sync_fetch_and_and(&box->value, 0x36) != (word)-1 || box->value != 0x36) return 3;
    if (__sync_fetch_and_or(&box->value, 9) != 0x36 || box->value != 0x3f) return 4;
    if (__sync_fetch_and_xor(&box->value, 0x15) != 0x3f || box->value != 0x2a) return 5;
    if (__sync_add_and_fetch(&box->value, 6) != 0x30 || __sync_sub_and_fetch(&box->value, 0x31) != (word)-1) return 6;
    if (__sync_and_and_fetch(&box->value, 0x36) != 0x36 || __sync_or_and_fetch(&box->value, 9) != 0x3f) return 7;
    if (__sync_xor_and_fetch(&box->value, 0x15) != 0x2a) return 8;
    if (__sync_val_compare_and_swap(&box->value, 1, 3) != 0x2a || box->value != 0x2a) return 9;
    if (__sync_val_compare_and_swap(&box->value, 0x2a, five) != 0x2a || box->value != five) return 10;
    if ((__sync_val_compare_and_swap(&box->value, five, five) < 0) != ((word)-1 < 0)) return 11;
    if (__sync_bool_compare_and_swap(&box->value, 1, 3) || !__sync_bool_compare_and_swap(&box->value, five, 4)) return 12;
    if (__sync_lock_test_and_set(&box->value, 8) != 4 || box->value != 8) return 13;
    __sync_lock_release(&box->value);
    if (box->value != 0 || box->before != 0x55 || box->after != 0x2a) return 14;
    return 0;
}
static int evaluated;
static int *once(int *p) { evaluated++; return p; }
int main(void) {
    static struct box shared = {0x55, 0, 0x2a};
    struct box local = {0x55, 0, 0x2a};
    int a = 1, b = 2, *p = &a, n = 5;
    int result = exercise(&shared);
    if (!result) result = exercise(&local);
    if (result) return result;
    if (__sync_val_compare_and_swap(&p, &b, &b) != &a || p != &a) return 20;
    if (__sync_val_compare_and_swap(&p, &a, &b) != &a || *p != 2) return 21;
    if (__sync_lock_test_and_set(&p, &a) != &b || *p != 1) return 22;
    __sync_lock_release(&p);
    if (p) return 23;
    int *expected = &a;
    if (__atomic_compare_exchange_n(&p, &expected, &b, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST) || expected) return 25;
    if (!__atomic_compare_exchange_n(&p, &expected, &b, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST) || p != &b) return 26;
    if (__sync_add_and_fetch(once(&n), 3) != 8 || evaluated != 1) return 24;
    while (__sync_lock_test_and_set(&lock, 1)) {}
    __sync_synchronize();
    __sync_lock_release(&lock);
    return lock;
}
"""


@pytest.mark.parametrize("ctype", ("signed char", "unsigned char", "short", "unsigned short", "int", "unsigned",
                                   "long long", "unsigned long long"))
def test_sync_family_in_every_width(ctype):
    result = compile_and_run_owned_c(FAMILY.replace("TYPE", ctype))
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")


def test_sync_operations_stay_atomic_between_threads():
    result = compile_and_run_owned_c("""
#include <pthread.h>
static int total, swapped;
static void *work(void *argument) {
    for (int i = 0; i < 20000; i++) {
        __sync_add_and_fetch(&total, 1);
        int old;
        do { old = swapped; } while (__sync_val_compare_and_swap(&swapped, old, old + 2) != old);
    }
    return argument;
}
int main(void) {
    pthread_t threads[4];
    for (int i = 0; i < 4; i++) if (pthread_create(&threads[i], 0, work, 0)) return 1;
    for (int i = 0; i < 4; i++) if (pthread_join(threads[i], 0)) return 2;
    return total == 80000 && swapped == 160000 ? 0 : 3;
}
""")
    assert result.returncode == 0, result
