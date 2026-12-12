#ifndef _PCC_TERMCAP_H
#define _PCC_TERMCAP_H

/* Linux LP64 ncurses termcap public ABI declarations only.
 * Source: ncurses 6.5 snapshot 20250216, include/termcap.h.in,
 * ThomasDickey/ncurses-snapshots commit d5d0e2a9614f845bad74c862db021cfd1515c997.
 * No terminal library implementation or library-version assertion is provided.
 */
#if !defined(__linux__) || (!defined(__x86_64__) && !defined(__aarch64__))
#error termcap.h: unsupported target ABI
#endif

#ifdef __cplusplus
extern "C" {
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
