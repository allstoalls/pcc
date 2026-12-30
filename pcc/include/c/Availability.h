#ifndef __PCC_AVAILABILITY_H
#define __PCC_AVAILABILITY_H
/* Preserve the configured deployment target if one was supplied. */
#if defined(__ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__) && !defined(__MAC_OS_X_VERSION_MIN_REQUIRED)
#define __MAC_OS_X_VERSION_MIN_REQUIRED __ENVIRONMENT_MAC_OS_X_VERSION_MIN_REQUIRED__
#endif
#endif
