// POSIX <pthread.h> for macOS arm64 and 64-bit Linux: threads without
// attributes, mutexes, read-write locks, conditions, thread-specific data and
// the names of threads. Attributes other than those of a mutex are not provided.
#ifndef _PCC_CXX_PTHREAD_H
#define _PCC_CXX_PTHREAD_H
#include <sched.h>
#include <sys/types.h>
#include <time.h>
#include <__pcc_threads.h>
typedef __pcc_thread_attributes pthread_attr_t;
#if defined(__APPLE__)
typedef unsigned long pthread_key_t;
#define PTHREAD_MUTEX_NORMAL 0
#define PTHREAD_MUTEX_ERRORCHECK 1
#define PTHREAD_MUTEX_RECURSIVE 2
#else
typedef unsigned int pthread_key_t;
#define PTHREAD_MUTEX_NORMAL 0
#define PTHREAD_MUTEX_RECURSIVE 1
#define PTHREAD_MUTEX_ERRORCHECK 2
#endif
#define PTHREAD_MUTEX_DEFAULT PTHREAD_MUTEX_NORMAL
#define PTHREAD_MUTEX_INITIALIZER {_PCC_MUTEX_SIGNATURE, {0}}
#define PTHREAD_RWLOCK_INITIALIZER {_PCC_RWLOCK_SIGNATURE, {0}}
#define PTHREAD_COND_INITIALIZER {_PCC_COND_SIGNATURE, {0}}
extern "C" {
int pthread_equal(pthread_t, pthread_t);
int pthread_key_create(pthread_key_t *, void (*)(void *));
int pthread_key_delete(pthread_key_t);
void *pthread_getspecific(pthread_key_t);
int pthread_setspecific(pthread_key_t, const void *);
int pthread_getname_np(pthread_t, char *, size_t);
#if defined(__APPLE__)
int pthread_setname_np(const char *);
int pthread_threadid_np(pthread_t, __UINT64_TYPE__ *);
#else
int pthread_setname_np(pthread_t, const char *);
#endif
}
#endif
