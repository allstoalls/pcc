// POSIX <unistd.h> for macOS arm64 and 64-bit Linux: files, processes and
// sysconf. A function that the linked C library lacks is a link error. The
// functions that are not declared here are diagnosed.
#ifndef _PCC_CXX_LINUX_UNISTD_H
#define _PCC_CXX_LINUX_UNISTD_H
#include <sys/types.h>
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
#if defined(__APPLE__)
#define _SC_CLK_TCK 3
#define _SC_OPEN_MAX 5
#define _SC_PAGESIZE 29
#define _SC_NPROCESSORS_CONF 57
#define _SC_NPROCESSORS_ONLN 58
#define _SC_PHYS_PAGES 200
#else
#define _SC_CLK_TCK 2
#define _SC_OPEN_MAX 4
#define _SC_PAGESIZE 30
#define _SC_NPROCESSORS_CONF 83
#define _SC_NPROCESSORS_ONLN 84
#define _SC_PHYS_PAGES 85
#endif
#define _SC_PAGE_SIZE _SC_PAGESIZE
extern "C" {
off_t lseek(int, off_t, int);
int access(const char *, int);
[[noreturn]] void _exit(int);
unsigned int alarm(unsigned int);
int chdir(const char *);
int close(int);
int dup(int);
int dup2(int, int);
int execv(const char *, char *const *);
int execve(const char *, char *const *, char *const *);
int execvp(const char *, char *const *);
pid_t fork();
int fsync(int);
int ftruncate(int, off_t);
char *getcwd(char *, size_t);
int getpagesize();
pid_t getpid();
pid_t getppid();
uid_t getuid();
uid_t geteuid();
gid_t getgid();
gid_t getegid();
int isatty(int);
int pipe(int *);
ssize_t read(int, void *, size_t);
ssize_t readlink(const char *, char *, size_t);
int rmdir(const char *);
unsigned int sleep(unsigned int);
#if defined(__APPLE__)
int syscall(int, ...);
#else
long syscall(long, ...);
#endif
long sysconf(int);
int unlink(const char *);
int usleep(unsigned int);
ssize_t write(int, const void *, size_t);
}
#endif
