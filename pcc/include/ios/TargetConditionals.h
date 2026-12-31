// Apple arm64 iOS target facts, checked against the device and simulator SDKs.
#ifndef _PCC_IOS_TARGET_CONDITIONALS_H
#define _PCC_IOS_TARGET_CONDITIONALS_H
#if !defined(__APPLE__) || !defined(__arm64__) || !defined(__ENVIRONMENT_IPHONE_OS_VERSION_MIN_REQUIRED__)
#error TargetConditionals.h requires an arm64 iOS target
#endif

#define TARGET_CPU_ARM64 1
#define TARGET_CPU_ARM 0
#define TARGET_CPU_X86 0
#define TARGET_CPU_X86_64 0
#define TARGET_CPU_PPC 0
#define TARGET_CPU_PPC64 0

#define TARGET_OS_MAC 1
#define TARGET_OS_OSX 0
#define TARGET_OS_IOS 1
#define TARGET_OS_IPHONE 1
#ifdef __APPLE_EMBEDDED_SIMULATOR__
#define TARGET_OS_SIMULATOR 1
#define TARGET_IPHONE_SIMULATOR 1
#define TARGET_OS_EMBEDDED 0
#else
#define TARGET_OS_SIMULATOR 0
#define TARGET_IPHONE_SIMULATOR 0
#define TARGET_OS_EMBEDDED 1
#endif
#define TARGET_OS_MACCATALYST 0
#define TARGET_OS_UIKITFORMAC 0
#define TARGET_OS_DRIVERKIT 0
#define TARGET_OS_TV 0
#define TARGET_OS_VISION 0
#define TARGET_OS_WATCH 0

#define TARGET_RT_64_BIT 1
#define TARGET_RT_LITTLE_ENDIAN 1
#define TARGET_RT_BIG_ENDIAN 0
#define TARGET_RT_MAC_MACHO 1
#endif
