// Panics and deferred calls. A function with defer statements fills a record at its start. A panic runs the deferred
// calls on top of the stack, and when one of them recovers, the program goes on at the landing of the function that
// deferred it, which runs its other deferred calls and returns.

package runtime

import (
	"internal/abi"
	"unsafe"
)

// enterdefer fills the record of its caller. The instruction at the return address says where the landing is.
func enterdefer(r *record) {
	own := framepointer()
	r.frame = *(*uintptr)(own)
	at := *(*uintptr)(unsafe.Pointer(uintptr(own) + 8))
	code := *(*uint32)(unsafe.Pointer(at))
	switch {
	case code&0xff00001f == 0xb500001f: // cbnz xzr, landing
		r.entry = at + uintptr(int64(int32(code<<8)>>13)<<2)
	case code&0xff00001f == 0xb400001f: // cbz xzr, over a branch to the landing
		code = *(*uint32)(unsafe.Pointer(at + 4))
		r.entry = at + 4 + uintptr(int64(int32(code<<6)>>6)<<2)
	default:
		throw("no landing in a function with defer")
	}
}

func deferproc(r *record, fn func()) {
	gp := current
	d := new(_defer)
	d.fn, d.sp = fn, uintptr(unsafe.Pointer(r))
	// The body of a loop over a function defers calls of the function around it, whose record is further up.
	at := &gp._defer
	for *at != nil && (*at).sp < d.sp {
		at = &(*at).link
	}
	d.link = *at
	*at = d
}

func deferreturn(r *record) {
	gp := current
	for {
		d := gp._defer
		if d == nil || d.sp != uintptr(unsafe.Pointer(r)) {
			return
		}
		gp._defer = d.link
		d.fn()
	}
}

// deferredframe tells that the function with this frame calls a deferred function with its arguments.
func deferredframe(frame unsafe.Pointer) {
	p := current._panic
	if p != nil && p.fp == *(*unsafe.Pointer)(frame) {
		p.fp = frame
	}
}

// gorecover is recover() in the function with this frame.
func gorecover(frame unsafe.Pointer) any {
	p := current._panic
	if p == nil || p.goexit || p.recovered || p.fp != *(*unsafe.Pointer)(frame) {
		return nil
	}
	p.recovered = true
	return p.arg
}

func rundeferred(p *_panic, fn func()) {
	p.fp = framepointer()
	fn()
}

func gopanic(e any) {
	if e == nil {
		if debug.panicnil.Load() != 1 {
			e = new(PanicNilError)
		} else {
			panicnil.IncNonDefault()
		}
	}
	gp := current
	if gp.m.mallocing != 0 {
		print("panic: ")
		printpanicval(e)
		print("\n")
		throw("panic during malloc")
	}
	p := new(_panic)
	p.arg = e
	unwindcalls(p)
	preprintpanics(gp._panic)
	fatalpanic(gp._panic)
}

func unwindcalls(p *_panic) {
	gp := current
	p.startSP = framepointer()
	p.link = gp._panic
	gp._panic = p
	for {
		d := gp._defer
		if d == nil {
			return
		}
		gp._defer = d.link
		rundeferred(p, d.fn)
		if p.recovered {
			target := (*record)(unsafe.Pointer(d.sp))
			again := false
			gp._panic = p.link
			// The panics that began further down the stack end with this one.
			for q := gp._panic; q != nil && uintptr(q.startSP) < target.frame; q = q.link {
				again = again || q.goexit
				gp._panic = q.link
			}
			if again {
				Goexit()
			}
			gp.sig = 0
			enter(target)
		}
	}
}

func Goexit() {
	p := new(_panic)
	p.goexit = true
	unwindcalls(p)
	goexit1()
}

func panicCheck1(pc uintptr, msg string) {}
func panicCheck2(err string)             {}
func panicCheckMalloc(err error)         {}
func canpanic() bool                     { return true }
func startpanic_m() bool {
	gp := current
	gp.m.mallocing = 0
	gp.m.dying++
	if gp.m.dying > 2 {
		exit(4)
	}
	return gp.m.dying == 1
}

func failbounds(x, y, code int, signed bool) {
	panic(boundsError{int64(x), y, signed, abi.BoundsErrorCode(code)})
}

func missingbody(name string) {
	print("fatal error: the function ", name, " is not written for pcc\n")
	traceback(0, 0, 0, current)
	exit(2)
}

func missingreturn() { throw("the end of a function without a return statement") }

func crash() { exit(2) }

func panicdottype(have, want, iface *_type) { panicdottypeE(have, want, iface) }

var _ abi.Kind
