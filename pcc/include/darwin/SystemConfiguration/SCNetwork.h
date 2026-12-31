/* The older names of the flags in <SystemConfiguration/SCNetworkReachability.h>. */
#ifndef _PCC_SCNETWORK_H
#define _PCC_SCNETWORK_H
#include <stdint.h>
typedef uint32_t SCNetworkConnectionFlags;
enum {
    kSCNetworkFlagsTransientConnection = 1 << 0,
    kSCNetworkFlagsReachable = 1 << 1,
    kSCNetworkFlagsConnectionRequired = 1 << 2,
    kSCNetworkFlagsConnectionAutomatic = 1 << 3,
    kSCNetworkFlagsInterventionRequired = 1 << 4,
    kSCNetworkFlagsIsLocalAddress = 1 << 16,
    kSCNetworkFlagsIsDirect = 1 << 17
};
#endif
