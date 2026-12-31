"""Common C library functions, with one expected result on every platform.

The three targets share freestanding_libc_portable and freestanding_sort.
Linux and Darwin use the same matcher with different flag assignments.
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


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_signals_reach_one_thread_and_the_host_has_a_name():
    program = """
#include <errno.h>
#include <pthread.h>
#include <signal.h>
#include <string.h>
#include <unistd.h>
static volatile int hits, go;
static pthread_t seen, first;
static void on(int number) { seen = pthread_self(); hits++; }
static void *other(void *unused) {
    long sent = pthread_kill(first, SIGUSR2);
    while (!go) usleep(1000);
    return (void *)sent;
}
int main(void) {
    char name[256], cut[2];
    struct sigaction action;
    sigset_t blocked, before;
    pthread_t thread;
    void *result;
    memset(&action, 0, sizeof action);
    action.sa_handler = on;
    sigaction(SIGUSR1, &action, 0);
    sigaction(SIGUSR2, &action, 0);
    first = pthread_self();
    if (pthread_kill(first, SIGUSR1) != 0 || hits != 1 || !pthread_equal(seen, first)) return 1;
    if (pthread_create(&thread, 0, other, 0) != 0) return 2;
    while (hits < 2) usleep(1000);
    if (!pthread_equal(seen, first)) return 3;
    if (pthread_kill(thread, SIGUSR1) != 0) return 4;
    while (hits < 3) usleep(1000);
    if (!pthread_equal(seen, thread)) return 5;
    if (pthread_kill(first, 1000) != EINVAL || pthread_kill(thread, 0) != 0) return 6;
    go = 1;
    if (pthread_join(thread, &result) != 0 || result != 0) return 7;
    sigemptyset(&blocked);
    sigaddset(&blocked, SIGUSR1);
    if (pthread_sigmask(SIG_BLOCK, &blocked, &before) != 0 || pthread_kill(first, SIGUSR1) != 0 || hits != 3) return 8;
    if (pthread_sigmask(SIG_SETMASK, &before, 0) != 0 || hits != 4) return 9;
    if (gethostname(name, sizeof name) != 0 || strlen(name) == 0) return 10;
    return 42;
}
"""
    assert CEvaluator().evaluate(program, optimize=False) == 42


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_file_calls_report_the_same_file(tmp_path):
    program = """
#include <errno.h>
#include <fcntl.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>
int main(void) {
    struct stat named, opened;
    char text[8] = {0};
    int fd = open("FILE", O_RDWR | O_CREAT | O_TRUNC, 0600);
    if (fd < 0 || pwrite(fd, "abcdef", 6, 4) != 6) return 1;
    if (pread(fd, text, 3, 5) != 3 || memcmp(text, "bcd", 3) != 0) return 2;
    if (ftruncate(fd, 7) != 0 || fsync(fd) != 0 || fchmod(fd, 0640) != 0) return 3;
    if (fchown(fd, geteuid(), -1) != 0) return 4;
    if (stat("FILE", &named) != 0 || fstat(fd, &opened) != 0) return 5;
    if (named.st_ino != opened.st_ino || named.st_dev != opened.st_dev) return 6;
    if (named.st_size != 7 || (named.st_mode & 07777) != 0640 || named.st_uid != geteuid()) return 7;
    struct timeval times[2] = {{1000000000, 0}, {1000000001, 500000}};
    if (utimes("FILE", times) != 0 || stat("FILE", &named) != 0) return 8;
    if (named.st_atime != 1000000000 || named.st_mtime != 1000000001) return 9;
    if (lstat("LINK", &named) != 0 || !S_ISLNK(named.st_mode)) return 10;
    if (stat("LINK", &named) != 0 || !S_ISREG(named.st_mode)) return 11;
    if (readlink("LINK", text, sizeof text) != 4 || memcmp(text, "file", 4) != 0) return 12;
    if (access("FILE", R_OK | W_OK) != 0) return 13;
    if (close(fd) != 0 || unlink("FILE") != 0) return 14;
    errno = 0;
    if (access("FILE", F_OK) != -1 || errno != ENOENT) return 15;
    errno = 0;
    if (fstat(fd, &opened) != -1 || errno != EBADF) return 16;
    if (rmdir("DIRECTORY") != 0) return 17;
    struct timeval now;
    if (gettimeofday(&now, 0) != 0 || now.tv_sec < 1600000000 || now.tv_usec < 0 || now.tv_usec > 999999) return 18;
    time_t moment = 1000000000;
    struct tm *local = localtime(&moment);
    if (!local || local->tm_year != 101 || local->tm_mon != 8 || local->tm_yday < 250 || local->tm_sec != 40) return 19;
    return 42;
}
"""
    (tmp_path / "link").symlink_to("file")
    (tmp_path / "directory").mkdir()
    for name in ("FILE", "LINK", "DIRECTORY"):
        program = program.replace('"' + name + '"', '"' + (tmp_path / name.lower()).as_posix() + '"')
    assert CEvaluator().evaluate(program, optimize=False) == 42


def test_sorting_and_searching_call_the_program_back():
    program = """
#include <stdlib.h>
struct pair { int key; char tag[5]; };
static int calls;
static int by_key(const void *a, const void *b) {
    const struct pair *x = a, *y = b;
    calls++;
    return (x->key > y->key) - (x->key < y->key);
}
int main(void) {
    struct pair items[200], wanted = {0};
    int order, i;
    for (order = 0; order < 3; order++) {
        for (i = 0; i < 200; i++) {
            items[i].key = order == 0 ? i : order == 1 ? 199 - i : (i * 73) % 200;
            items[i].tag[4] = (char)items[i].key;
        }
        qsort(items, 200, sizeof items[0], by_key);
        for (i = 0; i < 200; i++)
            if (items[i].key != i || items[i].tag[4] != (char)i) return 1 + order;
    }
    calls = 0;
    qsort(items, 1, sizeof items[0], by_key);
    qsort(items, 0, sizeof items[0], by_key);
    if (items[0].key != 0) return 4;
    for (i = 0; i < 200; i++) {
        wanted.key = i;
        if (bsearch(&wanted, items, 200, sizeof items[0], by_key) != items + i) return 5;
    }
    wanted.key = 200;
    if (bsearch(&wanted, items, 200, sizeof items[0], by_key)) return 6;
    if (bsearch(&wanted, items, 0, sizeof items[0], by_key)) return 7;
    return 42;
}
"""
    assert CEvaluator().evaluate(program, optimize=False) == 42


@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_names_of_files_and_users(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    old.write_text("x")
    program = """
#include <fnmatch.h>
#include <pwd.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include <wchar.h>
int main(void) {
    struct passwd *root = getpwuid(0);
    if (!root || strcmp(root->pw_name, "root") || root->pw_uid != 0 || root->pw_dir[0] != '/') return 1;
    endpwent();
    if (fnmatch("*.[ch]", "main.c", 0) || fnmatch("*.[ch]", "main.o", 0) != FNM_NOMATCH) return 2;
    if (!fnmatch("a*", "a/b", FNM_PATHNAME) || fnmatch("a*", "a/b", 0)) return 3;
    wchar_t wide = 0;
    mbstate_t state;
    memset(&state, 0, sizeof state);
    if (mbrtowc(&wide, "q", 1, &state) != 1 || wide != 'q' || mbrlen("", 1, &state) != 0) return 4;
    if (rename("OLD", "NEW") || access("OLD", F_OK) == 0 || access("NEW", F_OK)) return 5;
    if (rename("OLD", "NEW") != -1 || chown("NEW", getuid(), -1)) return 6;
    return 42;
}
""".replace("OLD", old.as_posix()).replace("NEW", new.as_posix())
    assert CEvaluator().evaluate(program, optimize=False) == 42
