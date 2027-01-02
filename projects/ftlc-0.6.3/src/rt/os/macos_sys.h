// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#define __builtin_syscall(...) __FTL_SYSCALL6(__VA_ARGS__, 0, 0, 0, 0, 0, 0)
#define __FTL_SYSCALL6(n, a, b, c, d, e, f, ...) \
  n((long)(a), (long)(b), (long)(c), (long)(d), (long)(e), (long)(f))
#define __FTL_DEF(n) long __FTL_NR_##n(long, long, long, long, long, long);
__FTL_DEF(accept) __FTL_DEF(accept4) __FTL_DEF(bind) __FTL_DEF(clock_getres) __FTL_DEF(clock_gettime)
__FTL_DEF(clock_nanosleep) __FTL_DEF(clone) __FTL_DEF(close_range) __FTL_DEF(connect) __FTL_DEF(dup3) __FTL_DEF(execve)
__FTL_DEF(exit) __FTL_DEF(exit_group) __FTL_DEF(faccessat) __FTL_DEF(faccessat2) __FTL_DEF(fadvise64)
__FTL_DEF(fallocate) __FTL_DEF(fchmodat) __FTL_DEF(fchownat) __FTL_DEF(fcntl) __FTL_DEF(fdatasync) __FTL_DEF(fstat)
__FTL_DEF(fstatfs) __FTL_DEF(futex) __FTL_DEF(getcwd) __FTL_DEF(getdents64) __FTL_DEF(getitimer) __FTL_DEF(getpeername)
__FTL_DEF(getpriority) __FTL_DEF(getrandom) __FTL_DEF(getrlimit) __FTL_DEF(getrusage) __FTL_DEF(getsockname)
__FTL_DEF(getsockopt) __FTL_DEF(gettid) __FTL_DEF(gettimeofday) __FTL_DEF(ioctl) __FTL_DEF(kill) __FTL_DEF(linkat)
__FTL_DEF(lseek) __FTL_DEF(madvise) __FTL_DEF(memfd_create) __FTL_DEF(mkdirat) __FTL_DEF(mknodat) __FTL_DEF(mmap)
__FTL_DEF(mremap) __FTL_DEF(msync) __FTL_DEF(newfstatat) __FTL_DEF(openat) __FTL_DEF(pipe2) __FTL_DEF(ppoll)
__FTL_DEF(pread64) __FTL_DEF(pselect6) __FTL_DEF(pwrite64) __FTL_DEF(read) __FTL_DEF(readahead) __FTL_DEF(readlinkat)
__FTL_DEF(recvfrom) __FTL_DEF(recvmsg) __FTL_DEF(renameat2) __FTL_DEF(rt_sigaction) __FTL_DEF(rt_sigpending)
__FTL_DEF(rt_sigprocmask) __FTL_DEF(rt_sigsuspend) __FTL_DEF(rt_sigtimedwait) __FTL_DEF(sched_get_priority_max)
__FTL_DEF(sched_get_priority_min) __FTL_DEF(sched_getaffinity) __FTL_DEF(sendmsg) __FTL_DEF(sendto)
__FTL_DEF(set_tid_address) __FTL_DEF(setitimer) __FTL_DEF(setpriority) __FTL_DEF(setresgid) __FTL_DEF(setresuid)
__FTL_DEF(setrlimit) __FTL_DEF(setsockopt) __FTL_DEF(sigaltstack) __FTL_DEF(socket) __FTL_DEF(socketpair)
__FTL_DEF(statfs) __FTL_DEF(symlinkat) __FTL_DEF(sync) __FTL_DEF(tgkill) __FTL_DEF(times) __FTL_DEF(umask)
__FTL_DEF(uname) __FTL_DEF(unlinkat) __FTL_DEF(utimensat) __FTL_DEF(wait4) __FTL_DEF(write)
#define __FTL_STAT_MODE_WORD 4
#define __FTL_HOST_AUXV {{6, 16384}, {16, 0x3993f7fb}, {17, 100}}
#define __FTL_O_DIRECTORY 040000
long __ftl_mac_tty(long fd);
#define __FTL_TTY_CHECK(fd, buf) __ftl_mac_tty(fd)

long __ftl_mac_ret(long r);
#define __FTL_SAME0(R, n) \
  R __darwin_##n(void); long __FTL_NR_##n(long, long, long, long, long, long) { return __ftl_mac_ret(__darwin_##n()); }
#define __FTL_SAME1(R, n, A) \
  R __darwin_##n(A); long __FTL_NR_##n(long a, long, long, long, long, long) { return __ftl_mac_ret(__darwin_##n((A)a)); }
#define __FTL_SAME2(R, n, A, B) \
  R __darwin_##n(A, B); \
  long __FTL_NR_##n(long a, long b, long, long, long, long) { return __ftl_mac_ret(__darwin_##n((A)a, (B)b)); }
#define __FTL_SAME3(R, n, A, B, C) \
  R __darwin_##n(A, B, C); \
  long __FTL_NR_##n(long a, long b, long c, long, long, long) { return __ftl_mac_ret(__darwin_##n((A)a, (B)b, (C)c)); }
__FTL_SAME0(int, getpid) __FTL_SAME0(int, getppid) __FTL_SAME0(unsigned, getuid) __FTL_SAME0(unsigned, geteuid)
__FTL_SAME0(unsigned, getgid) __FTL_SAME0(unsigned, getegid) __FTL_SAME0(int, setsid) __FTL_SAME0(int, sched_yield)
__FTL_SAME1(int, close, int) __FTL_SAME1(int, chdir, const char*) __FTL_SAME1(int, chroot, const char*)
__FTL_SAME1(int, fchdir, int) __FTL_SAME1(int, fsync, int) __FTL_SAME1(int, dup, int)
__FTL_SAME1(int, setuid, unsigned) __FTL_SAME1(int, setgid, unsigned) __FTL_SAME1(int, getpgid, int)
__FTL_SAME1(int, getsid, int) __FTL_SAME2(int, ftruncate, int, long) __FTL_SAME2(int, truncate, const char*, long)
__FTL_SAME2(int, munmap, void*, unsigned long) __FTL_SAME2(int, mlock, const void*, unsigned long)
__FTL_SAME2(int, munlock, const void*, unsigned long) __FTL_SAME2(int, nanosleep, const void*, void*)
__FTL_SAME2(int, flock, int, int) __FTL_SAME2(int, listen, int, int) __FTL_SAME2(int, shutdown, int, int)
__FTL_SAME2(int, setpgid, int, int) __FTL_SAME2(int, getgroups, int, unsigned*)
__FTL_SAME2(int, setgroups, int, const unsigned*) __FTL_SAME2(int, setreuid, unsigned, unsigned)
__FTL_SAME2(int, setregid, unsigned, unsigned) __FTL_SAME2(int, fchmod, int, unsigned short)
__FTL_SAME2(int, sethostname, const char*, int) __FTL_SAME2(int, setdomainname, const char*, int)
__FTL_SAME3(int, mprotect, void*, unsigned long, int) __FTL_SAME3(long, readv, int, const void*, int)
__FTL_SAME3(long, writev, int, const void*, int) __FTL_SAME3(int, fchown, int, unsigned, unsigned)
int* __darwin___error(void); long __darwin___getdirentries64(int, void*, unsigned long, long*);
int __darwin___ulock_wait(unsigned, volatile void*, unsigned long, unsigned);
int __darwin___ulock_wake(unsigned, volatile void*, unsigned long); void __darwin__exit(int);
int __darwin__NSGetExecutablePath(char*, unsigned*); int __darwin_accept(int, void*, unsigned*);
void __darwin_arc4random_buf(void*, unsigned long); int __darwin_bind(int, const void*, unsigned);
int __darwin_clock_getres(int, void*); int __darwin_clock_gettime(int, void*);
int __darwin_connect(int, const void*, unsigned); int __darwin_dup2(int, int);
int __darwin_execve(const char*, char* const*, char* const*); int __darwin_faccessat(int, const char*, int, int);
int __darwin_fchmodat(int, const char*, unsigned short, int);
int __darwin_fchownat(int, const char*, unsigned, unsigned, int);
int __darwin_fcntl(int, int, long, long, long, long, long, long, long); int __darwin_fork(void);
int __darwin_fstat(int, void*); int __darwin_fstatat(int, const char*, void*, int); int __darwin_fstatfs(int, void*);
int __darwin_futimens(int, const void*); char* __darwin_getcwd(char*, unsigned long);
int __darwin_getaddrinfo(const char*, const char*, const void*, void*); void __darwin_freeaddrinfo(void*);
void* __darwin_getgrgid(unsigned); void* __darwin_getgrnam(const char*); int __darwin_getitimer(int, void*);
int __darwin_getloadavg(double*, int); int __darwin_getpeername(int, void*, unsigned*);
int __darwin_getpriority(int, unsigned); void* __darwin_getpwnam(const char*); void* __darwin_getpwuid(unsigned);
int __darwin_getrlimit(int, void*); int __darwin_getrusage(int, void*);
int __darwin_getsockname(int, void*, unsigned*); int __darwin_getsockopt(int, int, int, void*, unsigned*);
unsigned __darwin_if_nametoindex(const char*); char* __darwin_if_indextoname(unsigned, char*);
int __darwin_ioctl(int, unsigned long, long, long, long, long, long, long, long); int __darwin_isatty(int);
int __darwin_kill(int, int);
int __darwin_linkat(int, const char*, int, const char*, int); long __darwin_lseek(int, long, int);
unsigned long __darwin_mach_absolute_time(void); int __darwin_mach_timebase_info(void*);
int __darwin_madvise(void*, unsigned long, int); int __darwin_mkdirat(int, const char*, unsigned short);
int __darwin_mkfifo(const char*, unsigned short); long __darwin_mmap(void*, unsigned long, int, int, int, long);
int __darwin_msync(void*, unsigned long, int);
int __darwin_openat(int, const char*, int, long, long, long, long, long, long); int __darwin_pipe(int*);
int __darwin_poll(void*, unsigned, int); long __darwin_pread(int, void*, unsigned long, long);
int __darwin_pselect(int, void*, void*, void*, const void*, const void*); int __darwin_pthread_attr_destroy(long*);
int __darwin_pthread_attr_init(long*); int __darwin_pthread_attr_setdetachstate(long*, int);
int __darwin_pthread_attr_setstacksize(long*, unsigned long);
int __darwin_pthread_create(long*, const long*, long, void*); _Noreturn void __darwin_pthread_exit(void*);
long __darwin_pthread_from_mach_thread_np(unsigned); unsigned long __darwin_pthread_get_stacksize_np(long);
void* __darwin_pthread_get_stackaddr_np(long); int __darwin_pthread_getname_np(long, char*, unsigned long);
int __darwin_pthread_key_create(unsigned long*, void*); int __darwin_pthread_kill(long, int);
int __darwin_backtrace(void**, int); char** __darwin_backtrace_symbols(void* const*, int); void __darwin_free(void*);
unsigned __darwin_pthread_mach_thread_np(long); int __darwin_pthread_main_np(void);
int __darwin_pthread_threadid_np(long, unsigned long*); int __darwin_kqueue(void);
int __darwin_pthread_set_qos_class_self_np(unsigned, int); int __darwin_sysctl(int*, unsigned, void*, unsigned long*, void*, unsigned long);
int __darwin_fsctl(const char*, unsigned long, void*, unsigned); int __darwin_gethostuuid(unsigned char*, const void*);
int __darwin_kevent(int, const void*, int, void*, int, const void*);
long __darwin_pthread_main_thread_np(void); long __darwin_pthread_self(void);
int __darwin_pthread_setname_np(const char*); int __darwin_pthread_setspecific(unsigned long, const void*);
int __darwin_pthread_sigmask(int, const unsigned*, unsigned*);
long __darwin_pwrite(int, const void*, unsigned long, long); long __darwin_read(int, void*, unsigned long);
long __darwin_readlinkat(int, const char*, char*, unsigned long); char* __darwin_realpath(const char*, char*);
long __darwin_recvfrom(int, void*, unsigned long, int, void*, unsigned*); long __darwin_recvmsg(int, void*, int);
int __darwin_renameatx_np(int, const char*, int, const char*, unsigned); int __darwin_sched_get_priority_max(int);
int __darwin_sched_get_priority_min(int); long __darwin_sendmsg(int, const void*, int);
long __darwin_sendto(int, const void*, unsigned long, int, const void*, unsigned); int __darwin_setegid(unsigned);
int __darwin_seteuid(unsigned); int __darwin_setitimer(int, const void*, void*);
int __darwin_setpriority(int, unsigned, int); int __darwin_setrlimit(int, const void*);
int __darwin_setsockopt(int, int, int, const void*, unsigned); int __darwin_sigaction(int, const void*, void*);
int __darwin_sigaltstack(const void*, void*); int __darwin_sigpending(unsigned*);
int __darwin_sigsuspend(const unsigned*); int __darwin_sigwait(const unsigned*, int*);
int __darwin_socket(int, int, int); int __darwin_socketpair(int, int, int, int*);
int __darwin_statfs(const char*, void*); int __darwin_symlinkat(const char*, int, const char*);
void __darwin_sync(void); long __darwin_sysconf(int);
int __darwin_sysctlbyname(const char*, void*, unsigned long*, void*, unsigned long); int __darwin_tcdrain(int);
int __darwin_tcflow(int, int); int __darwin_tcflush(int, int); int __darwin_tcgetattr(int, void*);
int __darwin_tcgetsid(int); int __darwin_tcsendbreak(int, int); int __darwin_tcsetattr(int, int, const void*);
unsigned long __darwin_times(void*); int __darwin_ttyname_r(int, char*, unsigned long);
unsigned short __darwin_umask(unsigned short); int __darwin_uname(void*); int __darwin_unlinkat(int, const char*, int);
int __darwin_utimensat(int, const char*, const void*, int); int __darwin_wait4(int, int*, int, void*);
long __darwin_write(int, const void*, unsigned long);
struct __ftl_mac_stat {
  int dev; unsigned short mode, nlink; unsigned long ino; unsigned uid, gid; int rdev, pad;
  long atim[2], mtim[2], ctim[2], birth[2]; long size, blocks; int blksize; unsigned flags, gen; int spare; long spares[2];
};
struct __ftl_mac_termios { unsigned long iflag, oflag, cflag, lflag; unsigned char cc[20]; unsigned long ispeed, ospeed; };
struct __ftl_mac_msghdr { void* name; unsigned namelen; void* iov; int iovlen; void* control; unsigned controllen; int flags; };
struct __ftl_mac_statfs { unsigned bsize; int iosize; unsigned long blocks, bfree, bavail, files, ffree; int fsid[2]; unsigned owner,
  type, flags, sub; char fstype[16], on[1024], from[1024]; unsigned ext, reserved[7]; };
struct __ftl_mac_addrinfo { int flags, family, socktype, protocol; unsigned addrlen; char* canonname; unsigned char* addr; struct __ftl_mac_addrinfo* next; };
struct __ftl_mac_flock { long start, len; int pid; short type, whence; };
struct __ftl_mac_sigaction { unsigned long h; unsigned mask; int flags; };
struct __ftl_mac_siginfo { int signo, err, code, pid; unsigned uid; int status; void* addr; void* value; long band; };
struct __ftl_mac_stack { void* sp; unsigned long size; int flags; };
struct __ftl_mac_passwd { const char *name, *passwd; unsigned uid, gid; long change; const char *class_, *gecos, *dir, *shell; };
struct __ftl_mac_group { const char *name, *passwd; unsigned gid; const char** mem; };
struct __ftl_mac_bit { unsigned linux_, darwin; };
static const unsigned char __ftl_mac_errnos[108] = {
  0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 35, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27, 28, 29, 30, 31,
  32, 33, 34, 11, 115, 114, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100, 101, 102, 103, 104, 105, 106, 107, 108,
  109, 110, 111, 40, 36, 112, 113, 39, 11, 87, 122, 116, 66, 71, 71, 71, 71, 71, 37, 38, 22, 13, 13, 5, 5, 75, 8, 8, 80,
  8, 125, 43, 42, 84, 61, 74, 72, 61, 67, 63, 60, 71, 62, 95, 22, 131, 130, 105, 1};
static const unsigned char __ftl_mac_sigs[32] = {0, 1, 2, 3, 4, 5, 6, 10, 8, 9, 30, 11, 31, 13, 14, 15, 7, 20, 19, 17,
  18, 21, 22, 16, 24, 25, 26, 27, 28, 23, 29, 12};
static const struct __ftl_mac_bit __ftl_mac_oflags[] = {{1, 1}, {2, 2}, {0100, 0x200}, {0200, 0x800}, {0400, 0x20000},
  {01000, 0x400}, {02000, 8}, {04000, 4}, {04000000, 0x80}, {010000, 0x400000}, {020000, 0x40}, {040000, 0x100000},
  {0100000, 0x100}, {02000000, 0x1000000}, {010000000, 0x8000}, {0, 0}};
static const struct __ftl_mac_bit __ftl_mac_saflags[] = {{1, 8}, {2, 0x20}, {4, 0x40}, {0x08000000, 1}, {0x10000000, 2},
  {0x40000000, 0x10}, {0x80000000, 4}, {0, 0}};
static const struct __ftl_mac_bit __ftl_mac_msgs[] = {{1, 1}, {2, 2}, {4, 4}, {8, 0x20}, {0x20, 0x10}, {0x40, 0x80},
  {0x80, 8}, {0x100, 0x40}, {0x4000, 0x80000}, {0, 0}};
static const struct __ftl_mac_bit __ftl_mac_iflags[] = {{1, 1}, {2, 2}, {4, 4}, {8, 8}, {0x10, 0x10}, {0x20, 0x20},
  {0x40, 0x40}, {0x80, 0x80}, {0x100, 0x100}, {0x400, 0x200}, {0x800, 0x800}, {0x1000, 0x400}, {0x2000, 0x2000},
  {0x4000, 0x4000}, {0, 0}};
static const struct __ftl_mac_bit __ftl_mac_outflags[] = {{1, 1}, {4, 2}, {8, 0x10}, {0x10, 0x20}, {0x20, 0x40}, {0, 0}};
static const struct __ftl_mac_bit __ftl_mac_cflags[] = {{0x10, 0x100}, {0x20, 0x200}, {0x40, 0x400}, {0x80, 0x800},
  {0x100, 0x1000}, {0x200, 0x2000}, {0x400, 0x4000}, {0x800, 0x8000}, {0x80000000, 0x30000}, {0, 0}};
static const struct __ftl_mac_bit __ftl_mac_lflags[] = {{1, 0x80}, {2, 0x100}, {8, 8}, {0x10, 2}, {0x20, 4}, {0x40, 0x10},
  {0x80, 0x80000000}, {0x100, 0x400000}, {0x200, 0x40}, {0x400, 0x20}, {0x800, 1}, {0x1000, 0x800000},
  {0x4000, 0x20000000}, {0x8000, 0x400}, {0, 0}};
static const signed char __ftl_mac_cc[17] = {8, 9, 3, 5, 0, 17, 16, -1, 12, 13, 10, 1, 6, 15, 4, 14, 2};
static const unsigned __ftl_mac_speeds[][2] = {{0, 0}, {1, 50}, {2, 75}, {3, 110}, {4, 134}, {5, 150}, {6, 200}, {7, 300},
  {8, 600}, {9, 1200}, {10, 1800}, {11, 2400}, {12, 4800}, {13, 9600}, {14, 19200}, {15, 38400}, {010001, 57600},
  {010002, 115200}, {010003, 230400}};
static const signed char __ftl_mac_clocks[8] = {0, 6, 12, 16, 4, 0, 6, 6};
static const signed char __ftl_mac_limits[10] = {0, 1, 2, 3, 4, 5, 7, 8, 6, 5};
static const short __ftl_mac_so[][2] = {{1, 1}, {2, 4}, {3, 0x1008}, {4, 0x1007}, {5, 0x10}, {6, 0x20}, {7, 0x1001},
  {8, 0x1002}, {9, 8}, {10, 0x100}, {13, 0x1080}, {15, 0x200}, {18, 0x1004}, {19, 0x1003}, {20, 0x1006}, {21, 0x1005},
  {30, 2}, {0x1022, 0x1022}, {-1, -1}};
static const short __ftl_mac_ip[][2] = {{1, 3}, {2, 4}, {8, 26}, {13, 27}, {32, 9}, {33, 10}, {34, 11}, {35, 12}, {36, 13},
  {37, 73}, {38, 72}, {39, 70}, {40, 71}, {42, 80}, {43, 84}, {44, 85}, {45, 81}, {46, 82}, {47, 83}, {-1, -1}};
static const short __ftl_mac_ip6[][2] = {{16, 4}, {17, 9}, {18, 10}, {19, 11}, {20, 12}, {21, 13}, {26, 27},
  {42, 80}, {43, 84}, {44, 85}, {45, 81}, {46, 82}, {47, 83}, {67, 36}, {-1, -1}};
static const short __ftl_mac_tcp[][2] = {{1, 1}, {2, 2}, {3, 4}, {4, 0x10}, {5, 0x101}, {6, 0x102}, {23, 0x105}, {25, 0x201}, {-1, -1}};
