// The goroutines of a program that pcc compiled. One thread at a time runs them, each on a stack of its own. A
// goroutine that waits keeps its registers in the frame of switchto, which has a landing (pcc.ir.unwinding).

package runtime

import (
	"internal/abi"
	"internal/runtime/atomic"
	"internal/runtime/sys"
	"unsafe"
)

// A record says where a function that called landed goes on.
type record struct {
	frame, entry, spare, stack uintptr
}

// A routine is a goroutine with what pcc keeps of it. The g comes first, so its address is that of the routine.
type routine struct {
	g       g
	record  record
	started bool
	fn      func()
	next    *routine
	bottom  uintptr // The frame where its calls begin.
	faultlr uintptr // The return address in the register when a fault came.

	// Its system call: what it was, which one took long, what it gave, and the thread. See syscall_syscalln.
	call, slow, answer, failure uintptr
	lane                        *lane
	quick                       bool
}

const (
	stackBytes = 4 << 20
	mainBytes  = 256 << 20
	guardBytes = 65536
	stackRoom  = 1 << 41
)

var (
	current    *g
	preempt    uint32 // Set by the thread clock. Loops look at it.
	ready0     *routine
	readyLast  *routine
	firstStack uintptr // All stacks lie in one room, so that an address tells whether it is in a frame.
	stackSlots uint32  // Of stackBytes, that are in use in that room.
	spareStack uintptr // Stacks of goroutines that ended, linked by their last word.
	spare      *routine
	turns      uint32
	ownM       m
	ownP       p
	firstG     routine
	allOwn     [1]*p
	living     int32
)

// Written by the compiler.
func landed(r *record) bool
func enter(r *record)
func callonstack(top uintptr, fn func())
func framepointer() unsafe.Pointer
func stackpointer() uintptr

func getg() *g                 { return current }
func systemstack(fn func())    { fn() }
func mcall(fn func(*g))        { fn(current) }
func switchToCrashStack(fn func()) { fn() }

func lock2(l *mutex)             {}
func unlock2(l *mutex)           {}
func wakeNetPoller(when int64)   {}
func wakep()                     {}
func entersyscall()              {}
func exitsyscall()               {}
func entersyscallblock()         {}
func stopTheWorld(reason stwReason) worldStop   { return worldStop{} }
func startTheWorld(w worldStop)                 {}
func stopTheWorldGC(reason stwReason) worldStop { return worldStop{} }
func startTheWorldGC(w worldStop)               {}
func freezetheworld()                           {}
func preemptall() bool                          { return false }
func forEachP(reason waitReason, fn func(*p))   { fn(&ownP) }

func casgstatus(gp *g, oldval, newval uint32) { gp.atomicstatus.Store(newval) }
func casGToWaiting(gp *g, old uint32, reason waitReason) {
	gp.waitreason = reason
	gp.atomicstatus.Store(_Gwaiting)
}

func routineOf(gp *g) *routine { return (*routine)(unsafe.Pointer(gp)) }

func pushready(r *routine) {
	r.next = nil
	if readyLast == nil {
		ready0 = r
	} else {
		readyLast.next = r
	}
	readyLast = r
}

func popready() *routine {
	r := ready0
	if r != nil {
		ready0 = r.next
		if ready0 == nil {
			readyLast = nil
		}
		r.next = nil
	}
	return r
}

func ready(gp *g, traceskip int, next bool) {
	if readgstatus(gp) != _Gwaiting {
		throw("bad g->status in ready")
	}
	gp.atomicstatus.Store(_Grunnable)
	pushready(routineOf(gp))
}

func goready(gp *g, traceskip int) { ready(gp, traceskip, true) }

func gopark(unlockf func(*g, unsafe.Pointer) bool, lock unsafe.Pointer, reason waitReason, traceReason traceBlockReason, traceskip int) {
	gp := current
	gp.waitreason = reason
	gp.atomicstatus.Store(_Gwaiting)
	if unlockf != nil && !unlockf(gp, lock) {
		gp.atomicstatus.Store(_Grunning)
		return
	}
	switchto(findready())
}

func Gosched() { goyield() }

func goyield() {
	gp := current
	gp.atomicstatus.Store(_Grunnable)
	pushready(routineOf(gp))
	switchto(findready())
}

func goschedIfBusy() {
	if ready0 != nil {
		goyield()
	}
}

func goschedguarded() {
	if current.m.locks == 0 {
		goyield()
	}
}

// preempted runs when a loop finds the word preempt set.
func preempted() {
	preempt = 0
	gp := current
	if gp.m.locks != 0 || gp.m.mallocing != 0 {
		return
	}
	goyield()
}

// findready waits for a goroutine that can run.
func findready() *routine {
	turns++
	if turns%64 == 0 && netpollinited() {
		takelist(0)
	}
	for {
		takesignals()
		takecomebacks()
		ownM.locks++ // The functions of timers run on the stack of a goroutine that waits.
		_, until, _ := ownP.timers.check(0, nil)
		ownM.locks--
		if r := popready(); r != nil {
			return r
		}
		now := nanotime()
		delay := int64(-1)
		if until != 0 {
			delay = until - now
			if delay <= 0 {
				continue
			}
		}
		if !netpollinited() {
			netpollGenericInit()
			continue // A signal that came before this could not wake the poller.
		}
		if delay < 0 && outside == 0 && !netpollAnyWaiters() && !signalwait && finalroutine == nil {
			fatalsleep()
		}
		takelist(delay)
	}
}

func takelist(delay int64) {
	list, delta := netpoll(delay)
	for !list.empty() {
		gp := list.pop()
		ready(gp, 0, false)
	}
	netpollAdjustWaiters(delta)
}

func fatalsleep() {
	current.m.throwing = throwTypeUser
	print("fatal error: all goroutines are asleep - deadlock!\n")
	tracebackothers(nil)
	exit(2)
}

// switchto leaves the goroutine that runs for another one, and returns when somebody goes on with it.
func switchto(r *routine) {
	old := routineOf(current)
	if r == old {
		old.g.atomicstatus.Store(_Grunning)
		return
	}
	old.record.stack = lowstack()
	if landed(&old.record) {
		return
	}
	resume(r)
}

func resume(r *routine) {
	current = &r.g
	r.g.m.curg = &r.g
	r.g.atomicstatus.Store(_Grunning)
	if !r.started {
		r.started = true
		callonstack(r.g.stack.hi, begin)
	}
	enter(&r.record)
}

// begin is the first function on the stack of a goroutine.
func begin() {
	r := routineOf(current)
	r.bottom = uintptr(framepointer())
	fn := r.fn
	r.fn = nil
	fn()
	goexit1()
}

func goexit1() {
	r := routineOf(current)
	gp := &r.g
	gp.atomicstatus.Store(_Gdead)
	living--
	*(*uintptr)(unsafe.Pointer(gp.stack.lo + guardBytes)) = spareStack
	spareStack = gp.stack.lo
	gp._defer, gp._panic = nil, nil
	gp.writebuf, gp.waiting, gp.labels, gp.timer = nil, nil, nil, nil
	gp.param = nil
	gp.bubble = nil
	r.next = spare
	spare = r
	next := findready()
	resume(next)
}

func stackstart() {
	firstStack = (reserve(stackRoom+stackBytes) + stackBytes - 1) &^ (stackBytes - 1)
	*deferredframes(), *deferredframesend() = firstStack, firstStack+stackRoom
}

// newstack gives a stack that no goroutine has had. The thread of the clock asks for one, too.
func newstack(size uintptr) uintptr {
	count := uint32(size / stackBytes)
	for {
		used := stackSlots
		if used+count > stackRoom/stackBytes {
			throw("no memory for the stack of a goroutine")
		}
		if claim(&stackSlots, used, used+count) {
			p := firstStack + uintptr(used)*stackBytes
			protect(unsafe.Pointer(p), guardBytes)
			return p
		}
	}
}

func newproc(fn func()) {
	if fn == nil {
		fatal("go of nil func value")
	}
	r := newroutine(fn, stackBytes)
	r.g.parentGoid = current.goid
	r.g.gopc = sys.GetCallerPC()
	r.g.bubble = current.bubble
	if r.g.bubble != nil {
		r.g.bubble.incActive()
	}
	r.g.atomicstatus.Store(_Grunnable)
	pushready(r)
}

func newroutine(fn func(), size uintptr) *routine {
	r := spare
	if r != nil {
		spare = r.next
		r.next = nil
	} else {
		r = (*routine)(persistentalloc(unsafe.Sizeof(routine{}), 16, nil))
		allgs = append(allgs, &r.g)
		atomicstoreallgs()
	}
	stack := spareStack
	if size == stackBytes && stack != 0 {
		spareStack = *(*uintptr)(unsafe.Pointer(stack + guardBytes))
	} else {
		stack = newstack(size)
	}
	r.started, r.fn = false, fn
	gp := &r.g
	gp.stack.lo, gp.stack.hi = stack, stack+size
	gp.m = &ownM
	sched.goidgen.Add(1)
	gp.goid = sched.goidgen.Load()
	gp.waitreason = 0
	living++
	return r
}

func atomicstoreallgs() {
	allglen = uintptr(len(allgs))
	if len(allgs) > 0 {
		allgptr = &allgs[0]
	}
}

func gcount(includeSys bool) int32 { return living }

// Time and blocking

var clockPause = timespec{tv_nsec: 10000000}

// clock runs in a thread of its own, which must not use the heap.
func clock() {
	sigprocmask(_SIG_SETMASK, &allsignals, nil)
	for {
		callc(abi.FuncPCABI0(libc_nanosleep_trampoline), uintptr(unsafe.Pointer(&clockPause)), 0, 0, 0, 0, 0)
		preempt = 1
		overtake()
	}
}

func startclock() {
	var id uintptr
	callc(abi.FuncPCABI0(libc_pthread_create_trampoline), uintptr(unsafe.Pointer(&id)), 0, abi.FuncPCABI0(clock), 0, 0, 0)
}

func procPin() int {
	current.m.locks++
	return 0
}

func procUnpin() { current.m.locks-- }

func internal_sync_runtime_canSpin(i int) bool { return false }
func sync_runtime_canSpin(i int) bool          { return false }
func internal_sync_runtime_doSpin()            {}
func sync_runtime_doSpin()                     {}

func GOMAXPROCS(n int) int { return 1 }
func lockOSThread()        {}
func unlockOSThread()      {}
func LockOSThread()        {}
func UnlockOSThread()      {}
func gosched_m(gp *g)      {}

func syscall_runtime_BeforeFork()       { sigblock(false) }
func syscall_runtime_AfterFork()        { var none sigset; sigprocmask(_SIG_SETMASK, &none, nil) }
func syscall_runtime_AfterForkInChild() { clearSignalHandlers(); var none sigset; sigprocmask(_SIG_SETMASK, &none, nil) }
func syscall_runtime_BeforeExec()       {}
func syscall_runtime_AfterExec()        {}

// The start of the program

func initialtable() *list
func mainfunction() *uintptr

type list struct {
	count int
	first [1 << 28]uintptr
}

func callcode(code uintptr) {
	fn := &code
	(*(*func())(unsafe.Pointer(&fn)))()
}

// start is what the system's main calls. It leaves the stack of the system at once.
func start(c int32, v **byte) {
	argc, argv = c, v
	stackstart()
	callonstack(newstack(stackBytes)+stackBytes-64, began)
}

func began() {
	current = &firstG.g
	current.m = &ownM
	ownM.curg, ownM.g0 = current, current
	ownM.p.set(&ownP)
	ownP.m.set(&ownM)
	ownP.status = _Prunning
	allOwn[0] = &ownP
	allp = allOwn[:]
	gomaxprocs = 1
	ownP.sudogcache = ownP.sudogbuf[:0]
	current.stack.lo, current.stack.hi = firstStack, firstStack+stackBytes
	writeBarrier.enabled = true // So the functions of the original tell what they move.
	physPageSize = 16384
	for i := range staticuint64s { // A table in assembly language in the original.
		staticuint64s[i] = uint64(i)
	}
	heapstart()
	numCPUStartup = getCPUCount()
	sched.lastpoll.Store(nanotime())
	randinit()
	cpuinit("")
	mrandinit(&ownM)
	alginit()
	itabsinit()
	goargs()
	goenvs()
	checkstart()
	parseRuntimeDebugVars(gogetenv("GODEBUG"))
	setTraceback(gogetenv("GOTRACEBACK"))
	traceback_env = traceback_cache
	holderid = thisthread()
	signalstart()
	firstlane()
	startclock()
	r := newroutine(main, mainBytes)
	pushready(r)
	resume(findready())
}

func alginit() { mapsAlgInit() }

func main() {
	mainStarted = true
	runtimeInitTime = nanotime()
	tables := initialtable()
	for i := 0; i < tables.count; i++ {
		callcode(tables.first[i])
	}
	callcode(*mainfunction())
	runExitHooks(0)
	exit(0)
}

var _ atomic.Uint32

func forcegchelper() {}

// lowstack is an address below the frame of its caller.
func lowstack() uintptr { return stackpointer() }

func getfp() uintptr          { return uintptr(framepointer()) }
func procyieldAsm(cycles uint32) {}
