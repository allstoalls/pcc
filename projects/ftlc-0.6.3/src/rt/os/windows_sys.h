// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __builtin_syscall(...) __FTL_SYSCALL6(__VA_ARGS__, 0, 0, 0, 0, 0, 0)
#define __FTL_SYSCALL6(n, a, b, c, d, e, f, ...) \
  n((long)(a), (long)(b), (long)(c), (long)(d), (long)(e), (long)(f))
#define __FTL_DEF(n) long __FTL_NR_##n(long, long, long, long, long, long);
__FTL_DEF(accept) __FTL_DEF(accept4) __FTL_DEF(bind) __FTL_DEF(chdir) __FTL_DEF(clock_getres) __FTL_DEF(clock_gettime)
__FTL_DEF(clock_nanosleep) __FTL_DEF(clone) __FTL_DEF(close) __FTL_DEF(close_range) __FTL_DEF(connect) __FTL_DEF(dup)
__FTL_DEF(dup3)
__FTL_DEF(execve) __FTL_DEF(exit) __FTL_DEF(exit_group) __FTL_DEF(faccessat) __FTL_DEF(fadvise64) __FTL_DEF(fallocate)
__FTL_DEF(fchdir) __FTL_DEF(fchmod) __FTL_DEF(fchmodat) __FTL_DEF(fchown) __FTL_DEF(fchownat) __FTL_DEF(fcntl)
__FTL_DEF(fdatasync) __FTL_DEF(flock) __FTL_DEF(fstat) __FTL_DEF(fstatfs) __FTL_DEF(fsync) __FTL_DEF(ftruncate)
__FTL_DEF(futex) __FTL_DEF(getcpu) __FTL_DEF(getcwd) __FTL_DEF(getdents64) __FTL_DEF(getegid) __FTL_DEF(geteuid)
__FTL_DEF(getgid) __FTL_DEF(getgroups) __FTL_DEF(getitimer) __FTL_DEF(getpeername) __FTL_DEF(getpgid) __FTL_DEF(getpid)
__FTL_DEF(getppid) __FTL_DEF(getpriority) __FTL_DEF(getrandom) __FTL_DEF(getrlimit) __FTL_DEF(getrusage)
__FTL_DEF(getsid) __FTL_DEF(getsockname) __FTL_DEF(getsockopt) __FTL_DEF(gettid) __FTL_DEF(gettimeofday)
__FTL_DEF(getuid) __FTL_DEF(ioctl) __FTL_DEF(kill) __FTL_DEF(linkat) __FTL_DEF(listen) __FTL_DEF(lseek)
__FTL_DEF(madvise) __FTL_DEF(memfd_create) __FTL_DEF(mkdirat) __FTL_DEF(mknodat) __FTL_DEF(mlock) __FTL_DEF(mmap)
__FTL_DEF(mprotect) __FTL_DEF(mremap) __FTL_DEF(msync) __FTL_DEF(munlock) __FTL_DEF(munmap) __FTL_DEF(nanosleep)
__FTL_DEF(newfstatat) __FTL_DEF(openat) __FTL_DEF(pipe2) __FTL_DEF(poll) __FTL_DEF(ppoll) __FTL_DEF(pread64)
__FTL_DEF(pselect6) __FTL_DEF(pwrite64) __FTL_DEF(read) __FTL_DEF(readahead) __FTL_DEF(readlinkat) __FTL_DEF(readv)
__FTL_DEF(recvfrom) __FTL_DEF(recvmsg) __FTL_DEF(renameat2) __FTL_DEF(rt_sigaction) __FTL_DEF(rt_sigpending)
__FTL_DEF(rt_sigprocmask) __FTL_DEF(rt_sigsuspend) __FTL_DEF(rt_sigtimedwait) __FTL_DEF(sched_get_priority_max)
__FTL_DEF(sched_get_priority_min) __FTL_DEF(sched_getaffinity) __FTL_DEF(sched_setaffinity)
__FTL_DEF(sched_yield) __FTL_DEF(sendmsg)
__FTL_DEF(sendto) __FTL_DEF(set_tid_address) __FTL_DEF(setitimer) __FTL_DEF(setpgid) __FTL_DEF(setpriority)
__FTL_DEF(setrlimit) __FTL_DEF(setsid) __FTL_DEF(setsockopt) __FTL_DEF(shutdown) __FTL_DEF(sigaltstack)
__FTL_DEF(socket) __FTL_DEF(socketpair) __FTL_DEF(statfs) __FTL_DEF(symlinkat) __FTL_DEF(sync) __FTL_DEF(tgkill)
__FTL_DEF(times) __FTL_DEF(truncate) __FTL_DEF(umask) __FTL_DEF(uname) __FTL_DEF(unlinkat) __FTL_DEF(utimensat)
__FTL_DEF(wait4) __FTL_DEF(write) __FTL_DEF(writev)
#define __FTL_STAT_MODE_WORD 6
#define __FTL_HOST_AUXV {{6, 4096}, {17, 100}}
#define __FTL_O_DIRECTORY 0200000
extern int __ftl_win_caught;

typedef unsigned short __ftl_u16;
void* __k32_AddVectoredExceptionHandler(unsigned first, long fn);
int __k32_CancelIoEx(void* h, void* o);
int __k32_CloseHandle(void* h);
int __k32_CreateDirectoryW(const __ftl_u16* p, void* sa);
void* __k32_CreateEventW(void* sa, int manual, int set, const __ftl_u16* name);
void* __k32_CreateFileMappingW(void* h, void* sa, unsigned prot, unsigned hi, unsigned lo, const __ftl_u16* name);
void* __k32_CreateFileW(const __ftl_u16* p, unsigned access, unsigned share, void* sa, unsigned how, unsigned flags, void* like);
int __k32_CreateHardLinkW(const __ftl_u16* p, const __ftl_u16* old, void* sa);
int __k32_CreatePipe(void** r, void** w, void* sa, unsigned size);
int __k32_CreateProcessW(const __ftl_u16* app, __ftl_u16* line, void* pa, void* ta, int inherit, unsigned flags, void* env,
                         const __ftl_u16* dir, void* si, void* pi);
_Bool __k32_CreateSymbolicLinkW(const __ftl_u16* p, const __ftl_u16* target, unsigned flags);
void* __k32_CreateThread(void* sa, unsigned long stack, long fn, void* arg, unsigned flags, unsigned* id);
void* __k32_CreateWaitableTimerExW(void* sa, const __ftl_u16* name, unsigned flags, unsigned access);
int __k32_DeleteFileW(const __ftl_u16* p);
void __k32_DeleteProcThreadAttributeList(void* l);
int __k32_DeviceIoControl(void* h, unsigned code, void* in, unsigned nin, void* out, unsigned nout, unsigned* got, void* o);
int __k32_DuplicateHandle(void* p, void* h, void* q, void** out, unsigned access, int inherit, unsigned opt);
void __k32_ExitProcess(unsigned code);
void __k32_ExitThread(unsigned code);
int __k32_FlushFileBuffers(void* h);
int __k32_FlushViewOfFile(const void* a, unsigned long n);
int __k32_FreeEnvironmentStringsW(__ftl_u16* e);
unsigned __k32_GetActiveProcessorCount(unsigned short group);
__ftl_u16* __k32_GetCommandLineW(void);
int __k32_GetComputerNameW(__ftl_u16* b, unsigned* n);
int __k32_GetConsoleMode(void* h, unsigned* m);
unsigned __k32_GetConsoleOutputCP(void);
int __k32_GetConsoleScreenBufferInfo(void* h, void* i);
unsigned __k32_GetCurrentDirectoryW(unsigned n, __ftl_u16* b);
void* __k32_GetCurrentProcess(void);
unsigned __k32_GetCurrentProcessId(void);
unsigned __k32_GetCurrentProcessorNumber(void);
void* __k32_GetCurrentThread(void);
int __k32_GetThreadGroupAffinity(void* h, void* a);
unsigned long __k32_SetThreadAffinityMask(void* h, unsigned long mask);
unsigned __k32_GetCurrentThreadId(void);
int __k32_GetDiskFreeSpaceExW(const __ftl_u16* p, unsigned long* avail, unsigned long* total, unsigned long* free);
__ftl_u16* __k32_GetEnvironmentStringsW(void);
int __k32_GetExitCodeProcess(void* h, unsigned* code);
unsigned __k32_GetFileAttributesW(const __ftl_u16* p);
int __k32_GetFileInformationByHandle(void* h, void* i);
int __k32_GetFileInformationByHandleEx(void* h, int what, void* b, unsigned n);
int __k32_GetFileSizeEx(void* h, long* n);
unsigned __k32_GetFileType(void* h);
unsigned __k32_GetFinalPathNameByHandleW(void* h, __ftl_u16* b, unsigned n, unsigned flags);
unsigned __k32_GetFullPathNameW(const __ftl_u16* p, unsigned n, __ftl_u16* b, __ftl_u16** file);
unsigned __k32_GetLastError(void);
unsigned __k32_GetModuleFileNameW(void* m, __ftl_u16* b, unsigned n);
int __k32_GetProcessTimes(void* p, long* create, long* exit, long* kernel, long* user);
void __k32_GetStartupInfoW(void* si);
void* __k32_GetStdHandle(unsigned which);
unsigned __k32_GetSystemDirectoryW(__ftl_u16* b, unsigned n);
void __k32_GetSystemTimePreciseAsFileTime(long* t);
unsigned __k32_GetTempPathW(unsigned n, __ftl_u16* b);
int __k32_GetThreadContext(void* t, void* c);
int __k32_GetThreadTimes(void* t, long* create, long* exit, long* kernel, long* user);
int __k32_GlobalMemoryStatusEx(void* m);
int __k32_InitializeProcThreadAttributeList(void* l, unsigned n, unsigned flags, unsigned long* size);
int __k32_K32GetProcessMemoryInfo(void* p, void* m, unsigned n);
int __k32_LockFileEx(void* h, unsigned flags, unsigned zero, unsigned lo, unsigned hi, void* o);
void* __k32_MapViewOfFile(void* m, unsigned access, unsigned hi, unsigned lo, unsigned long n);
int __k32_MoveFileExW(const __ftl_u16* p, const __ftl_u16* q, unsigned flags);
int __k32_MultiByteToWideChar(unsigned cp, unsigned flags, const char* s, int n, __ftl_u16* w, int wn);
void* __k32_OpenProcess(unsigned access, int inherit, unsigned id);
void* __k32_OpenThread(unsigned access, int inherit, unsigned id);
int __k32_PeekNamedPipe(void* h, void* b, unsigned n, unsigned* got, unsigned* avail, unsigned* left);
int __k32_QueryPerformanceCounter(long* c);
int __k32_QueryPerformanceFrequency(long* f);
int __k32_ReadConsoleW(void* h, void* b, unsigned n, unsigned* got, void* ctl);
int __k32_ReadFile(void* h, void* b, unsigned n, unsigned* got, void* o);
int __k32_RemoveDirectoryW(const __ftl_u16* p);
unsigned __k32_ResumeThread(void* t);
unsigned __k32_SearchPathW(const __ftl_u16* dirs, const __ftl_u16* name, const __ftl_u16* ext, unsigned n, __ftl_u16* b, __ftl_u16** file);
int __k32_SetConsoleCP(unsigned cp);
int __k32_SetConsoleCtrlHandler(long fn, int add);
int __k32_SetConsoleMode(void* h, unsigned m);
int __k32_SetConsoleOutputCP(unsigned cp);
int __k32_SetCurrentDirectoryW(const __ftl_u16* p);
int __k32_SetEvent(void* e);
int __k32_SetFileAttributesW(const __ftl_u16* p, unsigned a);
int __k32_SetFileInformationByHandle(void* h, int what, void* b, unsigned n);
int __k32_SetFilePointerEx(void* h, long off, long* to, unsigned how);
int __k32_SetFileTime(void* h, const long* create, const long* access, const long* write);
int __k32_SetNamedPipeHandleState(void* h, unsigned* mode, unsigned* a, unsigned* b);
int __k32_SetThreadContext(void* t, const void* c);
int __k32_SetThreadDescription(void* t, const __ftl_u16* name);
int __k32_SetThreadStackGuarantee(unsigned* n);
int __k32_SetWaitableTimer(void* h, const long* due, int period, long fn, void* arg, int resume);
void __k32_Sleep(unsigned ms);
unsigned __k32_SuspendThread(void* t);
int __k32_SwitchToThread(void);
int __k32_TerminateProcess(void* p, unsigned code);
unsigned __k32_TlsAlloc(void);
int __k32_TlsFree(unsigned i);
int __k32_TlsSetValue(unsigned i, void* v);
int __k32_UnlockFileEx(void* h, unsigned zero, unsigned lo, unsigned hi, void* o);
int __k32_UnmapViewOfFile(const void* a);
int __k32_UpdateProcThreadAttribute(void* l, unsigned flags, unsigned long what, void* v, unsigned long n, void* old, void* got);
void* __k32_VirtualAlloc(void* a, unsigned long n, unsigned type, unsigned prot);
int __k32_VirtualFree(void* a, unsigned long n, unsigned type);
int __k32_VirtualLock(void* a, unsigned long n);
int __k32_VirtualProtect(void* a, unsigned long n, unsigned prot, unsigned* old);
unsigned long __k32_VirtualQuery(const void* a, void* i, unsigned long n);
int __k32_VirtualUnlock(void* a, unsigned long n);
unsigned __k32_WaitForMultipleObjects(unsigned n, void* const* h, int all, unsigned ms);
unsigned __k32_WaitForSingleObject(void* h, unsigned ms);
int __k32_WideCharToMultiByte(unsigned cp, unsigned flags, const __ftl_u16* w, int wn, char* s, int n, const char* d, int* used);
int __k32_WriteFile(void* h, const void* b, unsigned n, unsigned* put, void* o);
int __nt_RtlGetVersion(void* v);
int __sync_WaitOnAddress(volatile void* a, void* v, unsigned long n, unsigned ms);
void __sync_WakeByAddressAll(void* a);
void __sync_WakeByAddressSingle(void* a);
_Bool __adv_SystemFunction036(void* b, unsigned n);
unsigned long __ws2_accept(unsigned long s, void* a, int* n);
int __ws2_bind(unsigned long s, const void* a, int n);
int __ws2_closesocket(unsigned long s);
int __ws2_connect(unsigned long s, const void* a, int n);
void __ws2_freeaddrinfo(void* l);
int __ws2_getaddrinfo(const char* node, const char* service, const void* hints, void* out);
int __ws2_getpeername(unsigned long s, void* a, int* n);
int __ws2_getsockname(unsigned long s, void* a, int* n);
int __ws2_getsockopt(unsigned long s, int level, int name, char* v, int* n);
int __ws2_ioctlsocket(unsigned long s, int cmd, unsigned* v);
int __ws2_listen(unsigned long s, int n);
int __ws2_recvfrom(unsigned long s, char* b, int n, int flags, void* a, int* an);
int __ws2_sendto(unsigned long s, const char* b, int n, int flags, const void* a, int an);
int __ws2_setsockopt(unsigned long s, int level, int name, const char* v, int n);
int __ws2_shutdown(unsigned long s, int how);
int __ws2_WSAGetLastError(void);
int __ws2_WSAIoctl(unsigned long s, unsigned code, void* in, unsigned nin, void* out, unsigned nout, unsigned* got, void* o, void* done);
int __ws2_WSAPoll(void* fds, unsigned n, int ms);
unsigned long __ws2_WSASocketW(int d, int t, int p, void* info, unsigned group, unsigned flags);
int __ws2_WSAStartup(unsigned short v, void* data);
struct __ftl_win_file_info { unsigned attr; unsigned create[2], access[2], write[2]; unsigned volume, size_hi, size_lo, links, index_hi, index_lo; };
struct __ftl_win_dir_entry {
  unsigned next, index; long create, access, write, change, size, allocated; unsigned attr, name_len, ea; char short_len;
  __ftl_u16 short_name[12]; long id; __ftl_u16 name[1];
};
struct __ftl_win_region { char *base, *allocation; unsigned alloc_prot; unsigned long size; unsigned state, prot, type; };
struct __ftl_win_startup {
  unsigned cb; void *reserved, *desktop, *title; unsigned x, y, w, h, cw, ch, fill, flags; __ftl_u16 show, reserved2_len;
  void* reserved2; void* std[3]; void* attributes;
};
struct __ftl_win_process { void *process, *thread; unsigned pid, tid; };
struct __ftl_win_overlapped { unsigned long internal, internal_high; long offset; void* event; };
struct __ftl_win_record { unsigned code, flags; void *next, *addr; unsigned n; unsigned long info[15]; };
struct __ftl_win_poll { unsigned long s; short events, revents; };
struct __ftl_win_addrinfo { int flags, family, socktype, protocol; unsigned long addrlen; char* canonname; unsigned char* addr; struct __ftl_win_addrinfo* next; };
struct __ftl_win_screen { short size[2], cursor[2]; __ftl_u16 attr; short window[4], max[2]; };
struct __ftl_win_date { unsigned short year, month, weekday, week, hour, minute, second, ms; };
struct __ftl_win_zone_info { int bias; __ftl_u16 std_name[32]; struct __ftl_win_date std; int std_bias; __ftl_u16 dst_name[32];
  struct __ftl_win_date dst; int dst_bias; __ftl_u16 key[128]; unsigned char fixed; };
unsigned __k32_GetDynamicTimeZoneInformation(void* z);
struct __ftl_win_memory { unsigned size, load; unsigned long total, avail, page_total, page_avail, virt, virt_avail, ext; };
struct __ftl_win_usage { unsigned size, faults; unsigned long peak, working, rest[6]; };
struct __ftl_win_version { unsigned size, major, minor, build, platform; __ftl_u16 pack[128]; };
#ifndef __FTL_TABLE
#define __FTL_TABLE const
#endif
static __FTL_TABLE unsigned short __ftl_win_errors[][2] = {{1, 38}, {2, 2}, {3, 2}, {4, 24}, {5, 13}, {6, 9}, {8, 12}, {11, 8},
  {14, 12}, {15, 2}, {17, 18}, {19, 30}, {21, 6}, {32, 16}, {33, 11}, {39, 28}, {50, 95}, {53, 2}, {67, 2}, {80, 17},
  {87, 22}, {109, 32}, {110, 6}, {112, 28}, {123, 2}, {126, 2}, {131, 22}, {145, 39}, {158, 22}, {161, 2}, {170, 16},
  {183, 17}, {193, 8}, {206, 36}, {216, 8}, {230, 32}, {231, 11}, {232, 32}, {233, 32}, {267, 20}, {487, 22}, {740, 13},
  {998, 14}, {1113, 84}, {1224, 16}, {1314, 1}, {1450, 12}, {1455, 12}, {1460, 110}, {1920, 40}, {1921, 40}, {4390, 22},
  {4392, 40}, {10004, 4}, {10009, 9}, {10013, 13}, {10014, 14}, {10022, 22}, {10024, 24}, {10035, 11}, {10036, 115},
  {10037, 114}, {10038, 88}, {10039, 89}, {10040, 90}, {10041, 91}, {10042, 92}, {10043, 93}, {10044, 94}, {10045, 95},
  {10046, 96}, {10047, 97}, {10048, 98}, {10049, 99}, {10050, 100}, {10051, 101}, {10052, 102}, {10053, 103}, {10054, 104},
  {10055, 105}, {10056, 106}, {10057, 107}, {10058, 32}, {10060, 110}, {10061, 111}, {10064, 112}, {10065, 113}};
static __FTL_TABLE unsigned short __ftl_win_so[][3] = {{1, 3, 0x1008}, {1, 4, 0x1007}, {1, 5, 0x10}, {1, 6, 0x20}, {1, 7, 0x1001},
  {1, 8, 0x1002}, {1, 9, 8}, {1, 10, 0x100}, {1, 13, 0x80}, {1, 20, 0x1006}, {1, 21, 0x1005}, {1, 30, 2}, {0, 1, 3}, {0, 2, 4},
  {0, 32, 9}, {0, 33, 10}, {0, 34, 11}, {41, 16, 4}, {41, 17, 9}, {41, 18, 10}, {41, 19, 11}, {41, 26, 27}, {6, 1, 1}, {6, 4, 3},
  {6, 5, 17}, {6, 6, 16}};
