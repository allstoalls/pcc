#include "_fake_defines.h"
#include "_fake_typedefs.h"

char *getenv(const char *name);
char *mkdtemp(char *template);
int system(const char *command);

int atoi(const char *text);
float strtof(const char *text, char **endptr);
long long strtoll(const char *text, char **endptr, int base);
unsigned long long strtoull(const char *text, char **endptr, int base);
void exit(int status);
void _Exit(int status);
int atexit(void (*callback)(void));
