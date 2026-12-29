"""Mach-O imports that can enter the Darwin platform through libSystem.

An installed symbol alone does not authorize a dependency. Use exact object
names, including the Mach-O underscore. Keep the platform and the freestanding
C function inventories separate even when Linux implements an OS entry itself.
"""

DARWIN_SYSTEM_ABI = frozenset("""
___error __tlv_bootstrap __exit _environ _atexit _exit _abort
__NSGetArgc __NSGetArgv
__setjmp __longjmp _sigsetjmp _siglongjmp
_dlclose _dlerror _dlopen _dlsym _dladdr
_host_statistics64 _mach_host_self _mach_port_deallocate _mach_task_self_
_mach_absolute_time _mach_timebase_info _task_info _proc_pidinfo
_madvise _mmap _mprotect _msync _munmap _getpagesize
_clock_getres _clock_gettime _clock_settime _gettimeofday _nanosleep
_alarm _getitimer _pause _setitimer _times _arc4random_buf _getentropy
_access _chdir _chflags _chmod _chown _chroot _close _closedir _dup _dup2
_faccessat _fchdir _fchmod _fchmodat _fchown _fchownat _fcntl _fcopyfile
_fdopendir _flock _fpathconf _fstat _fstatat _fstatvfs _fsync _ftruncate
_futimens _getcwd _ioctl _isatty _lchflags _lchmod _link _linkat _lockf
_lseek _lstat _mkdir _mkdirat _mkfifoat _mknodat _open _openat _opendir
_pathconf _pipe _pread _preadv _pwrite _pwritev _read _readdir _readlink
_readlinkat _readv _rename _renameat _rewinddir _rmdir _stat _statvfs
_symlink _symlinkat _sync _truncate _umask _unlink _unlinkat _utimensat
_write _writev _grantpt _login_tty _posix_openpt _ptsname_r _tcdrain
_tcflow _tcflush _tcgetattr _tcsendbreak _tcsetattr _ttyname_r _unlockpt
_accept _bind _connect _getaddrinfo _freeaddrinfo _gai_strerror
_gethostbyaddr _gethostbyname _gethostname _getnameinfo _getpeername
_getsockname _getsockopt _kevent _kqueue _listen _poll _recv _recvfrom
_recvmsg _select _send _sendfile _sendmsg _sendto _sethostname _setsockopt
_shutdown _socket _socketpair
_utimes _getpwuid _getgrent _getgrgid_r _getgrnam_r _getpwent _getpwnam_r _getpwuid_r
_endgrent _endpwent _setgrent _setpwent
_confstr _execve _fork _getegid _geteuid _getgid _getgrouplist _getgroups
_getloadavg _getlogin_r _getpgid _getpgrp _getpid _getppid _getpriority
_getrlimit _getrusage _getsid _getuid _initgroups _kill _nice _setegid
_seteuid _setgid _setgroups _setpgid _setpriority _setregid _setreuid
_setrlimit _setsid _setuid _sigaction _sigaltstack _sigemptyset
_siginterrupt _signal _sigpending _sigprocmask _sigsuspend _sigwait _sysconf
_sysctlbyname _system _uname _wait4 _waitid _waitpid
_posix_spawn _posix_spawn_file_actions_addchdir_np
_posix_spawn_file_actions_addclose _posix_spawn_file_actions_adddup2
_posix_spawn_file_actions_addopen _posix_spawn_file_actions_destroy
_posix_spawn_file_actions_init _posix_spawnattr_destroy _posix_spawnattr_init
_posix_spawnattr_setflags _posix_spawnattr_setpgroup
_pthread_attr_destroy _pthread_attr_init _pthread_attr_setstacksize
_pthread_cond_broadcast _pthread_cond_destroy _pthread_cond_init
_pthread_cond_signal _pthread_cond_timedwait _pthread_cond_wait _pthread_create
_pthread_detach _pthread_join _pthread_kill _pthread_mutex_destroy
_pthread_mutex_init _pthread_mutex_lock _pthread_mutex_trylock
_pthread_mutex_unlock _pthread_self _pthread_setname_np _pthread_sigmask
_pthread_threadid_np _sched_get_priority_max _sched_get_priority_min _sched_yield
""".split())

# Only the standard library provider uses macOS's installed locale database
# and its accompanying multibyte encodings and collation weights. A native
# extension cannot borrow these C functions as a generic libc provider.
DARWIN_LOCALE_ABI = frozenset("""
_localeconv _strcoll _mbrlen _mbrtowc _mbstowcs _nl_langinfo _setlocale _wcscoll _wcsxfrm
""".split())
