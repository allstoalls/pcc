/* The POSIX threads and conditions that <thread> and <condition_variable> are made of.
 *
 * The objects have the sizes and initial bytes of the platform's C library.
 */
#ifndef PCC_OWNED_CPP_THREADS
#define PCC_OWNED_CPP_THREADS

#pragma GCC system_header

#include <__pcc_clock.h>
#include <__pcc_pthread.h>

#if defined(__APPLE__)
typedef struct _opaque_pthread_t *pthread_t;
#define _PCC_COND_SIGNATURE 0x3CB0B1BB
#define _PCC_ONLINE_PROCESSORS 58
#elif defined(_WIN32)
typedef void *pthread_t;
#define _PCC_COND_SIGNATURE 0
#define _PCC_ONLINE_PROCESSORS 84
#else
typedef unsigned long pthread_t;
#define _PCC_COND_SIGNATURE 0
#define _PCC_ONLINE_PROCESSORS 84
#endif

// The same size on each of these systems.
typedef struct { long long __sig; char __opaque[40]; } pthread_cond_t;
struct __pcc_thread_attributes;

extern "C" {
int pthread_cond_wait(pthread_cond_t *, pthread_mutex_t *);
int pthread_cond_timedwait(pthread_cond_t *, pthread_mutex_t *, const timespec *);
int pthread_cond_signal(pthread_cond_t *);
int pthread_cond_broadcast(pthread_cond_t *);
int pthread_cond_destroy(pthread_cond_t *);
int pthread_create(pthread_t *, const __pcc_thread_attributes *, void *(*)(void *), void *);
int pthread_join(pthread_t, void **);
int pthread_detach(pthread_t);
pthread_t pthread_self();
long sysconf(int);
}

#endif
