/* The POSIX locks that <mutex> and <shared_mutex> are made of.
 *
 * The objects have the sizes and initial bytes of the platform's C library.
 */
#ifndef PCC_OWNED_CPP_PTHREAD
#define PCC_OWNED_CPP_PTHREAD

#pragma GCC system_header

#if defined(__APPLE__)
typedef struct { long __sig; char __opaque[56]; } pthread_mutex_t;
typedef struct { long __sig; char __opaque[192]; } pthread_rwlock_t;
#define _PCC_MUTEX_SIGNATURE 0x32AAABA7
#define _PCC_MUTEX_MORE_WORDS , __word5, __word6, __word7
#define _PCC_MUTEX_MORE_ZEROS , __word5(0), __word6(0), __word7(0)
#define _PCC_RWLOCK_SIGNATURE 0x2DA8B3B4
#elif defined(__linux__) && (defined(__x86_64__) || defined(__wasm64__))
typedef struct { long __sig; char __opaque[32]; } pthread_mutex_t;
typedef struct { long __sig; char __opaque[48]; } pthread_rwlock_t;
#define _PCC_MUTEX_SIGNATURE 0
#define _PCC_MUTEX_MORE_WORDS
#define _PCC_MUTEX_MORE_ZEROS
#define _PCC_RWLOCK_SIGNATURE 0
#elif defined(_WIN32)
// The owned thread adapters: a slim lock of one word, then what a recursive one needs.
typedef struct { long long __sig; char __opaque[32]; } pthread_mutex_t;
typedef struct { long long __sig; char __opaque[48]; } pthread_rwlock_t;
#define _PCC_MUTEX_SIGNATURE 0
#define _PCC_MUTEX_MORE_WORDS
#define _PCC_MUTEX_MORE_ZEROS
#define _PCC_RWLOCK_SIGNATURE 0
#elif defined(__linux__) && defined(__aarch64__)
typedef struct { long __sig; char __opaque[40]; } pthread_mutex_t;
typedef struct { long __sig; char __opaque[48]; } pthread_rwlock_t;
#define _PCC_MUTEX_SIGNATURE 0
#define _PCC_MUTEX_MORE_WORDS , __word5
#define _PCC_MUTEX_MORE_ZEROS , __word5(0)
#define _PCC_RWLOCK_SIGNATURE 0
#else
#error "pcc: the layout of this platform's POSIX locks is unknown"
#endif

// Large enough for the attributes of each of these systems.
typedef struct { long long __sig; char __opaque[8]; } pthread_mutexattr_t;
#if defined(__APPLE__)
#define _PCC_MUTEX_RECURSIVE 2
#else
#define _PCC_MUTEX_RECURSIVE 1
#endif

extern "C" {
int pthread_mutexattr_init(pthread_mutexattr_t *);
int pthread_mutexattr_settype(pthread_mutexattr_t *, int);
int pthread_mutexattr_destroy(pthread_mutexattr_t *);
int pthread_mutex_init(pthread_mutex_t *, const pthread_mutexattr_t *);
int sched_yield();
int pthread_mutex_lock(pthread_mutex_t *);
int pthread_mutex_trylock(pthread_mutex_t *);
int pthread_mutex_unlock(pthread_mutex_t *);
int pthread_mutex_destroy(pthread_mutex_t *);
int pthread_rwlock_wrlock(pthread_rwlock_t *);
int pthread_rwlock_trywrlock(pthread_rwlock_t *);
int pthread_rwlock_rdlock(pthread_rwlock_t *);
int pthread_rwlock_tryrdlock(pthread_rwlock_t *);
int pthread_rwlock_unlock(pthread_rwlock_t *);
int pthread_rwlock_destroy(pthread_rwlock_t *);
}

#endif
