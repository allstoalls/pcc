/* pthread_t of the platform, which <signal.h> also names. */
#ifndef PCC_OWNED_CPP_PTHREAD_T
#define PCC_OWNED_CPP_PTHREAD_T

#pragma GCC system_header

#if defined(__APPLE__)
typedef struct _opaque_pthread_t *pthread_t;
#elif defined(_WIN32)
typedef void *pthread_t;
#else
typedef unsigned long pthread_t;
#endif

#endif
