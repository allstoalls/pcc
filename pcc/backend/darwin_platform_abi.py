"""Mach-O imports that can enter the Darwin platform through libSystem.

An installed symbol alone does not authorize a dependency. Use exact object
names, including the Mach-O underscore. Keep the platform and the freestanding
C function inventories separate even when Linux implements an OS entry itself.
"""

# C11's complex functions. The runtime on Darwin has no implementation of its
# own, so a C program takes them from the system, as it does the environment
# of floating point below.
_COMPLEX = """
cabs cacos cacosh carg casin casinh catan catanh ccos ccosh cexp cimag clog conj
cpow cproj creal csin csinh csqrt ctan ctanh
""".split()

DARWIN_SYSTEM_ABI = frozenset("""
___error ___stack_chk_fail ___stack_chk_guard __tlv_bootstrap __tlv_atexit
_backtrace _backtrace_symbols _backtrace_symbols_fd
_newlocale _duplocale _freelocale _uselocale _strtod_l _strtof_l _strtold_l
__Exit __exit _environ _atexit _exit _abort
__NSGetArgc __NSGetArgv __NSGetEnviron __NSGetProgname __NSGetExecutablePath
__dyld_image_count __dyld_get_image_header __dyld_get_image_name __dyld_get_image_vmaddr_slide
_setjmp _longjmp _sigsetjmp _siglongjmp
_dlclose _dlerror _dlopen _dlsym _dladdr
_host_statistics64 _mach_host_self _mach_port_deallocate _mach_task_self_
_host_statistics _host_processor_info _vm_deallocate
_mach_approximate_time _mach_continuous_time _mach_continuous_approximate_time _mach_wait_until
_mach_absolute_time _mach_timebase_info _malloc_zone_statistics _task_info _proc_pidinfo
_semaphore_create _semaphore_destroy _semaphore_signal _semaphore_signal_all
_semaphore_wait _semaphore_wait_signal _semaphore_timedwait _semaphore_timedwait_signal
_sem_close _sem_destroy _sem_getvalue _sem_init _sem_open _sem_post _sem_trywait _sem_unlink _sem_wait
__FE_DFL_ENV _feclearexcept _fegetenv _fegetexceptflag _fegetround
_feholdexcept _feraiseexcept _fesetenv _fesetexceptflag _fesetround
_fetestexcept _feupdateenv
_madvise _mmap _mprotect _msync _munmap _getpagesize
_clock_getres _clock_gettime _clock_settime _gettimeofday _nanosleep
_alarm _getitimer _pause _setitimer _times _arc4random_buf _getentropy
_access _chdir _chflags _chmod _chown _chroot _close _close$NOCANCEL _closedir _dup _dup2
_faccessat _fchdir _fchmod _fchmodat _fchown _fchownat _fcntl _fcopyfile
_fdopendir _dirfd _flock _fpathconf _fstat _fstatat _fstatvfs _fsync _ftruncate
_statfs _fstatfs _getfsstat _getmntinfo _futimens _lchown _lutimes _getcwd _ioctl _isatty _lchflags _lchmod _link _linkat _lockf
_lseek _lstat _mkdir _mkdirat _mkfifoat _mknodat _open _openat _opendir
_pathconf _pipe _pread _preadv _pwrite _pwritev _read _readdir _readlink
_readlinkat _readv _rename _renameat _rewinddir _rmdir _stat _statvfs
_symlink _symlinkat _sync _truncate _umask _unlink _unlinkat _utimensat
_write _writev _grantpt _login_tty _posix_openpt _ptsname_r _tcdrain
_cfgetispeed _cfgetospeed _cfmakeraw _cfsetispeed _cfsetospeed
_tcflow _tcflush _tcgetattr _tcsendbreak _tcsetattr _ttyname_r _unlockpt
_accept _bind _connect _getaddrinfo _freeaddrinfo _gai_strerror
_gethostbyaddr _gethostbyname _gethostname _getnameinfo _getpeername
_getprotobyname _getservbyname _getservbyport _hstrerror
_if_freenameindex _if_indextoname _if_nameindex _if_nametoindex
_getifaddrs _freeifaddrs _h_errno
_getsockname _getsockopt _kevent _kqueue _listen _poll _recv _recvfrom
_recvmsg _select _pselect _send _sendfile _sendmsg _sendto _sethostname _setsockopt
_shutdown _socket _socketpair
_closelog _openlog _setlogmask _syslog _uuid_generate_time
_utimes _futimes _settimeofday _creat _mkfifo _mlock _munlock _syscall _getpwuid _getgrent _getgrgid_r _getgrnam_r _getpwent _getpwnam_r _getpwuid_r
_endgrent _endpwent _setgrent _setpwent
_confstr _execv _execve _execvp _fork _getegid _geteuid _getgid _getgrouplist _getgroups
_getloadavg _getlogin_r _getpgid _getpgrp _getpid _getppid _getpriority
_getrlimit _getrusage _raise _getsid _getuid _initgroups _kill _nice _setegid
_seteuid _setgid _setgroups _setpgid _setpriority _setregid _setreuid
_setrlimit _setsid _setuid _sigaction _sigaddset _sigaltstack _sigdelset
_sigemptyset _sigfillset _sigismember
_siginterrupt _signal _sigpending _sigprocmask _sigsuspend _sigwait _sysconf
_sysctl _sysctlbyname _system _uname _wait _wait4 _waitid _waitpid
_posix_spawn _posix_spawn_file_actions_addchdir_np
_posix_spawn_file_actions_addclose _posix_spawn_file_actions_adddup2
_posix_spawn_file_actions_addopen _posix_spawn_file_actions_destroy
_posix_spawn_file_actions_init _posix_spawnattr_destroy _posix_spawnattr_init
_posix_spawnattr_setflags _posix_spawnattr_setpgroup
_pthread_atfork _pthread_attr_destroy _pthread_attr_init _pthread_attr_setdetachstate _pthread_attr_setstacksize
_pthread_cancel _pthread_cond_broadcast _pthread_cond_destroy _pthread_cond_init
_pthread_cond_signal _pthread_cond_timedwait _pthread_cond_timedwait_relative_np
_pthread_cond_wait _pthread_create
_pthread_detach _pthread_equal _pthread_get_stackaddr_np _pthread_get_stacksize_np _pthread_getschedparam _pthread_getspecific _pthread_join _pthread_key_create
_pthread_key_delete _pthread_kill _pthread_mutex_destroy
_pthread_mutex_init _pthread_mutex_lock _pthread_mutex_trylock
_pthread_mutex_unlock _pthread_mutexattr_destroy _pthread_mutexattr_init
_pthread_mutexattr_settype _pthread_once _pthread_rwlock_destroy
_pthread_rwlock_init _pthread_rwlock_rdlock _pthread_rwlock_tryrdlock
_pthread_rwlock_trywrlock _pthread_rwlock_unlock _pthread_rwlock_wrlock
_pthread_self _pthread_setname_np _pthread_setspecific _pthread_sigmask
_pthread_threadid_np _sched_get_priority_max _sched_get_priority_min _sched_yield
""".split() + ["_" + name + kind for name in _COMPLEX for kind in ("", "f", "l")])
