// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/uio.h>
#include <unistd.h>
int main(int argc, char** argv) {
    char path[] = "/tmp/ftlc-train-mapXXXXXX";
    int fd = mkstemp(path);
    if (fd < 0) return 1;
    const char* parts[2] = {"hello ", "mapped world\n"};
    struct iovec iov[2] = {{(void*)parts[0], strlen(parts[0])}, {(void*)parts[1], strlen(parts[1])}};
    writev(fd, iov, 2);
    write(fd, argv[0], strlen(argv[0]));
    struct stat st;
    fstat(fd, &st);
    char* p = mmap(NULL, (size_t)st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);
    int ok = p != MAP_FAILED && memcmp(p, "hello", 5) == 0;
    if (p != MAP_FAILED) munmap(p, (size_t)st.st_size);
    fcntl(fd, F_SETFD, FD_CLOEXEC);
    close(fd);
    char real[4096];
    int have = realpath(path, real) != NULL && access(real, R_OK) == 0;
    unlink(path);
    long n = strtol(argc > 1 ? argv[1] : "17", NULL, 0);
    printf("%d %d %lld %ld %s\n", ok, have, (long long)st.st_size, n, strerror(2));
    return 0;
}
