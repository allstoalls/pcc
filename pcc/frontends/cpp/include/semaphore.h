// POSIX <semaphore.h>. macOS has the unnamed semaphores, but they always fail there.
#ifndef _PCC_CXX_SEMAPHORE_H
#define _PCC_CXX_SEMAPHORE_H
#if !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <semaphore.h> has no C library ABI for this target
#endif
#include <time.h>
#ifdef __APPLE__
#define _PCC_LIBC_NOEXCEPT
#else
#define _PCC_LIBC_NOEXCEPT noexcept
#endif
#ifdef __APPLE__
using sem_t = int;
#define SEM_FAILED ((sem_t *)-1)
#else
union sem_t {
    char __size[32];
    long __align;
};
#define SEM_FAILED ((sem_t *)0)
#endif
extern "C" {
sem_t *sem_open(const char *, int, ...) _PCC_LIBC_NOEXCEPT;
int sem_close(sem_t *) _PCC_LIBC_NOEXCEPT;
int sem_unlink(const char *) _PCC_LIBC_NOEXCEPT;
int sem_init(sem_t *, int, unsigned int) _PCC_LIBC_NOEXCEPT;
int sem_destroy(sem_t *) _PCC_LIBC_NOEXCEPT;
int sem_getvalue(sem_t *, int *) _PCC_LIBC_NOEXCEPT;
int sem_post(sem_t *) _PCC_LIBC_NOEXCEPT;
int sem_trywait(sem_t *) _PCC_LIBC_NOEXCEPT;
int sem_wait(sem_t *);
#ifdef __linux__
int sem_timedwait(sem_t *, const struct timespec *);
#endif
}
#undef _PCC_LIBC_NOEXCEPT
#endif
