/* POSIX <sys/wait.h>: wait, waitpid and the meaning of a status. waitid is not provided. */
#ifndef _PCC_SYS_WAIT_H
#define _PCC_SYS_WAIT_H
#include <__pcc_declarations.h>
#include <sys/types.h>
#define WNOHANG 1
#define WUNTRACED 2
#ifdef __APPLE__
#define WCONTINUED 0x10
#define WIFCONTINUED(status) (((status) & 0xffff) == 0x137f)
#define WIFSTOPPED(status) (((status) & 0xff) == 0x7f && ((status) >> 8 & 0xff) != 0x13)
#else
#define WSTOPPED 2
#define WEXITED 4
#define WCONTINUED 8
#define WNOWAIT 0x01000000
#define WIFCONTINUED(status) ((status) == 0xffff)
#define WIFSTOPPED(status) (((status) & 0xff) == 0x7f)
#endif
#define WCOREFLAG 0x80
#define WIFEXITED(status) (((status) & 0x7f) == 0)
#define WIFSIGNALED(status) (((status) & 0x7f) != 0 && ((status) & 0x7f) != 0x7f)
#define WEXITSTATUS(status) ((status) >> 8 & 0xff)
#define WTERMSIG(status) ((status) & 0x7f)
#define WSTOPSIG(status) ((status) >> 8 & 0xff)
#define WCOREDUMP(status) ((status) & WCOREFLAG)
__PCC_BEGIN_C
pid_t wait(int *);
pid_t waitpid(pid_t, int *, int);
__PCC_END_C
#endif
