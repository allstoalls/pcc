// POSIX <sys/wait.h> for macOS arm64 and 64-bit Linux: wait, waitpid and the
// meaning of a status. waitid and struct rusage are not provided.
#ifndef _PCC_CXX_SYS_WAIT_H
#define _PCC_CXX_SYS_WAIT_H
#include <sys/types.h>
#define WNOHANG 1
#define WUNTRACED 2
#if defined(__APPLE__)
#define WCONTINUED 0x10
#define WIFCONTINUED(status) (((status) & 0xffff) == 0x137f)
#define WIFSTOPPED(status) (((status) & 0xff) == 0x7f && ((status) >> 8 & 0xff) != 0x13)
#else
#define WCONTINUED 8
#define WIFCONTINUED(status) ((status) == 0xffff)
#define WIFSTOPPED(status) (((status) & 0xff) == 0x7f)
#endif
#define WIFEXITED(status) (((status) & 0x7f) == 0)
#define WIFSIGNALED(status) (((status) & 0x7f) != 0 && ((status) & 0x7f) != 0x7f)
#define WEXITSTATUS(status) ((status) >> 8 & 0xff)
#define WTERMSIG(status) ((status) & 0x7f)
#define WSTOPSIG(status) ((status) >> 8 & 0xff)
#define WCOREDUMP(status) ((status) & 0x80)
extern "C" {
pid_t wait(int *);
pid_t waitpid(pid_t, int *, int);
}
#endif
