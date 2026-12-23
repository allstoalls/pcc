"""Common C library functions, with one expected result on every platform.

Owned Linux and Windows links use no host C library, so
``pcc/runtime/py/freestanding_libc_common.py`` provides these there; Darwin
programs take them from the system library.
"""

import pytest

from pcc.frontends.c.evaluator.c_evaluator import CEvaluator

HEADERS = """
#include <ctype.h>
#include <locale.h>
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
"""

CHECKS = {
    "span-of-members": 'strspn("123abc", "0123456789") == 3 && strspn("abc", "") == 0 && strspn("aaa", "a") == 3',
    "span-of-others": 'strcspn("hello world", " ") == 5 && strcspn("abc", "") == 3 && strcspn("", "x") == 0',
    "first-member": '*strpbrk("key=value", ":=") == \'=\' && strpbrk("key", ":=") == 0',
    "substring": 'strstr(text, "aab") == text + 1 && strstr(text, "") == text && strstr(text, "abc") == 0',
    "collation-is-byte-order": 'strcoll("a", "b") < 0 && strcoll("b", "a") > 0 && strcoll("a", "a") == 0',
    "absolute-values": 'abs(-7) == 7 && abs(7) == 7 && labs(-70000L) == 70000L && llabs(-5000000000LL) == 5000000000LL',
    "number-text": 'atol("  -42x") == -42 && atoi("17") == 17',
    "rounding": 'round(2.5) == 3.0 && round(-2.5) == -3.0 && round(0.49999999999999994) == 0.0',
    "classes": 'isalpha(\'q\') && !isalpha(\'1\') && isxdigit(\'F\') && !isxdigit(\'g\') && ispunct(\'!\') && !ispunct(\' \')',
    "case": 'tolower(\'Q\') == \'q\' && tolower(\'1\') == \'1\'',
    "locale": '!strcmp(setlocale(LC_ALL, 0), "C") && setlocale(LC_ALL, "no-such-locale") == 0'
              ' && !strcmp(localeconv()->decimal_point, ".") && !strcmp(localeconv()->thousands_sep, "")',
    "clocks": 'time(&now) >= 1600000000 && now >= 1600000000 && difftime(now + 3, now) == 3.0 && clock() >= 0',
}


@pytest.mark.parametrize("check", CHECKS.values(), ids=CHECKS)
def test_result(check):
    program = HEADERS + 'int main(void) { char *text = "aaab"; time_t now = 0; return (' + check + ") ? 42 : 1; }"
    assert CEvaluator().evaluate(program, optimize=False) == 42


def test_formatted_output_through_a_list(tmp_path):
    output = tmp_path / "out.txt"
    program = HEADERS + '''
int show(FILE *stream, const char *format, ...) {
    va_list values;
    va_start(values, format);
    int written = vfprintf(stream, format, values);
    va_end(values);
    return written;
}
int main(void) {
    FILE *stream = fopen("''' + output.as_posix() + '''", "w");
    if (!stream) return 1;
    int written = show(stream, "%d %s %.2f|", 7, "ok", 1.5);
    if (fputs("tail", stream) < 0) return 2;
    if (fclose(stream) != 0) return 3;
    return written;
}
'''
    assert CEvaluator().evaluate(program, optimize=False) == len("7 ok 1.50|")
    assert output.read_text() == "7 ok 1.50|tail"


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_page_size_and_mapped_pages():
    program = """
#include <sys/mman.h>
#include <unistd.h>
int main(void) {
    long page = sysconf(_SC_PAGESIZE);
    if (page < 4096 || (page & (page - 1)) != 0) return 1;
    if (sysconf(_SC_NPROCESSORS_ONLN) < 1) return 2;
    char *pages = mmap(0, 2 * page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    if (pages == MAP_FAILED || ((long)pages & (page - 1)) != 0) return 3;
    pages[0] = 40;
    pages[2 * page - 1] = 2;
    if (mprotect(pages, page, PROT_READ) != 0) return 4;
    int sum = pages[0] + pages[2 * page - 1];
    if (munmap(pages, 2 * page) != 0) return 5;
    if (mmap(0, 0, PROT_READ, MAP_PRIVATE | MAP_ANON, -1, 0) != MAP_FAILED) return 6;
    return sum;
}
"""
    assert CEvaluator().evaluate(program, optimize=False) == 42
