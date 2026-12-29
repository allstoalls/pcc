#include "_fake_defines.h"
#include "_fake_typedefs.h"

#if defined(__linux__) || defined(_WIN32)
/* The kernel's numbers for x86-64 and AArch64. The runtime has them on Windows
 * as well, where the C library is pcc's own. The other targets' defaults
 * below apply only to names this block does not define. */
#ifndef EAGAIN
#define EAGAIN 11
#endif
#ifndef EDEADLK
#define EDEADLK 35
#endif
#ifndef ENAMETOOLONG
#define ENAMETOOLONG 36
#endif
#ifndef ENOLCK
#define ENOLCK 37
#endif
#ifndef ENOSYS
#define ENOSYS 38
#endif
#ifndef EOVERFLOW
#define EOVERFLOW 75
#endif
#ifndef ENOTSOCK
#define ENOTSOCK 88
#endif
#ifndef EOPNOTSUPP
#define EOPNOTSUPP 95
#endif
#ifndef ETIMEDOUT
#define ETIMEDOUT 110
#endif
#ifndef ECONNREFUSED
#define ECONNREFUSED 111
#endif
#ifndef EALREADY
#define EALREADY 114
#endif
#ifndef EINPROGRESS
#define EINPROGRESS 115
#endif
#ifndef ENOTSUP
#define ENOTSUP EOPNOTSUPP
#endif
#define ESRCH 3
#define E2BIG 7
#define ENOEXEC 8
#define ENOTBLK 15
#define EXDEV 18
#define ENODEV 19
#define ETXTBSY 26
#define EFBIG 27
#define ESPIPE 29
#define EMLINK 31
#define EDOM 33
#define ENOTEMPTY 39
#define ELOOP 40
#define ENOMSG 42
#define EIDRM 43
#define ECHRNG 44
#define EL2NSYNC 45
#define EL3HLT 46
#define EL3RST 47
#define ELNRNG 48
#define EUNATCH 49
#define ENOCSI 50
#define EL2HLT 51
#define EBADE 52
#define EBADR 53
#define EXFULL 54
#define ENOANO 55
#define EBADRQC 56
#define EBADSLT 57
#define EBFONT 59
#define ENOSTR 60
#define ENODATA 61
#define ETIME 62
#define ENOSR 63
#define ENONET 64
#define ENOPKG 65
#define EREMOTE 66
#define ENOLINK 67
#define EADV 68
#define ESRMNT 69
#define ECOMM 70
#define EPROTO 71
#define EMULTIHOP 72
#define EDOTDOT 73
#define EBADMSG 74
#define ENOTUNIQ 76
#define EBADFD 77
#define EREMCHG 78
#define ELIBACC 79
#define ELIBBAD 80
#define ELIBSCN 81
#define ELIBMAX 82
#define ELIBEXEC 83
#define EILSEQ 84
#define ERESTART 85
#define ESTRPIPE 86
#define EUSERS 87
#define EDESTADDRREQ 89
#define EMSGSIZE 90
#define EPROTOTYPE 91
#define ENOPROTOOPT 92
#define EPROTONOSUPPORT 93
#define ESOCKTNOSUPPORT 94
#define EPFNOSUPPORT 96
#define EAFNOSUPPORT 97
#define EADDRINUSE 98
#define EADDRNOTAVAIL 99
#define ENETDOWN 100
#define ENETUNREACH 101
#define ENETRESET 102
#define ECONNABORTED 103
#define ECONNRESET 104
#define ENOBUFS 105
#define EISCONN 106
#define ENOTCONN 107
#define ESHUTDOWN 108
#define ETOOMANYREFS 109
#define EHOSTDOWN 112
#define EHOSTUNREACH 113
#define ESTALE 116
#define EUCLEAN 117
#define ENOTNAM 118
#define ENAVAIL 119
#define EISNAM 120
#define EREMOTEIO 121
#define EDQUOT 122
#define ENOMEDIUM 123
#define EMEDIUMTYPE 124
#define ECANCELED 125
#define ENOKEY 126
#define EKEYEXPIRED 127
#define EKEYREVOKED 128
#define EKEYREJECTED 129
#define EOWNERDEAD 130
#define ENOTRECOVERABLE 131
#define ERFKILL 132
#define EHWPOISON 133
#define EDEADLOCK EDEADLK
#endif

#ifndef EPERM
#define EPERM 1
#endif
#ifndef ENOENT
#define ENOENT 2
#endif
#ifndef EINTR
#define EINTR 4
#endif
#ifndef EIO
#define EIO 5
#endif
#ifndef ENXIO
#define ENXIO 6
#endif
#ifndef EBADF
#define EBADF 9
#endif
#ifndef ECHILD
#define ECHILD 10
#endif
#ifndef ENOSYS
#if defined(__APPLE__)
#define ENOSYS 78
#endif
#endif
#ifndef ENOTSOCK
#define ENOTSOCK 38
#endif
#ifndef EDEADLK
#define EDEADLK 11
#endif
#ifndef ENOMEM
#define ENOMEM 12
#endif
#ifndef EACCES
#define EACCES 13
#endif
#ifndef EFAULT
#define EFAULT 14
#endif
#ifndef EBUSY
#define EBUSY 16
#endif
#ifndef EEXIST
#define EEXIST 17
#endif
#ifndef ENOTDIR
#define ENOTDIR 20
#endif
#ifndef EISDIR
#define EISDIR 21
#endif
#ifndef EINVAL
#define EINVAL 22
#endif
#ifndef ENFILE
#define ENFILE 23
#endif
#ifndef EMFILE
#define EMFILE 24
#endif
#ifndef ENOTTY
#define ENOTTY 25
#endif
#ifndef ENOSPC
#define ENOSPC 28
#endif
#ifndef EROFS
#define EROFS 30
#endif
#ifndef EPIPE
#define EPIPE 32
#endif
#ifndef ERANGE
#define ERANGE 34
#endif
#ifndef EAGAIN
#define EAGAIN 35
#endif
#ifndef EWOULDBLOCK
#define EWOULDBLOCK EAGAIN
#endif
/* Non-blocking connect uses the selected target's kernel error values. */
#ifndef EINPROGRESS
#define EINPROGRESS 36
#endif
#ifndef EALREADY
#define EALREADY 37
#endif
#ifndef ENOTSUP
#define ENOTSUP 45
#endif
#ifndef ENAMETOOLONG
#define ENAMETOOLONG 63
#endif
#ifndef ETIMEDOUT
#define ETIMEDOUT 60
#endif
#ifndef ENOLCK
#define ENOLCK 77
#endif
#if !defined(EAUTH) && !defined(__linux__)
#define EAUTH 80
#endif
#ifndef EOVERFLOW
#define EOVERFLOW 84
#endif
#ifndef EOPNOTSUPP
#define EOPNOTSUPP 102
#endif

/* Socket completion reports the selected target's exact SO_ERROR value. */
#ifndef ECONNREFUSED
#define ECONNREFUSED 61
#endif

/* Use the platform ABI: hosted Linux resolves this in libc, while the owned
 * Linux provider forwards it to the runtime's native TLS errno cell. Darwin
 * keeps its system accessor. The owned Windows library exports the accessor
 * under its usual name there. */
#ifndef errno
#if defined(__linux__)
int *__errno_location(void);
#define errno (*__errno_location())
#elif defined(__APPLE__) || defined(__PCC_HOST_DARWIN__)
int *__error(void);
#define errno (*__error())
#elif defined(_WIN32)
int *_errno(void);
#define errno (*_errno())
#endif
#endif
