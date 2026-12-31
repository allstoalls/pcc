#ifndef __PCC_SYS_PARAM_H
#define __PCC_SYS_PARAM_H

#include <sys/types.h>
#include <limits.h>

#if defined(__APPLE__)
#define MAXPATHLEN 1024
#ifndef NBBY
#define NBBY 8
#endif
#elif defined(__linux__)
#define MAXPATHLEN 4096
#define MAXHOSTNAMELEN 64
#define MAXSYMLINKS 20
#define NOFILE 256
#define NGROUPS NGROUPS_MAX
#define DEV_BSIZE 512
#define NBBY 8
#endif

#ifndef MIN
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#endif
#ifndef MAX
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#endif

#endif
