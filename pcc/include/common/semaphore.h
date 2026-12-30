/* POSIX <semaphore.h>. macOS has the unnamed semaphores, but they always fail there. */
#ifndef _PCC_SEMAPHORE_H
#define _PCC_SEMAPHORE_H
#if defined(__cplusplus) && !defined(__APPLE__) && !(defined(__linux__) && defined(__LP64__))
#error owned C++ <semaphore.h> has no C library ABI for this target
#endif
#include <__pcc_declarations.h>
#include <sys/types.h>
#include <time.h>
/* In C mode sem_t comes with the other types of <sys/types.h>. */
#ifdef __APPLE__
#ifdef __cplusplus
typedef int sem_t;
#endif
#define SEM_FAILED ((sem_t *)-1)
#else
#ifdef __cplusplus
union sem_t {
    char __size[32];
    long __align;
};
#endif
#define SEM_FAILED ((sem_t *)0)
#endif
__PCC_BEGIN_C
sem_t *sem_open(const char *, int, ...) __PCC_NOTHROW;
int sem_close(sem_t *) __PCC_NOTHROW;
int sem_unlink(const char *) __PCC_NOTHROW;
int sem_init(sem_t *, int, unsigned int) __PCC_NOTHROW;
int sem_destroy(sem_t *) __PCC_NOTHROW;
int sem_getvalue(sem_t *, int *) __PCC_NOTHROW;
int sem_post(sem_t *) __PCC_NOTHROW;
int sem_trywait(sem_t *) __PCC_NOTHROW;
int sem_wait(sem_t *);
#ifdef __linux__
int sem_timedwait(sem_t *, const struct timespec *);
#endif
__PCC_END_C
#endif
