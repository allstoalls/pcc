// Calls of macOS's system library. In place of trampolines in assembler, callfunction calls the code directly.

package runtime

import (
	"internal/abi"
	"internal/runtime/atomic"
	"unsafe"
)

//go:cgo_import_dynamic libc_pthread_create pthread_create "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_pthread_self pthread_self "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_pthread_mutex_lock pthread_mutex_lock "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_pthread_mutex_unlock pthread_mutex_unlock "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_pthread_cond_wait pthread_cond_wait "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_pthread_cond_signal pthread_cond_signal "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_pthread_kill pthread_kill "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_exit _exit "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_raise raise "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_open open "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_close close "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_read read "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_write write "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_pipe pipe "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_mmap mmap "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_munmap munmap "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_mprotect mprotect "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_madvise madvise "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_error __error "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_nanosleep nanosleep "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_clock_gettime clock_gettime "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_mach_absolute_time mach_absolute_time "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_sigaction sigaction "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_pthread_sigmask pthread_sigmask "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_sigaltstack sigaltstack "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_getpid getpid "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_kill kill "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_sysctl sysctl "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_sysctlbyname sysctlbyname "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_fcntl fcntl "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_kqueue kqueue "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_kevent kevent "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_arc4random_buf arc4random_buf "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_mach_timebase_info mach_timebase_info "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_getuid getuid "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_geteuid geteuid "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_getgid getgid "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_getegid getegid "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_setitimer setitimer "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_mach_task_self_ mach_task_self_ "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_mach_vm_region mach_vm_region "/usr/lib/libSystem.B.dylib"
//go:cgo_import_dynamic libc_proc_regionfilename proc_regionfilename "/usr/lib/libSystem.B.dylib"

func libc_pthread_create_trampoline()
func libc_pthread_self_trampoline()
func libc_pthread_mutex_lock_trampoline()
func libc_pthread_mutex_unlock_trampoline()
func libc_pthread_cond_wait_trampoline()
func libc_pthread_cond_signal_trampoline()
func libc_pthread_kill_trampoline()
func libc_exit_trampoline()
func libc_raise_trampoline()
func libc_open_trampoline()
func libc_close_trampoline()
func libc_read_trampoline()
func libc_write_trampoline()
func libc_pipe_trampoline()
func libc_mmap_trampoline()
func libc_munmap_trampoline()
func libc_mprotect_trampoline()
func libc_madvise_trampoline()
func libc_error_trampoline()
func libc_nanosleep_trampoline()
func libc_clock_gettime_trampoline()
func libc_mach_absolute_time_trampoline()
func libc_mach_timebase_info_trampoline()
func libc_getuid_trampoline()
func libc_geteuid_trampoline()
func libc_getgid_trampoline()
func libc_getegid_trampoline()
func libc_setitimer_trampoline()
func libc_mach_task_self__trampoline()
func libc_mach_vm_region_trampoline()
func libc_proc_regionfilename_trampoline()
func libc_sigaction_trampoline()
func libc_pthread_sigmask_trampoline()
func libc_sigaltstack_trampoline()
func libc_getpid_trampoline()
func libc_kill_trampoline()
func libc_sysctl_trampoline()
func libc_sysctlbyname_trampoline()
func libc_fcntl_trampoline()
func libc_kqueue_trampoline()
func libc_kevent_trampoline()
func libc_arc4random_buf_trampoline()

// callfunction calls code of C with up to nine numbers. The last argument takes the place of the first one on the
// stack, where a function with "..." looks for it. Written by the compiler.
func callfunction(code, a, b, c, d, e, f, g, h, i, variadic uintptr) uintptr

func callc(code, a, b, c, d, e, f uintptr) uintptr {
	return callfunction(code, a, b, c, d, e, f, 0, 0, 0, 0)
}

func callcvariadic(code, a, b, c uintptr) uintptr {
	return callfunction(code, a, b, c, 0, 0, 0, 0, 0, 0, c)
}

func lasterror() uintptr {
	return uintptr(*(*int32)(unsafe.Pointer(callc(abi.FuncPCABI0(libc_error_trampoline), 0, 0, 0, 0, 0, 0))))
}

// argument finds a number without the address of a variable, which would be one in the heap.
func argument(args []uintptr, n int) uintptr {
	if n < len(args) {
		return args[n]
	}
	return 0
}

// A system call that does not wait, or whose program has other reasons to do nothing else meanwhile. This can run while
// another thread has the program, so it must not allocate.
func syscall_rawsyscalln(fn uintptr, args ...uintptr) (r1, r2, err uintptr) {
	last := 8
	switch len(args) {
	case 3:
		last = 2
	case 4, 6:
		last = 3
	}
	r1 = callfunction(fn, argument(args, 0), argument(args, 1), argument(args, 2), argument(args, 3), argument(args, 4),
		argument(args, 5), argument(args, 6), argument(args, 7), argument(args, 8), argument(args, last))
	return r1, 0, lasterror()
}

//go:linkname syscall_rawsyscalln syscall.rawsyscalln

func mmap(addr unsafe.Pointer, n uintptr, prot, flags, fd int32, off uint32) (unsafe.Pointer, int) {
	p := callc(abi.FuncPCABI0(libc_mmap_trampoline), uintptr(addr), n, uintptr(prot), uintptr(flags), uintptr(fd), uintptr(off))
	if p == ^uintptr(0) {
		return nil, int(lasterror())
	}
	return unsafe.Pointer(p), 0
}

func munmap(addr unsafe.Pointer, n uintptr) {
	callc(abi.FuncPCABI0(libc_munmap_trampoline), uintptr(addr), n, 0, 0, 0, 0)
}

func protect(addr unsafe.Pointer, n uintptr) {
	callc(abi.FuncPCABI0(libc_mprotect_trampoline), uintptr(addr), n, 0, 0, 0, 0)
}

func madvise(addr unsafe.Pointer, n uintptr, flags int32) {
	callc(abi.FuncPCABI0(libc_madvise_trampoline), uintptr(addr), n, uintptr(flags), 0, 0, 0)
}

func negated(r uintptr) int32 {
	if int32(r) == -1 {
		return -int32(lasterror())
	}
	return int32(r)
}

func read(fd int32, p unsafe.Pointer, n int32) int32 {
	return negated(callc(abi.FuncPCABI0(libc_read_trampoline), uintptr(fd), uintptr(p), uintptr(n), 0, 0, 0))
}

func write1(fd uintptr, p unsafe.Pointer, n int32) int32 {
	return negated(callc(abi.FuncPCABI0(libc_write_trampoline), fd, uintptr(p), uintptr(n), 0, 0, 0))
}

func open(name *byte, mode, perm int32) (ret int32) {
	return int32(callcvariadic(abi.FuncPCABI0(libc_open_trampoline), uintptr(unsafe.Pointer(name)), uintptr(mode), uintptr(perm)))
}

func closefd(fd int32) int32 {
	return int32(callc(abi.FuncPCABI0(libc_close_trampoline), uintptr(fd), 0, 0, 0, 0, 0))
}

func pipe() (r, w int32, errno int32) {
	var p [2]int32
	if int32(callc(abi.FuncPCABI0(libc_pipe_trampoline), uintptr(unsafe.Pointer(&p)), 0, 0, 0, 0, 0)) != 0 {
		return 0, 0, int32(lasterror())
	}
	return p[0], p[1], 0
}

func exit(code int32) {
	callc(abi.FuncPCABI0(libc_exit_trampoline), uintptr(code), 0, 0, 0, 0, 0)
}

var sleepRoom timespec

func usleep(usec uint32) {
	sleepRoom.tv_sec, sleepRoom.tv_nsec = int64(usec/1000000), int64(usec%1000000)*1000
	callc(abi.FuncPCABI0(libc_nanosleep_trampoline), uintptr(unsafe.Pointer(&sleepRoom)), 0, 0, 0, 0, 0)
}

func usleep_no_g(usec uint32) { usleep(usec) }

var clockrate struct{ numer, denom uint32 }

func nanotime1() int64 {
	if clockrate.denom == 0 {
		callc(abi.FuncPCABI0(libc_mach_timebase_info_trampoline), uintptr(unsafe.Pointer(&clockrate)), 0, 0, 0, 0, 0)
	}
	now := uint64(callc(abi.FuncPCABI0(libc_mach_absolute_time_trampoline), 0, 0, 0, 0, 0, 0))
	// In two steps, so that the product does not overflow.
	return int64(now/uint64(clockrate.denom)*uint64(clockrate.numer) + now%uint64(clockrate.denom)*uint64(clockrate.numer)/uint64(clockrate.denom))
}

var clockRoom timespec

func walltime() (int64, int32) {
	callc(abi.FuncPCABI0(libc_clock_gettime_trampoline), 0, uintptr(unsafe.Pointer(&clockRoom)), 0, 0, 0, 0)
	return clockRoom.tv_sec, int32(clockRoom.tv_nsec)
}

func sigaction(sig uint32, new *usigactiont, old *usigactiont) {
	callc(abi.FuncPCABI0(libc_sigaction_trampoline), uintptr(sig), uintptr(unsafe.Pointer(new)), uintptr(unsafe.Pointer(old)), 0, 0, 0)
}

func sigprocmask(how uint32, new *sigset, old *sigset) {
	callc(abi.FuncPCABI0(libc_pthread_sigmask_trampoline), uintptr(how), uintptr(unsafe.Pointer(new)), uintptr(unsafe.Pointer(old)), 0, 0, 0)
}

func sigaltstack(new *stackt, old *stackt) {
	callc(abi.FuncPCABI0(libc_sigaltstack_trampoline), uintptr(unsafe.Pointer(new)), uintptr(unsafe.Pointer(old)), 0, 0, 0, 0)
}

func raise(sig uint32) { callc(abi.FuncPCABI0(libc_raise_trampoline), uintptr(sig), 0, 0, 0, 0, 0) }

func raiseproc(sig uint32) {
	pid := callc(abi.FuncPCABI0(libc_getpid_trampoline), 0, 0, 0, 0, 0, 0)
	callc(abi.FuncPCABI0(libc_kill_trampoline), pid, uintptr(sig), 0, 0, 0, 0)
}

func sysctl(mib *uint32, miblen uint32, oldp *byte, oldlenp *uintptr, newp *byte, newlen uintptr) int32 {
	return int32(callc(abi.FuncPCABI0(libc_sysctl_trampoline), uintptr(unsafe.Pointer(mib)), uintptr(miblen),
		uintptr(unsafe.Pointer(oldp)), uintptr(unsafe.Pointer(oldlenp)), uintptr(unsafe.Pointer(newp)), newlen))
}

func sysctlbyname(name *byte, oldp *byte, oldlenp *uintptr, newp *byte, newlen uintptr) int32 {
	return int32(callc(abi.FuncPCABI0(libc_sysctlbyname_trampoline), uintptr(unsafe.Pointer(name)),
		uintptr(unsafe.Pointer(oldp)), uintptr(unsafe.Pointer(oldlenp)), uintptr(unsafe.Pointer(newp)), newlen, 0))
}

func fcntl(fd, cmd, arg int32) (ret int32, errno int32) {
	ret = int32(callcvariadic(abi.FuncPCABI0(libc_fcntl_trampoline), uintptr(fd), uintptr(cmd), uintptr(arg)))
	if ret == -1 {
		errno = int32(lasterror())
	}
	return
}

func kqueue() int32 {
	return negated(callc(abi.FuncPCABI0(libc_kqueue_trampoline), 0, 0, 0, 0, 0, 0))
}

func kevent(kq int32, ch *keventt, nch int32, ev *keventt, nev int32, ts *timespec) int32 {
	return negated(callc(abi.FuncPCABI0(libc_kevent_trampoline), uintptr(kq), uintptr(unsafe.Pointer(ch)), uintptr(nch),
		uintptr(unsafe.Pointer(ev)), uintptr(nev), uintptr(unsafe.Pointer(ts))))
}

func arc4random_buf(p unsafe.Pointer, n int32) {
	callc(abi.FuncPCABI0(libc_arc4random_buf_trampoline), uintptr(p), uintptr(n), 0, 0, 0, 0)
}

// issetugid tells whether the program runs with the rights of another user.
func issetugid() int32 {
	if callc(abi.FuncPCABI0(libc_getuid_trampoline), 0, 0, 0, 0, 0, 0) != callc(abi.FuncPCABI0(libc_geteuid_trampoline), 0, 0, 0, 0, 0, 0) ||
		callc(abi.FuncPCABI0(libc_getgid_trampoline), 0, 0, 0, 0, 0, 0) != callc(abi.FuncPCABI0(libc_getegid_trampoline), 0, 0, 0, 0, 0, 0) {
		return 1
	}
	return 0
}

func exitThread(wait *atomic.Uint32) { throw("exitThread") }

func setNonblock(fd int32) {
	flags, _ := fcntl(fd, _F_GETFL, 0)
	if flags != -1 {
		fcntl(fd, _F_SETFL, flags|_O_NONBLOCK)
	}
}

// The memory of the program, for runtime/pprof. mach_task_self_ is a variable and not a function.
//
//go:linkname mach_vm_region runtime/pprof.mach_vm_region
func mach_vm_region(address, region_size *uint64, info unsafe.Pointer) int32 {
	var count machMsgTypeNumber = _VM_REGION_BASIC_INFO_COUNT_64
	var object machPort
	task := *(*uint32)(unsafe.Pointer(abi.FuncPCABI0(libc_mach_task_self__trampoline)))
	return int32(callfunction(abi.FuncPCABI0(libc_mach_vm_region_trampoline), uintptr(task), uintptr(unsafe.Pointer(address)),
		uintptr(unsafe.Pointer(region_size)), _VM_REGION_BASIC_INFO_64, uintptr(info), uintptr(unsafe.Pointer(&count)),
		uintptr(unsafe.Pointer(&object)), 0, 0, 0))
}

//go:linkname proc_regionfilename runtime/pprof.proc_regionfilename
func proc_regionfilename(pid int, address uint64, buf *byte, buflen int64) int32 {
	return int32(callc(abi.FuncPCABI0(libc_proc_regionfilename_trampoline), uintptr(pid), uintptr(address),
		uintptr(unsafe.Pointer(buf)), uintptr(buflen), 0, 0))
}
