"""A word access to a global on less than its natural alignment stays exact.

AArch64 loads and stores scale their page offset by the access size, so a
packed record on an odd address cannot use one. The link failed with
"PAGEOFF12 byte offset 139 not aligned for a 4-byte load/store".
"""

from tests.owned_c_execution import compile_and_run_owned_c

SOURCE = """
struct __attribute__((packed)) bits { int wide : 31; int narrow : 6; };
static struct bits first = {1};
struct bits second = {1};
char odd = 3;
struct bits third = {9, 2};
struct bits fourth = {5, 1};
int main(void) {
    second.narrow = 1;
    first = second;
    third.wide += first.wide;
    fourth.wide -= third.wide;
    if (first.wide != 1 || first.narrow != 1 || third.wide != 10 || third.narrow != 2) return 1;
    return fourth.wide == -5 && fourth.narrow == 1 && odd == 3 ? 0 : 2;
}
"""


def test_misaligned_packed_globals():
    result = compile_and_run_owned_c(SOURCE)
    assert result.returncode == 0, result
