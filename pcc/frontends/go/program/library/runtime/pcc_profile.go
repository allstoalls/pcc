// What runtime/pprof and runtime/trace need of the scheduler and of signals.

package runtime

import (
	"internal/abi"
	"internal/runtime/atomic"
	"unsafe"
)

var (
	profilestack [maxCPUProfStack]uintptr
	profilehead  = [1]uint64{1}
	profiletimer itimerval
)

func setThreadCPUProfiler(hz int32) {}

func setProcessCPUProfiler(hz int32) {
	profiletimer = itimerval{}
	if hz != 0 {
		functionat(0) // The handler cannot sort the table.
		if signalcaught[0]&(1<<_SIGPROF) == 0 {
			signalcaught[0] |= 1 << _SIGPROF
			handle(_SIGPROF, abi.FuncPCABIInternal(caught))
		}
		profiletimer.it_interval.tv_sec = 0
		profiletimer.it_interval.set_usec(1000000 / hz)
		profiletimer.it_value = profiletimer.it_interval
	}
	setitimer(_ITIMER_PROF, &profiletimer, nil)
}

// sampled writes down in a signal handler what runs. It must not allocate.
func sampled(gp *g, pc, lr, frame uintptr) {
	if !prof.signalLock.CompareAndSwap(0, 1) {
		return // The signal came while the rate changes.
	}
	profilestack[0] = pc + 1 // As if it were a return address, like the others.
	n := 1
	if frameless(pc) {
		profilestack[1] = lr
		n = 2
	}
	low, high := bounds(gp)
	n += walk(gp, frame, low, high, 0, profilestack[n:])
	cpuprof.log.write(&gp.labels, nanotime(), profilehead[:], profilestack[:n])
	prof.signalLock.Store(0)
}

// A note is set by one side, which can be a signal handler. The other side looks for it again and again.

func noteclear(n *note)  { n.key = 0 }
func notewakeup(n *note) { atomic.Storeuintptr(&n.key, 1) }
func notesleep(n *note)  { notetsleepg(n, -1) }

func notetsleep(n *note, ns int64) bool { return notetsleepg(n, ns) }

func notetsleepg(n *note, ns int64) bool {
	until := int64(1<<63 - 1)
	if ns >= 0 {
		until = nanotime() + ns
	}
	for atomic.Loaduintptr(&n.key) == 0 {
		now := nanotime()
		if now >= until {
			return false
		}
		timeSleep(min(until-now, 10000000))
	}
	return true
}

// There are no execution traces: to ask for one is an error.

func StartTrace() error           { return errorString("execution traces are not supported") }
func StopTrace()                  {}
func ReadTrace() []byte           { return nil }
func traceAdvance(stopTrace bool) {}

// Nor does the collector look for goroutines that nobody can wake.
func goroutineLeakGC() { panic(errorString("the profile of leaked goroutines is not supported")) }

func setitimer(mode int32, new, old *itimerval) {
	callc(abi.FuncPCABI0(libc_setitimer_trampoline), uintptr(mode), uintptr(unsafe.Pointer(new)), uintptr(unsafe.Pointer(old)), 0, 0, 0)
}
