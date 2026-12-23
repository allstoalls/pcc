#ifndef _PCC_FAKE_FNMATCH_H
#define _PCC_FAKE_FNMATCH_H

/* POSIX filename matching is an external libc call. Darwin and Linux
   encode the first two flags differently; retain each target's ABI. */
#if defined(__APPLE__) || defined(__PCC_HOST_DARWIN__)
#define FNM_NOESCAPE 1
#define FNM_PATHNAME 2
#else
#define FNM_NOESCAPE 2
#define FNM_PATHNAME 1
#endif
#define FNM_PERIOD 4
#define FNM_NOMATCH 1
#if defined(__linux__)
#define FNM_FILE_NAME FNM_PATHNAME
#define FNM_LEADING_DIR 8
#define FNM_CASEFOLD 16
#endif

int fnmatch(const char *, const char *, int);

#endif
