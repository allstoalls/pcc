/* Time zones of the CoreFoundation framework. */
#ifndef _PCC_CFTIMEZONE_H
#define _PCC_CFTIMEZONE_H
#include <CoreFoundation/CFString.h>
typedef const struct __CFTimeZone *CFTimeZoneRef;
typedef double CFTimeInterval;
typedef CFTimeInterval CFAbsoluteTime;
#ifdef __cplusplus
extern "C" {
#endif
CFTypeID CFTimeZoneGetTypeID(void);
CFTimeZoneRef CFTimeZoneCopySystem(void);
void CFTimeZoneResetSystem(void);
CFTimeZoneRef CFTimeZoneCopyDefault(void);
void CFTimeZoneSetDefault(CFTimeZoneRef);
CFStringRef CFTimeZoneGetName(CFTimeZoneRef);
CFTimeInterval CFTimeZoneGetSecondsFromGMT(CFTimeZoneRef, CFAbsoluteTime);
#ifdef __cplusplus
}
#endif
#endif
