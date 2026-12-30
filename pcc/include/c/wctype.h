#ifndef _FAKE_WCTYPE_H
#define _FAKE_WCTYPE_H

#include "_fake_defines.h"
#include "_fake_typedefs.h"

#define WEOF ((wint_t)-1)

int iswalnum(wint_t);
int iswalpha(wint_t);
int iswblank(wint_t);
int iswcntrl(wint_t);
int iswdigit(wint_t);
int iswctype(wint_t, wctype_t);
int iswgraph(wint_t);
int iswlower(wint_t);
int iswprint(wint_t);
int iswpunct(wint_t);
int iswspace(wint_t);
int iswupper(wint_t);
int iswxdigit(wint_t);
wint_t towlower(wint_t);
wint_t towupper(wint_t);
wctype_t wctype(const char *);

#endif
