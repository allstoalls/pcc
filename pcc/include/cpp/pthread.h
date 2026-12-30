// POSIX <pthread.h> for macOS arm64 and 64-bit Linux: threads, mutexes,
// read-write locks, conditions, one-time initialization, thread-specific data
// and the names of threads. The attributes, the cancellation and the policy of a
// thread and pthread_atfork are there on macOS only. The attributes of a
// read-write lock or a condition are not provided.
#ifndef _PCC_CXX_PTHREAD_H
#define _PCC_CXX_PTHREAD_H
#include <sched.h>
#include <sys/types.h>
#include <time.h>
#include <__pcc_threads.h>
#if defined(__APPLE__)
struct __pcc_thread_attributes { long __sig; char __opaque[56]; };
typedef struct { long __sig; char __opaque[8]; } pthread_once_t;
#define PTHREAD_ONCE_INIT {0x30B1BCBA, {0}}
#define PTHREAD_CREATE_JOINABLE 1
#define PTHREAD_CREATE_DETACHED 2
typedef unsigned long pthread_key_t;
#define PTHREAD_MUTEX_NORMAL 0
#define PTHREAD_MUTEX_ERRORCHECK 1
#define PTHREAD_MUTEX_RECURSIVE 2
#else
typedef int pthread_once_t;
#define PTHREAD_ONCE_INIT 0
typedef unsigned int pthread_key_t;
#define PTHREAD_MUTEX_NORMAL 0
#define PTHREAD_MUTEX_RECURSIVE 1
#define PTHREAD_MUTEX_ERRORCHECK 2
#endif
typedef __pcc_thread_attributes pthread_attr_t;
struct __pcc_lock_attributes;
typedef __pcc_lock_attributes pthread_rwlockattr_t;
struct __pcc_condition_attributes;
typedef __pcc_condition_attributes pthread_condattr_t;
#define PTHREAD_MUTEX_DEFAULT PTHREAD_MUTEX_NORMAL
#define PTHREAD_MUTEX_INITIALIZER {_PCC_MUTEX_SIGNATURE, {0}}
#define PTHREAD_RWLOCK_INITIALIZER {_PCC_RWLOCK_SIGNATURE, {0}}
#define PTHREAD_COND_INITIALIZER {_PCC_COND_SIGNATURE, {0}}
extern "C" {
int pthread_equal(pthread_t, pthread_t);
int pthread_once(pthread_once_t *, void (*)());
int pthread_rwlock_init(pthread_rwlock_t *, const pthread_rwlockattr_t *);
int pthread_cond_init(pthread_cond_t *, const pthread_condattr_t *);
int pthread_key_create(pthread_key_t *, void (*)(void *));
int pthread_key_delete(pthread_key_t);
void *pthread_getspecific(pthread_key_t);
int pthread_setspecific(pthread_key_t, const void *);
int pthread_getname_np(pthread_t, char *, size_t);
#if defined(__APPLE__)
int pthread_atfork(void (*)(), void (*)(), void (*)());
int pthread_attr_init(pthread_attr_t *);
int pthread_attr_destroy(pthread_attr_t *);
int pthread_attr_setdetachstate(pthread_attr_t *, int);
int pthread_attr_setstacksize(pthread_attr_t *, size_t);
int pthread_cancel(pthread_t);
int pthread_cond_timedwait_relative_np(pthread_cond_t *, pthread_mutex_t *, const timespec *);
int pthread_getschedparam(pthread_t, int *, sched_param *);
int pthread_setname_np(const char *);
int pthread_threadid_np(pthread_t, __UINT64_TYPE__ *);
#else
int pthread_setname_np(pthread_t, const char *);
#endif
}
#endif
