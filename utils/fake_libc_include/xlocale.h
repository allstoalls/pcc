#ifndef _FAKE_XLOCALE_H
#define _FAKE_XLOCALE_H

#include <locale.h>

/* macOS locale objects. Other targets have no <xlocale.h>. */
#ifndef __APPLE__
#error "<xlocale.h> is available for macOS only"
#endif

typedef struct _xlocale *locale_t;

#define LC_GLOBAL_LOCALE ((locale_t)-1)
#define LC_COLLATE_MASK (1 << 0)
#define LC_CTYPE_MASK (1 << 1)
#define LC_MESSAGES_MASK (1 << 2)
#define LC_MONETARY_MASK (1 << 3)
#define LC_NUMERIC_MASK (1 << 4)
#define LC_TIME_MASK (1 << 5)
#define LC_ALL_MASK (LC_COLLATE_MASK | LC_CTYPE_MASK | LC_MESSAGES_MASK | \
                     LC_MONETARY_MASK | LC_NUMERIC_MASK | LC_TIME_MASK)

locale_t duplocale(locale_t locale);
int freelocale(locale_t locale);
locale_t newlocale(int mask, const char *name, locale_t base);
locale_t uselocale(locale_t locale);
double strtod_l(const char *text, char **end, locale_t locale);
float strtof_l(const char *text, char **end, locale_t locale);
long double strtold_l(const char *text, char **end, locale_t locale);

#endif
