/* POSIX <unistd.h>: files, processes and sysconf. A function that the linked C library
 * lacks is a link error. Functions that are not declared here are diagnosed. */
#ifndef _PCC_UNISTD_H
#define _PCC_UNISTD_H
#include <__pcc_declarations.h>
#include <sys/types.h>
/* Programs choose their POSIX code by this. macOS states 200112 as well, and the
 * owned Linux C library lacks some of what 200809 added. */
#if defined(__APPLE__) || defined(__PCC_HOST_DARWIN__) || defined(__linux__)
#define _POSIX_VERSION 200112L
#endif
#ifndef SEEK_SET
#define SEEK_SET 0
#endif
#ifndef SEEK_CUR
#define SEEK_CUR 1
#endif
#ifndef SEEK_END
#define SEEK_END 2
#endif
#define STDIN_FILENO 0
#define STDOUT_FILENO 1
#define STDERR_FILENO 2
#define F_OK 0
#define X_OK 1
#define W_OK 2
#define R_OK 4
/* The numbers belong to each system's C library. */
#if defined(__linux__)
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
#define _SC_STREAM_MAX 5
#define _SC_VERSION 29
#define _SC_PAGESIZE 30
#define _SC_SEM_VALUE_MAX 33
#define _SC_LINE_MAX 43
#define _SC_IOV_MAX 60
#define _SC_THREADS 67
#define _SC_GETGR_R_SIZE_MAX 69
#define _SC_GETPW_R_SIZE_MAX 70
#define _SC_LOGIN_NAME_MAX 71
#define _SC_TTY_NAME_MAX 72
#define _SC_THREAD_KEYS_MAX 74
#define _SC_THREAD_STACK_MIN 75
#define _SC_NPROCESSORS_CONF 83
#define _SC_NPROCESSORS_ONLN 84
#define _SC_PHYS_PAGES 85
#define _SC_AVPHYS_PAGES 86
#define _SC_MONOTONIC_CLOCK 149
#define _SC_SYMLOOP_MAX 173
#define _SC_HOST_NAME_MAX 180
#else
#ifdef __APPLE__
#define _POSIX_VDISABLE 255
#define F_ULOCK 0
#define F_LOCK 1
#define F_TLOCK 2
#define F_TEST 3
#define _PC_LINK_MAX 1
#define _PC_MAX_CANON 2
#define _PC_MAX_INPUT 3
#define _PC_NAME_MAX 4
#define _PC_PATH_MAX 5
#define _PC_PIPE_BUF 6
#define _PC_CHOWN_RESTRICTED 7
#define _PC_NO_TRUNC 8
#define _PC_VDISABLE 9
#define _PC_CASE_SENSITIVE 11
#define _PC_FILESIZEBITS 18
#define _PC_SYMLINK_MAX 24
#define _CS_PATH 1
#endif
#define _SC_ARG_MAX 1
#define _SC_CHILD_MAX 2
#define _SC_CLK_TCK 3
#define _SC_NGROUPS_MAX 4
#define _SC_OPEN_MAX 5
#define _SC_VERSION 8
#define _SC_LINE_MAX 15
#define _SC_STREAM_MAX 26
#define _SC_PAGESIZE 29
#define _SC_SEM_VALUE_MAX 50
#define _SC_IOV_MAX 56
#define _SC_NPROCESSORS_CONF 57
#define _SC_NPROCESSORS_ONLN 58
#define _SC_GETGR_R_SIZE_MAX 70
#define _SC_GETPW_R_SIZE_MAX 71
#define _SC_HOST_NAME_MAX 72
#define _SC_LOGIN_NAME_MAX 73
#define _SC_MONOTONIC_CLOCK 74
#define _SC_THREAD_KEYS_MAX 86
#define _SC_THREAD_STACK_MIN 93
#define _SC_THREADS 96
#define _SC_TTY_NAME_MAX 101
#define _SC_SYMLOOP_MAX 120
#define _SC_PHYS_PAGES 200
#endif
#define _SC_PAGE_SIZE _SC_PAGESIZE
__PCC_BEGIN_C
#ifdef __cplusplus
[[noreturn]] void _exit(int);
#else
void _exit(int);
#endif
int access(const char *, int);
unsigned int alarm(unsigned int);
int chdir(const char *);
int chown(const char *, uid_t, gid_t);
int close(int);
int dup(int);
int dup2(int, int);
int execv(const char *, char *const *);
int execve(const char *, char *const *, char *const *);
int execvp(const char *, char *const *);
int fchown(int, uid_t, gid_t);
pid_t fork(void);
int fsync(int);
int ftruncate(int, off_t);
char *getcwd(char *, size_t);
gid_t getegid(void);
uid_t geteuid(void);
gid_t getgid(void);
int gethostname(char *, size_t);
int getpagesize(void);
pid_t getpid(void);
pid_t getppid(void);
uid_t getuid(void);
int isatty(int);
int link(const char *, const char *);
int linkat(int, const char *, int, const char *, int);
off_t lseek(int, off_t, int);
int mkstemp(char *);
int pipe(int *);
ssize_t pread(int, void *, size_t, off_t);
ssize_t pwrite(int, const void *, size_t, off_t);
ssize_t read(int, void *, size_t);
ssize_t readlink(const char *, char *, size_t);
int rmdir(const char *);
int setpgid(pid_t, pid_t);
unsigned int sleep(unsigned int);
int symlink(const char *, const char *);
int symlinkat(const char *, int, const char *);
#ifdef __APPLE__
int syscall(int, ...);
#else
long syscall(long, ...);
#endif
long sysconf(int);
int unlink(const char *);
int usleep(unsigned int);
ssize_t write(int, const void *, size_t);
#ifdef __linux__
int getentropy(void *, size_t);
#endif
#ifdef __APPLE__
int chroot(const char *);
size_t confstr(int, char *, size_t);
int faccessat(int, const char *, int, int);
int fchdir(int);
int fchownat(int, const char *, uid_t, gid_t, int);
long fpathconf(int, int);
int getgroups(int, gid_t *);
int getlogin_r(char *, size_t);
int lchown(const char *, uid_t, gid_t);
pid_t getpgid(pid_t);
pid_t getpgrp(void);
pid_t getsid(pid_t);
int lockf(int, int, off_t);
int nice(int);
long pathconf(const char *, int);
int pause(void);
ssize_t readlinkat(int, const char *, char *, size_t);
int setegid(gid_t);
int seteuid(uid_t);
int setgid(gid_t);
int setregid(gid_t, gid_t);
int setreuid(uid_t, uid_t);
pid_t setsid(void);
int setuid(uid_t);
void sync(void);
int truncate(const char *, off_t);
int ttyname_r(int, char *, size_t);
int unlinkat(int, const char *, int);
#endif
__PCC_END_C
#endif
