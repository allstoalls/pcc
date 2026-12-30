#ifndef _PCC_TERMCAP_H
#define _PCC_TERMCAP_H

/* LP64 ncurses termcap public ABI declarations only; Darwin's ncurses 6
 * declares the same types, and states its version to every program.
 * Source: ncurses 6.5 snapshot 20250216, include/termcap.h.in,
 * ThomasDickey/ncurses-snapshots commit d5d0e2a9614f845bad74c862db021cfd1515c997.
 * No terminal library implementation is provided, nor a version for Linux.
 */
#if (!defined(__linux__) && !defined(__APPLE__) && !defined(__PCC_HOST_DARWIN__)) || \
    (!defined(__x86_64__) && !defined(__aarch64__))
#error termcap.h: unsupported target ABI
#endif

#ifdef __cplusplus
extern "C" {
#endif

#if !defined(__linux__)
#define NCURSES_VERSION "6.0"
#endif
#define NCURSES_OSPEED short
extern char PC;
extern char *UP;
extern char *BC;
extern short ospeed;

extern char *tgetstr(const char *, char **);
extern char *tgoto(const char *, int, int);
extern int tgetent(char *, const char *);
extern int tgetflag(const char *);
extern int tgetnum(const char *);
extern int tputs(const char *, int, int (*)(int));

#ifdef __cplusplus
}
#endif

#endif
