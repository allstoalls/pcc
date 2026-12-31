"""realpath, scandir, alphasort, cfmakeraw and pthread_atfork, as the system's C library has them.

libuv and the modules of gRPC use these functions.
POSIX.1-2024; cfmakeraw is a common extension of <termios.h>.
"""
import os
import shutil
import subprocess

import pytest

from tests.owned_c_execution import compile_and_run_owned_c

pytestmark = pytest.mark.pcc_gate(platforms=("linux", "darwin"))

PATHS = r"""
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

static char root[PATH_MAX];

static void show(const char *path) {
    char text[PATH_MAX];
    errno = 0;
    char *own = realpath(path, NULL);
    int error = errno;
    char *given = realpath(path, text);
    if (own == NULL || given != text || strcmp(own, text) != 0) {
        printf("%s: %s%s\n", path, own == NULL && given == NULL ? "" : "different ", strerror(error));
        return;
    }
    size_t length = strlen(root);
    printf("%s: %s\n", path, strncmp(own, root, length) == 0 ? own + length : own);
    free(own);
}

static int asked;
static int visible(const struct dirent *entry) { asked++; return entry->d_name[0] != '.'; }
static int backwards(const struct dirent **left, const struct dirent **right) { return -alphasort(left, right); }

static void list(const char *path, int (*select)(const struct dirent *),
                 int (*order)(const struct dirent **, const struct dirent **)) {
    struct dirent **entries = NULL;
    errno = 0;
    int count = scandir(path, &entries, select, order);
    printf("%d", count);
    if (count < 0) printf(" %s", strerror(errno));
    for (int i = 0; i < count; i++) {
        if (i < 4) printf(" %s", entries[i]->d_name);
        free(entries[i]);
    }
    free(entries);
    printf("\n");
}

int main(void) {
    char folder[] = "/tmp/pcc-paths-XXXXXX", name[40];
    int length;
    if (mkdtemp(folder) == NULL || chdir(folder) != 0 || getcwd(root, sizeof root) == NULL) return 1;
    mkdir("a", 0755); mkdir("a/b", 0755); mkdir("empty", 0755);
    fclose(fopen("a/b/file", "w"));
    symlink("a/b", "relative"); symlink("../a/./b/file", "a/up"); symlink(root, "absolute");
    symlink("two", "one"); symlink("one", "two"); symlink("missing", "dangling");
    symlink("relative/file", "through");
    const char *paths[] = {".", "a", "a/b/../b/file", "./a//b/", "relative/file", "a/up", "absolute/relative/..",
                           "through", "one", "dangling", "missing", "a/b/file/x", "", "/", "/..", "../"};
    for (int i = 0; i < 16; i++) {
        if (i == 15) { chdir("a/b"); show(".."); chdir(root); } else show(paths[i]);
    }
    printf("%s\n", realpath(NULL, NULL) == NULL && errno == EINVAL ? "EINVAL" : "no error");
    list("a/b", visible, alphasort);
    printf("asked %d\n", asked);
    list("a", NULL, alphasort);
    list("empty", visible, alphasort);
    list("missing", visible, alphasort);
    for (int i = 0; i < 100; i++) { snprintf(name, sizeof name, "empty/n%03d", (i * 37) % 100); fclose(fopen(name, "w")); }
    list("empty", visible, alphasort);
    list("empty", visible, backwards);
    struct stat first, second;
    printf("%d %d", link("a/b/file", "hard"), linkat(AT_FDCWD, "through", AT_FDCWD, "followed", AT_SYMLINK_FOLLOW));
    printf(" %d", stat("hard", &first) == 0 && lstat("followed", &second) == 0 && first.st_ino == second.st_ino);
    printf(" %d\n", (int)first.st_nlink);
    int folder_fd = open("empty", O_RDONLY);
    printf("%d %d", symlinkat("n001", folder_fd, "a"), linkat(folder_fd, "a", folder_fd, "b", 0));
    length = readlink("empty/b", name, sizeof name);
    printf(" %.*s %d\n", length, name, lstat("empty/b", &first) == 0 && S_ISLNK(first.st_mode));
    errno = 0;
    printf("%d %s\n", symlink("x", "a"), strerror(errno));
    errno = 0;
    printf("%d %s\n", link("nothing", "c"), strerror(errno));
    return 0;
}
"""
PATHS_OUTPUT = """.: 
a: /a
a/b/../b/file: /a/b/file
./a//b/: /a/b
relative/file: /a/b/file
a/up: /a/b/file
absolute/relative/..: /a
through: /a/b/file
one: Too many levels of symbolic links
dangling: No such file or directory
missing: No such file or directory
a/b/file/x: Not a directory
: No such file or directory
/: /
/..: /
..: /a
EINVAL
1 file
asked 3
4 . .. b up
0
-1 No such file or directory
100 n000 n001 n002 n003
100 n099 n098 n097 n096
0 0 1 3
0 0 n001 1
-1 File exists
-1 No such file or directory
"""

FORK = r"""
#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <termios.h>
#include <unistd.h>

static char events[64];
static void note(char event) { events[strlen(events)] = event; }
static void prepare1(void) { note('1'); }
static void parent1(void) { note('a'); }
static void child1(void) { note('A'); }
static void prepare2(void) { note('2'); free(malloc(1000)); }
static void parent2(void) { note('b'); }
static void child2(void) { note('B'); free(malloc(1000)); }
static void child3(void) { note('C'); }

static void once(void) {
    memset(events, 0, sizeof events);
    fflush(stdout);
    pid_t child = fork();
    if (child == 0) {
        printf("child %s\n", events);
        fflush(stdout);
        _exit(5);
    }
    int status = 0;
    waitpid(child, &status, 0);
    printf("parent %s %d\n", events, WEXITSTATUS(status));
}

int main(void) {
    once();
    printf("%d", pthread_atfork(prepare1, parent1, child1));
    printf("%d", pthread_atfork(NULL, NULL, NULL));
    printf("%d\n", pthread_atfork(prepare2, parent2, child2));
    once();
    pthread_atfork(NULL, NULL, child3);
    once();

    struct termios raw;
    memset(&raw, 0xff, sizeof raw);
    cfmakeraw(&raw);
    printf("%d%d%d%d%d%d%d%d\n", (raw.c_iflag & (BRKINT | ICRNL | ISTRIP | IXON)) != 0,
           (raw.c_oflag & OPOST) != 0, (raw.c_lflag & (ECHO | ICANON | IEXTEN | ISIG | ECHONL)) != 0,
           (raw.c_cflag & CSIZE) == CS8, (raw.c_cflag & PARENB) != 0, (raw.c_cflag & CSTOPB) != 0,
           raw.c_cc[VMIN], raw.c_cc[VTIME]);
    return 0;
}
"""
FORK_OUTPUT = """child 
parent  5
000
child 21AB
parent 21ab 5
child 21ABC
parent 21ab 5
00010110
"""


def _reference(source, tmp_path):
    (tmp_path / "program.c").write_text(source)
    binary = str(tmp_path / "program")
    subprocess.run(["cc", "-D_GNU_SOURCE", "-w", str(tmp_path / "program.c"), "-o", binary, "-lpthread"],
                   check=True, timeout=60)
    return subprocess.run([binary], capture_output=True, text=True, timeout=30)


@pytest.mark.skipif(shutil.which("cc") is None or os.name == "nt", reason="needs the system's C compiler")
@pytest.mark.parametrize("source,output", [(PATHS, PATHS_OUTPUT), (FORK, FORK_OUTPUT)], ids=["paths", "fork"])
def test_reference(source, output, tmp_path):
    run = _reference(source, tmp_path)
    assert (run.returncode, run.stdout, run.stderr) == (0, output, "")


@pytest.mark.parametrize("source,output", [(PATHS, PATHS_OUTPUT), (FORK, FORK_OUTPUT)], ids=["paths", "fork"])
def test_pcc(source, output):
    run = compile_and_run_owned_c(source)
    assert (run.returncode, run.stdout, run.stderr) == (0, output, "")
