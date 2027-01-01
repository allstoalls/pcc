// Signals. A handler only notes what came, and the scheduler hands it on. A bad access becomes a panic.

package runtime

import (
	"internal/abi"
	"internal/runtime/atomic"
	"unsafe"
)

var (
	signalbits   [2]uint32
	signalwanted [2]uint32
	signalignore [2]uint32
	signalcaught [2]uint32 // Signals with our handler.
	signalwait   bool      // Somebody asked for signals.
	signalgoer   *g        // Waits in signal_recv.
	signalmemory  stackt
	signalnew    usigactiont
)

func handle(sig uint32, code uintptr) {
	signalnew = usigactiont{}
	signalnew.sa_flags = _SA_SIGINFO | _SA_ONSTACK | _SA_RESTART
	signalnew.sa_mask = ^uint32(0)
	*(*uintptr)(unsafe.Pointer(&signalnew.__sigaction_u)) = code
	sigaction(sig, &signalnew, nil)
}

func signalstart() {
	signalmemory.ss_size = 1 << 18
	signalmemory.ss_sp = (*byte)(unsafe.Pointer(reserve(1 << 18)))
	sigaltstack(&signalmemory, nil)
	for _, sig := range [...]uint32{_SIGSEGV, _SIGBUS, _SIGFPE, _SIGPIPE, _SIGQUIT} {
		handle(sig, abi.FuncPCABIInternal(caught))
	}
	signalcaught[0] = 1<<_SIGPIPE | 1<<_SIGQUIT
}

// caught is what the system calls. It must not allocate.
func caught(sig uint32, info *siginfo, context unsafe.Pointer) {
	gp := current
	if gp == nil || gp.m == nil {
		exit(3)
	}
	if (sig == _SIGPROF || sig == _SIGQUIT) && outside != 0 && thisthread() != holderid {
		callc(abi.FuncPCABI0(libc_pthread_kill_trampoline), holderid, uintptr(sig), 0, 0, 0, 0) // It is about the goroutine that runs.
		return
	}
	switch sig {
	case _SIGSEGV, _SIGBUS, _SIGFPE:
		regs := &(*ucontext)(context).uc_mcontext.ss
		address := uintptr(unsafe.Pointer(info.si_addr))
		if address-gp.stack.lo < guardBytes {
			print("runtime: goroutine stack exceeds ", gp.stack.hi-gp.stack.lo, "-byte limit\n")
			print("fatal error: stack overflow\n\ngoroutine ", gp.goid, ":\n")
			printframes(uintptr(regs.pc), uintptr(regs.fp), 40, gp, 0)
			exit(2)
		}
		if gp.m.mallocing != 0 || collecting || gp.sig != 0 && gp.sigpc == uintptr(regs.pc) && gp.m.dying != 0 {
			print("fatal error: a bad access at ", hex(address), " in the runtime, pc=", hex(regs.pc), "\n")
			printframes(uintptr(regs.pc), uintptr(regs.fp), 40, gp, 0)
			exit(2)
		}
		if regs.pc == 0 {
			regs.pc = regs.lr // The call of a nil function: its caller has the fault.
		}
		gp.sig, gp.sigcode0, gp.sigcode1, gp.sigpc = sig, uintptr(info.si_code), address, uintptr(regs.pc)
		routineOf(gp).faultlr = uintptr(regs.lr)
		regs.lr = regs.pc
		regs.pc = uint64(abi.FuncPCABIInternal(sigpanic))
		return
	case _SIGPROF:
		if prof.hz.Load() != 0 {
			regs := &(*ucontext)(context).uc_mcontext.ss
			sampled(gp, uintptr(regs.pc), uintptr(regs.lr), uintptr(regs.fp))
			return
		}
	case _SIGQUIT:
		if signalwanted[0]&(1<<_SIGQUIT) == 0 {
			regs := &(*ucontext)(context).uc_mcontext.ss
			print("SIGQUIT: quit\n\ngoroutine ", gp.goid, ":\n")
			printframes(uintptr(regs.pc), uintptr(regs.fp), 60, gp, 0)
			for _, other := range allgs {
				if r := routineOf(other); other != gp && r.started && readgstatus(other) != _Gdead {
					print("\ngoroutine ", other.goid, " [", other.waitreason.String(), "]:\n")
					printframes(r.record.entry, r.record.frame, 60, other, 0)
				}
			}
			exit(2)
		}
	}
	if signalwanted[sig>>5]&(1<<(sig&31)) != 0 {
		atomic.Or(&signalbits[sig>>5], 1<<(sig&31))
		// The thread that runs the program may be about to wait, and this one may wait in a system call.
		at := (*int32)(unsafe.Pointer(callc(abi.FuncPCABI0(libc_error_trampoline), 0, 0, 0, 0, 0, 0)))
		before := *at
		wakepoller()
		*at = before
	}
}

func takesignals() {
	if signalbits[0] != 0 && signalgoer != nil {
		gp := signalgoer
		signalgoer = nil
		ready(gp, 0, false)
	}
}

func signal_recv() uint32 {
	for {
		for sig := uint32(1); sig < 32; sig++ {
			if signalbits[0]&(1<<sig) != 0 {
				atomic.And(&signalbits[0], ^uint32(1<<sig))
				return sig
			}
		}
		signalgoer = current
		gopark(nil, nil, waitReasonZero, traceBlockGeneric, 1)
	}
}

func signal_enable(sig uint32) {
	if sig == 0 || sig >= 32 {
		return
	}
	signalwait = true
	signalwanted[0] |= 1 << sig
	signalignore[0] &^= 1 << sig
	if signalcaught[0]&(1<<sig) == 0 && sig != _SIGKILL && sig != _SIGSTOP && 1<<sig&(1<<_SIGSEGV|1<<_SIGBUS|1<<_SIGFPE) == 0 {
		signalcaught[0] |= 1 << sig
		handle(sig, abi.FuncPCABIInternal(caught))
	}
}

func giveup(sig uint32, code uintptr) {
	signalwanted[0] &^= 1 << sig
	if sig != _SIGPIPE && sig != _SIGQUIT && signalcaught[0]&(1<<sig) != 0 {
		signalcaught[0] &^= 1 << sig
		handle(sig, code)
	}
}

func signal_disable(sig uint32) {
	if sig != 0 && sig < 32 {
		giveup(sig, _SIG_DFL)
	}
}

func signal_ignore(sig uint32) {
	if sig != 0 && sig < 32 {
		signalcaught[0] |= 1 << sig
		giveup(sig, _SIG_IGN)
		signalignore[0] |= 1 << sig
	}
}

func signal_ignored(sig uint32) bool { return signalignore[0]&(1<<(sig&31)) != 0 }
func signalWaitUntilIdle()           {}

func clearSignalHandlers() {
	for sig := uint32(1); sig < 32; sig++ {
		if signalcaught[0]&(1<<sig) != 0 || sig == _SIGSEGV || sig == _SIGBUS || sig == _SIGFPE {
			handle(sig, _SIG_DFL)
		}
	}
}

var allsignals = ^sigset(0)

func sigblock(exiting bool) { sigprocmask(_SIG_SETMASK, &allsignals, nil) }

func sigpipe() { dieFromSignal(_SIGPIPE) }

func dieFromSignal(sig uint32) {
	handle(sig, _SIG_DFL)
	raise(sig)
	exit(2)
}

func sigpanic() {
	gp := current
	gp.m.locks = 0
	if gp.sig == _SIGFPE {
		panicdivide()
	}
	if gp.sigcode1 < 0x1000 {
		panicmem()
	}
	if gp.paniconfault {
		panicmemAddr(gp.sigcode1)
	}
	print("unexpected fault address ", hex(gp.sigcode1), "\n")
	throw("fault")
}
