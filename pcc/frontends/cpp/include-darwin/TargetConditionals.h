// Target facts for the arm64 macOS ABI. Only this target searches this directory.
#ifndef _PCC_MACOS_TARGET_CONDITIONALS_H
#define _PCC_MACOS_TARGET_CONDITIONALS_H
#if !defined(__APPLE__) || !defined(__MACH__) || !defined(__arm64__) || !defined(__AARCH64EL__)
#error TargetConditionals.h requires an arm64 macOS target
#endif

#define TARGET_CPU_ARM64 1
#define TARGET_CPU_ARM 0
#define TARGET_CPU_X86 0
#define TARGET_CPU_X86_64 0
#define TARGET_CPU_PPC 0
#define TARGET_CPU_PPC64 0

#define TARGET_OS_MAC 1
#define TARGET_OS_OSX 1
#define TARGET_OS_IOS 0
#define TARGET_OS_IPHONE 0
#define TARGET_OS_SIMULATOR 0
#define TARGET_IPHONE_SIMULATOR 0
#define TARGET_OS_EMBEDDED 0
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
