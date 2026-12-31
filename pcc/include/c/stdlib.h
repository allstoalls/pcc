#include "_fake_defines.h"
#include "_fake_typedefs.h"

char *getenv(const char *name);
char *mkdtemp(char *template);
char *realpath(const char *path, char *resolved);
int system(const char *command);

int atoi(const char *text);
float strtof(const char *text, char **endptr);
long long strtoll(const char *text, char **endptr, int base);
unsigned long long strtoull(const char *text, char **endptr, int base);
void exit(int status);
void _Exit(int status);
int atexit(void (*callback)(void));
long long atoll(const char *text);
long double strtold(const char *text, char **endptr);
div_t div(int numerator, int denominator);
ldiv_t ldiv(long numerator, long denominator);
lldiv_t lldiv(long long numerator, long long denominator);
int mblen(const char *text, size_t count);
void *aligned_alloc(size_t alignment, size_t size);
int posix_memalign(void **result, size_t alignment, size_t size);
int at_quick_exit(void (*callback)(void));
void quick_exit(int status);
