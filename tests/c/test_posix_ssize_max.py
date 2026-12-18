"""POSIX's SSIZE_MAX in <limits.h>; CPython's own headers need it."""
from tests.owned_c_execution import compile_and_run_owned_c

PROGRAM = r'''
#include <limits.h>
#include <sys/types.h>
#if SSIZE_MAX <= 0
#error the preprocessor needs a value
#endif
int main(void) {
    ssize_t most = SSIZE_MAX;
    return !(most > 0 && (size_t)most == (size_t)-1 / 2 && sizeof(SSIZE_MAX) == sizeof(ssize_t));
}
'''


def test_limits_header_defines_the_maximum_of_ssize_t():
    result = compile_and_run_owned_c(PROGRAM)
    assert (result.returncode, result.stdout, result.stderr) == (0, "", "")
