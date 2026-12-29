#ifndef _FAKE_UNISTD_H
#define _FAKE_UNISTD_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

/* Programs choose their POSIX code by this. Darwin states 200112 as well; the
   owned Linux C library lacks some of what 200809 added. */
#if defined(__APPLE__) || defined(__PCC_HOST_DARWIN__) || defined(__linux__)
#define _POSIX_VERSION 200112L
#endif

ssize_t read(int fd, void *buf, size_t count);
ssize_t write(int fd, const void *buf, size_t count);
int close(int fd);
int pipe(int pipefd[2]);
pid_t fork(void);
void _exit(int status);
char *getcwd(char *buf, size_t size);
off_t lseek(int fd, off_t offset, int whence);
int isatty(int fd);
int fsync(int fd);
int ftruncate(int fd, off_t length);
ssize_t pread(int fd, void *buf, size_t count, off_t offset);
ssize_t pwrite(int fd, const void *buf, size_t count, off_t offset);
int unlink(const char *path);
int rmdir(const char *path);
ssize_t readlink(const char *restrict path, char *restrict buf, size_t bufsize);
pid_t getpid(void);
uid_t geteuid(void);
int fchown(int fd, uid_t owner, gid_t group);
long sysconf(int name);
int getpagesize(void);
unsigned int sleep(unsigned int seconds);
unsigned int alarm(unsigned int seconds);
int usleep(useconds_t usec);
int mkstemp(char *template);
int access(const char *path, int amode);

#ifndef F_OK
#define F_OK 0
#endif
#ifndef X_OK
#define X_OK 1
#endif
#ifndef W_OK
#define W_OK 2
#endif
#ifndef R_OK
#define R_OK 4
#endif
#if defined(__linux__)
#define STDIN_FILENO 0
#define STDOUT_FILENO 1
#define STDERR_FILENO 2
#define _POSIX_VDISABLE 0
#define F_ULOCK 0
#define F_LOCK 1
#define F_TLOCK 2
#define F_TEST 3
#define _PC_LINK_MAX 0
#define _PC_NAME_MAX 3
#define _PC_PATH_MAX 4
#define _PC_PIPE_BUF 5
#define _SC_ARG_MAX 0
#define _SC_CHILD_MAX 1
#define _SC_CLK_TCK 2
#define _SC_NGROUPS_MAX 3
#define _SC_OPEN_MAX 4
#define _SC_PAGE_SIZE 30
#define _SC_IOV_MAX 60
#define _SC_GETPW_R_SIZE_MAX 70
#define _SC_LOGIN_NAME_MAX 71
#define _SC_NPROCESSORS_CONF 83
#define _SC_PHYS_PAGES 85
#define _SC_AVPHYS_PAGES 86
#define _SC_MONOTONIC_CLOCK 149
#define _SC_HOST_NAME_MAX 180
#endif
/* The numbers belong to each system's C library. */
#ifndef _SC_PAGESIZE
#if defined(__linux__)
#define _SC_PAGESIZE 30
#else
#define _SC_PAGESIZE 29
#endif
#endif
#ifndef _SC_NPROCESSORS_ONLN
#if defined(__linux__)
#define _SC_NPROCESSORS_ONLN 84
#else
#define _SC_NPROCESSORS_ONLN 58
#endif
#endif

#if defined(__linux__)
int chdir(const char *path);
int dup(int descriptor);
int dup2(int descriptor, int wanted);
gid_t getgid(void);
int getentropy(void *buffer, size_t size);
#endif

#endif
