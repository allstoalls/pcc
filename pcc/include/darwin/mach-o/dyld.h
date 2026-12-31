// <mach-o/dyld.h> of macOS: the images that the dynamic linker loaded.
#ifndef _PCC_MACH_O_DYLD_H
#define _PCC_MACH_O_DYLD_H
#include <__pcc_declarations.h>
#include <stdint.h>
struct mach_header;
__PCC_BEGIN_C
int _NSGetExecutablePath(char *, uint32_t *);
uint32_t _dyld_image_count(void);
const struct mach_header *_dyld_get_image_header(uint32_t);
intptr_t _dyld_get_image_vmaddr_slide(uint32_t);
const char *_dyld_get_image_name(uint32_t);
__PCC_END_C
#endif
