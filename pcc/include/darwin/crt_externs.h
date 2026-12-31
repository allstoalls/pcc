// <crt_externs.h> of macOS: the arguments and the environment of the process.
#ifndef _PCC_CRT_EXTERNS_H
#define _PCC_CRT_EXTERNS_H
#include <__pcc_declarations.h>
__PCC_BEGIN_C
int *_NSGetArgc(void);
char ***_NSGetArgv(void);
char ***_NSGetEnviron(void);
char **_NSGetProgname(void);
__PCC_END_C
#endif
