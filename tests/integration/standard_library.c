/* One program for every target: what it prints must not depend on the target. */
#include <ctype.h>
#include <errno.h>
#include <inttypes.h>
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <time.h>
#include <wchar.h>
#include <wctype.h>

static int failures;

static void check(int holds, const char *what) {
    if (!holds) {
        failures++;
        printf("wrong: %s\n", what);
    }
}

/* System objects must fit where the program puts them. */
struct guarded {
    long long before;
    pthread_mutex_t mutex;
    long long between;
    pthread_rwlock_t lock;
    long long after;
    mbstate_t state;
    long long behind;
    pthread_once_t once;
    long long last;
};

static int initialized;
static int destroyed;

static void initialize(void) { initialized++; }
static void destroy(void *value) { destroyed += *(int *)value; }

static void threads(void) {
    static struct guarded g;
    static pthread_once_t once = PTHREAD_ONCE_INIT;
    static int seven = 7;
    pthread_key_t key;

    g.before = 1; g.between = 2; g.after = 3; g.behind = 4; g.last = 5;
    check(pthread_mutex_init(&g.mutex, 0) == 0, "mutex init");
    check(pthread_mutex_lock(&g.mutex) == 0 && pthread_mutex_unlock(&g.mutex) == 0, "mutex");
    check(pthread_rwlock_init(&g.lock, 0) == 0, "rwlock init");
    check(pthread_rwlock_rdlock(&g.lock) == 0 && pthread_rwlock_rdlock(&g.lock) == 0, "two readers");
    check(pthread_rwlock_trywrlock(&g.lock) == EBUSY, "writer waits for readers");
    check(pthread_rwlock_unlock(&g.lock) == 0 && pthread_rwlock_unlock(&g.lock) == 0, "readers leave");
    check(pthread_rwlock_wrlock(&g.lock) == 0 && pthread_rwlock_tryrdlock(&g.lock) != 0, "writer");
    check(pthread_rwlock_unlock(&g.lock) == 0 && pthread_rwlock_destroy(&g.lock) == 0, "writer leaves");
    memset(&g.state, 0, sizeof g.state);
    check(g.before == 1 && g.between == 2 && g.after == 3 && g.behind == 4 && g.last == 5, "guards");

    pthread_once(&once, initialize);
    pthread_once(&once, initialize);
    check(initialized == 1, "once");
    check(pthread_key_create(&key, destroy) == 0 && pthread_getspecific(key) == 0, "new key");
    check(pthread_setspecific(key, &seven) == 0 && pthread_getspecific(key) == &seven, "key");
    check(pthread_key_delete(key) == 0, "delete key");
    check(pthread_equal(pthread_self(), pthread_self()) != 0, "self");
    pthread_mutex_destroy(&g.mutex);
}

static void strings(void) {
    char text[64], *rest, *save;
    char fields[] = "a,,b", *cursor = fields;

    check(strlcpy(text, "hello", 4) == 5 && !strcmp(text, "hel"), "strlcpy");
    check(strlcat(text, "low", sizeof text) == 6 && !strcmp(text, "hellow"), "strlcat");
    check(stpcpy(text, "ab") == text + 2, "stpcpy");
    check(!strcmp(strsep(&cursor, ","), "a") && !strcmp(strsep(&cursor, ","), "") && !strcmp(strsep(&cursor, ","), "b"), "strsep");
    strcpy(text, "one two");
    check(!strcmp(strtok_r(text, " ", &save), "one") && !strcmp(strtok_r(0, " ", &save), "two"), "strtok_r");
    check(strcasecmp("HeLLo", "hEllO") == 0 && strncasecmp("abX", "ABy", 2) == 0, "strcasecmp");
    check(strcasestr("The Quick", "QUI") != 0 && strnlen("abcdef", 3) == 3, "strcasestr");
    check(memmem("abcdef", 6, "cd", 2) != 0 && bcmp("ab", "ab", 2) == 0 && bcmp("ab", "ac", 2) != 0, "memmem");
    check(strtoll("-0x10z", &rest, 0) == -16 && *rest == 'z', "strtoll");
    check(strtoull("18446744073709551615", 0, 10) == ~0ULL && strtol("99999999999999999999", 0, 10) > 0, "strtoull");
    check(strtoimax("-7", 0, 10) == -7 && imaxabs(-7) == 7, "strtoimax");
    check(strtod("1e3", 0) == 1000.0 && strtof("0.5", 0) == 0.5f && atof("2.25") == 2.25, "strtod");
    check(strlen(strerror(ENOENT)) > 0, "strerror");
}

static void wide(void) {
    wchar_t text[16];
    char bytes[16];
    mbstate_t state;
    wchar_t letter = 0;

    memset(&state, 0, sizeof state);
    check(mbrtowc(&letter, "\xc3\xa9", 2, &state) == 2 && letter == 0xe9, "mbrtowc");
    check(wcrtomb(bytes, letter, &state) == 2 && !memcmp(bytes, "\xc3\xa9", 2), "wcrtomb");
    check(mbstowcs(text, "word", 16) == 4 && wcslen(text) == 4 && wcscmp(text, L"word") == 0, "mbstowcs");
    check(wcstombs(bytes, L"back", sizeof bytes) == 4 && !strcmp(bytes, "back"), "wcstombs");
    check(wcstol(L"42", 0, 10) == 42 && wcschr(L"abc", L'b') != 0 && wcsncmp(L"abc", L"abd", 2) == 0, "wcstol");
    check(iswalpha(L'a') && !iswdigit(L'a') && towupper(L'a') == L'A', "iswalpha");
    check(iswpunct(L'!') && !iswpunct(L'a') && iswxdigit(L'F') && !iswxdigit(L'g') && iswblank(L'\t'), "iswpunct");
    check(iswctype(L'x', wctype("lower")) && !iswctype(L'X', wctype("lower")) && wctype("none") == 0, "wctype");
    check(wcrtomb(bytes, 0x20ac, &state) == 3 && wcsrchr(L"a\x20ac" L"b", 0x20ac) != 0 && wctob(L'z') == 'z', "wide values");
}

static int compare(const void *left, const void *right) { return *(const int *)left - *(const int *)right; }

static void numbers(void) {
    div_t small = div(-7, 2);
    ldiv_t middle = ldiv(-7L, 2L);
    lldiv_t large = lldiv(1099511627776LL * 7 + 3, 1099511627776LL);
    int values[] = {3, 1, 2}, wanted = 2;
    int exponent = 0;
    double whole = 0;

    check(small.quot == -3 && small.rem == -1 && middle.quot == -3 && middle.rem == -1, "div");
    check(large.quot == 7 && large.rem == 3, "lldiv");
    qsort(values, 3, sizeof *values, compare);
    check(values[0] == 1 && values[2] == 3 && *(int *)bsearch(&wanted, values, 3, sizeof *values, compare) == 2, "qsort");
    check(sqrtf(9.0f) == 3.0f && floorf(-1.5f) == -2.0f && copysignf(2.0f, -1.0f) == -2.0f, "float functions");
    check(frexp(8.0, &exponent) == 0.5 && exponent == 4 && ldexp(0.5, 4) == 8.0, "frexp");
    check(modf(3.25, &whole) == 0.25 && whole == 3.0 && fmod(7.5, 2.0) == 1.5, "modf");
    check(hypot(3.0, 4.0) == 5.0 && cbrt(27.0) == 3.0 && lround(2.5) == 3 && fma(2.0, 3.0, 4.0) == 10.0, "hypot");
    check(nextafter(1.0, 2.0) > 1.0 && scalbn(1.0, 10) == 1024.0 && ilogb(1024.0) == 10, "nextafter");
}

static void files(void) {
    char *line = 0;
    size_t room = 0;
    char buffer[BUFSIZ];
    fpos_t place;
    FILE *file = tmpfile();

    if (!file) {
        /* A sandbox without files has no temporary ones either. */
        check(errno != 0, "tmpfile");
        return;
    }
    check(setvbuf(file, buffer, _IOFBF, sizeof buffer) == 0, "setvbuf");
    check(fprintf(file, "first\nsecond %d;third", 2) == 20, "fprintf");
    rewind(file);
    check(getline(&line, &room, file) == 6 && !strcmp(line, "first\n") && fgetpos(file, &place) == 0, "getline");
    check(getdelim(&line, &room, ';', file) == 9 && !strcmp(line, "second 2;"), "getdelim");
    check(fsetpos(file, &place) == 0 && fgetc(file) == 's' && ungetc('S', file) == 'S' && getc(file) == 'S', "fsetpos");
    check(fseeko(file, -5, SEEK_END) == 0 && fgets(buffer + 512, 16, file) && !strcmp(buffer + 512, "third"), "fseeko");
    check(fgetc(file) == EOF && feof(file) && !ferror(file), "feof");
    free(line);
    check(fclose(file) == 0, "fclose");
}

static void times(void) {
    time_t moment = 86400LL * 365;
    struct tm parts;
    char text[64];

    check(gmtime_r(&moment, &parts) != 0 && parts.tm_year == 71 && parts.tm_yday == 0 && parts.tm_wday == 5, "gmtime_r");
    check(strftime(text, sizeof text, "%Y-%m-%d %H:%M:%S", &parts) == 19 && !strcmp(text, "1971-01-01 00:00:00"), "strftime");
    check(timegm(&parts) == moment && difftime(moment, 0) == 31536000.0, "timegm");
    check(time(0) > 1700000000 && clock() != (clock_t)-1, "time");
}

int main(void) {
    int first = 0, second = 0;
    char word[8];

    check(sscanf("12 ab 0x1f", "%d %7s %x", &first, word, (unsigned *)&second) == 3 && first == 12 && second == 31, "sscanf");
    check(snprintf(word, sizeof word, "%s", "overflowing") == 11 && !strcmp(word, "overflo"), "snprintf");
    threads();
    strings();
    wide();
    numbers();
    files();
    times();
    printf("standard library: %d wrong\n", failures);
    return failures != 0;
}
