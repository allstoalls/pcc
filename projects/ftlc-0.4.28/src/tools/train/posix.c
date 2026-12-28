// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <dirent.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
int main(int argc, char** argv) {
    int fd = open(argv[0], O_RDONLY);
    char buf[512];
    ssize_t n = fd >= 0 ? read(fd, buf, sizeof buf) : -1;
    struct stat st;
    int s = fstat(fd, &st) + stat(argv[0], &st);
    lseek(fd, 0, SEEK_SET);
    close(fd);
    char cwd[4096];
    if (!getcwd(cwd, sizeof cwd)) return 1;
    DIR* d = opendir(".");
    int entries = 0;
    if (d) {
        while (readdir(d)) entries++;
        closedir(d);
    }
    write(1, "ok\n", 3);
    printf("%zd %d %d %d %d\n", n, s, entries > 0, (int)getpid() > 0, access(argv[0], R_OK) + isatty(0) + argc);
    return 0;
}
