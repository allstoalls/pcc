// Threads. One thread at a time runs goroutines. When a goroutine waits in a system call, another thread goes on with
// the program, and the thread of the call hands its goroutine back when the call ends. A lane is such a thread with
// memory of its own, on which it waits for work and looks for the next goroutine. It is not in the collector's heap.

package runtime

import (
	"internal/abi"
	"unsafe"
)

type lane struct {
	routine routine // What `current` is while the thread looks for a goroutine.
	next    *lane
	left    *routine // Its system call ended while another thread ran the program.
	id      uintptr
	turn    uint32 // Set when this thread shall run the program.
	wake    [8]uintptr
	signals stackt
	resting uintptr // What the shared runtime gave the thread when it began to wait.
}

const signalBytes = 1 << 18

var (
	holding    uint32 // Odd while the goroutine that runs is in a system call; another thread may then make it even.
	seen       uint32 // What the clock found in it.
	outside    int32  // Goroutines in system calls that another thread left behind.
	comebacks  *routine
	spareLanes *lane
	holder     *lane   // The lane of the thread that runs the program.
	holderid   uintptr // The name of that thread.
	laneLock   = [8]uintptr{0x32AAABA7}
	nosignals  sigset
	wakeEvent  = keventt{ident: kqIdent, filter: _EVFILT_USER, fflags: _NOTE_TRIGGER}
)

// claim replaces a number if it is the expected one, also when other threads do the same. Written by the compiler.
func claim(p *uint32, old, new uint32) bool

func locklanes() {
	callc(abi.FuncPCABI0(libc_pthread_mutex_lock_trampoline), uintptr(unsafe.Pointer(&laneLock)), 0, 0, 0, 0, 0)
}
func unlocklanes() {
	callc(abi.FuncPCABI0(libc_pthread_mutex_unlock_trampoline), uintptr(unsafe.Pointer(&laneLock)), 0, 0, 0, 0, 0)
}
func thisthread() uintptr {
	return callc(abi.FuncPCABI0(libc_pthread_self_trampoline), 0, 0, 0, 0, 0, 0)
}

// The shared runtime waits for every thread that it knows, unless the thread says that it rests.
func sharedthread() uintptr
func sharedrest(frame unsafe.Pointer) uintptr
func sharedback(resting uintptr)

// firstlane gives the thread that starts the program its lane.
func firstlane() {
	sharedthread()
	holder = newlane()
	holder.id = thisthread()
}

// A system call that can wait. Only its first and its last steps belong to the program when it takes long.
func syscall_syscalln(fn uintptr, args ...uintptr) (r1, r2, err uintptr) {
	gp := current
	if gp.m.locks != 0 || gp.m.mallocing != 0 || collecting {
		return syscall_rawsyscalln(fn, args...)
	}
	l := holder
	r := routineOf(gp)
	r.record.stack = lowstack()
	if landed(&r.record) { // Another thread goes on here after the call.
		r = routineOf(current)
		return r.answer, 0, r.failure
	}
	r.call = fn
	if len(args) > 0 {
		r.call ^= args[0] << 32
	}
	r.lane = l
	gp.atomicstatus.Store(_Gsyscall)
	l.resting = sharedrest(framepointer())
	turn := holding + 1
	given := r.call == r.slow
	before := int64(0)
	if given { // It took long the last time.
		before = nanotime1()
		locklanes()
		handover(takelane())
		unlocklanes()
	} else {
		claim(&holding, turn-1, turn)
	}
	r1, r2, err = syscall_rawsyscalln(fn, args...)
	if !given && claim(&holding, turn, turn+1) {
		sharedback(l.resting)
		gp.atomicstatus.Store(_Grunning)
		return
	}
	r.answer, r.failure = r1, err
	r.quick = given && nanotime1()-before < 100000
	leave(r)
	return
}

//go:linkname syscall_syscalln syscall.syscalln

// leave gives the stack of a goroutine back with the goroutine: this thread goes on with its own memory.
func leave(r *routine) {
	l := r.lane
	l.left = r
	callonstack(l.routine.g.stack.hi, lanewait)
}

// newlane makes the memory of a thread. It runs also in the thread of the clock.
func newlane() *lane {
	low := newstack(stackBytes)
	l := (*lane)(unsafe.Pointer(low + guardBytes))
	l.wake[0] = 0x3CB0B1BB
	l.signals.ss_size = signalBytes
	l.signals.ss_sp = (*byte)(unsafe.Pointer(low + guardBytes + physPageSize))
	l.routine.g.stack.lo, l.routine.g.stack.hi = low, low+stackBytes-64
	l.routine.g.m = &ownM
	l.routine.started = true
	return l
}

// laneof is the lane on whose memory this function runs.
func laneof() *lane { return (*lane)(unsafe.Pointer(stackpointer()&^(stackBytes-1) + guardBytes)) }

// takelane finds or makes a thread that waits. The caller has the lock.
func takelane() *lane {
	l := spareLanes
	if l != nil {
		spareLanes = l.next
		return l
	}
	l = newlane()
	if callc(abi.FuncPCABI0(libc_pthread_create_trampoline), uintptr(unsafe.Pointer(&l.id)), 0, abi.FuncPCABI0(lanestart), uintptr(unsafe.Pointer(l)), 0, 0) != 0 {
		throw("no thread for a system call that waits")
	}
	return l
}

func handover(l *lane) {
	l.turn = 1
	callc(abi.FuncPCABI0(libc_pthread_cond_signal_trampoline), uintptr(unsafe.Pointer(&l.wake)), 0, 0, 0, 0, 0)
}

// overtake is what the clock does when a system call takes long.
func overtake() {
	now := holding
	if now&1 != 0 && now == seen {
		locklanes()
		l := takelane()
		if claim(&holding, now, now+1) {
			handover(l)
		} else {
			l.next = spareLanes
			spareLanes = l
		}
		unlocklanes()
	}
	seen = now
}

func lanestart(l *lane) uintptr {
	sigaltstack(&l.signals, nil)
	sigprocmask(_SIG_SETMASK, &nosignals, nil)
	callonstack(l.routine.g.stack.hi, lanewait)
	return 0
}

// lanewait hands a goroutine back and waits for a turn, on the memory of the lane.
func lanewait() {
	l := laneof()
	if l.left != nil {
		locklanes()
		l.left.next = comebacks
		comebacks = l.left
		l.left = nil
		l.next = spareLanes
		spareLanes = l
		unlocklanes()
		wakepoller()
	}
	locklanes()
	for l.turn == 0 {
		callc(abi.FuncPCABI0(libc_pthread_cond_wait_trampoline), uintptr(unsafe.Pointer(&l.wake)), uintptr(unsafe.Pointer(&laneLock)), 0, 0, 0, 0)
	}
	l.turn = 0
	unlocklanes()
	if l.resting != 0 {
		sharedback(l.resting)
		l.resting = 0
	} else {
		sharedthread()
	}
	r := routineOf(current)
	r.slow = r.call
	outside++
	holder, holderid = l, l.id
	current = &l.routine.g
	ownM.curg = current
	current.atomicstatus.Store(_Grunning)
	if !netpollinited() {
		netpollGenericInit()
	}
	next := findready()
	current.atomicstatus.Store(_Gdead)
	resume(next)
}

// wakepoller ends the wait of the thread that runs the program, if it waits for events.
func wakepoller() {
	if !netpollinited() {
		return // Whoever starts the poller looks at everything else afterwards.
	}
	for int32(callc(abi.FuncPCABI0(libc_kevent_trampoline), uintptr(kq), uintptr(unsafe.Pointer(&wakeEvent)), 1, 0, 0, 0)) == -1 && lasterror() == _EINTR {
	}
}

// takecomebacks makes the goroutines ready whose system calls ended.
func takecomebacks() {
	if comebacks == nil {
		return
	}
	locklanes()
	r := comebacks
	comebacks = nil
	unlocklanes()
	for r != nil {
		next := r.next
		outside--
		if r.quick {
			r.slow = 0
		}
		r.g.atomicstatus.Store(_Grunnable)
		pushready(r)
		r = next
	}
}
