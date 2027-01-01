// Who called whom: the frames of pcc's code are linked, and functions.go has the start of each function.

package runtime

import (
	"internal/bytealg"
	"internal/profilerecord"
	"internal/stringslite"
	"unsafe"
)

type functionrow struct {
	code uintptr
	name *byte
	file *byte
	line int
}

// The table of the compiler, in pieces.
const functionRows = 1 << 12

type functionpieces struct {
	count  int
	pieces [1 << 16]*[functionRows]functionrow
}

func functiontable() *functionpieces

func (t *functionpieces) row(i int) *functionrow { return &t.pieces[i/functionRows][i%functionRows] }

var functionorder []uint32

func sortfunctions() {
	table := functiontable()
	order := make([]uint32, table.count)
	room := make([]uint32, table.count)
	for i := range order {
		order[i] = uint32(i)
	}
	for width := 1; width < len(order); width *= 2 {
		for from := 0; from < len(order); from += 2 * width {
			a, b := from, min(from+width, len(order))
			middle, end := b, min(from+2*width, len(order))
			for i := from; i < end; i++ {
				if b >= end || a < middle && table.row(int(order[a])).code <= table.row(int(order[b])).code {
					room[i] = order[a]
					a++
				} else {
					room[i] = order[b]
					b++
				}
			}
		}
		order, room = room, order
	}
	functionorder = order
}

// functionat finds the function with an address. Inside of a signal handler the order must be there already.
func functionat(pc uintptr) *functionrow {
	table := functiontable()
	if functionorder == nil {
		if current.m.mallocing != 0 || collecting || current.m.dying != 0 {
			var best *functionrow
			for i := 0; i < table.count; i++ {
				if r := table.row(i); r.code <= pc && (best == nil || r.code > best.code) {
					best = r
				}
			}
			return best
		}
		sortfunctions()
	}
	low, high := 0, len(functionorder)
	for low < high {
		middle := int(uint(low+high) >> 1)
		if table.row(int(functionorder[middle])).code <= pc {
			low = middle + 1
		} else {
			high = middle
		}
	}
	if low == 0 {
		return nil
	}
	return table.row(int(functionorder[low-1]))
}

// leafcaller is the return address of a function without a frame of its own that a fault stopped at an address, or 0.
func leafcaller(gp *g, at uintptr) uintptr {
	if gp.sig == 0 || at != gp.sigpc {
		return 0
	}
	if !frameless(at) {
		return 0
	}
	return routineOf(gp).faultlr
}

// frameless says whether the function at an address has not made its frame before it gets there.
func frameless(at uintptr) bool {
	r := functionat(at)
	if r == nil {
		return false
	}
	for code := r.code; code < r.code+32 && code < at; code += 4 {
		if *(*uint32)(unsafe.Pointer(code))&0xfe407c1f == 0xa800781d { // stp x29, x30, [sp...]
			return false
		}
	}
	return true
}

// walk puts return addresses into a buffer, from a frame up.
func walk(gp *g, frame, low, high uintptr, skip int, buffer []uintptr) int {
	n := 0
	for n < len(buffer) && frame > low && frame+16 <= high && frame&7 == 0 {
		at := *(*uintptr)(unsafe.Pointer(frame + 8))
		above := *(*uintptr)(unsafe.Pointer(frame))
		if at == 0 {
			break
		}
		if skip > 0 {
			skip--
		} else {
			buffer[n] = at
			n++
		}
		if leaf := leafcaller(gp, at); leaf != 0 && n < len(buffer) {
			if gp.sigpc == at && n > 0 {
				buffer[n-1] = at + 1 // Nothing was called there.
			}
			if skip > 0 {
				skip--
			} else {
				buffer[n] = leaf
				n++
			}
		}
		if above <= frame {
			break
		}
		frame = above
	}
	return n
}

func bounds(gp *g) (uintptr, uintptr) {
	high := gp.stack.hi
	if r := routineOf(gp); r.bottom != 0 && r.started {
		high = r.bottom
	}
	return gp.stack.lo, high
}

func callers(skip int, pcbuf []uintptr) int {
	low, high := bounds(current)
	return walk(current, uintptr(framepointer()), low, high, skip, pcbuf)
}

func gcallers(gp *g, skip int, pcbuf []uintptr) int {
	if gp == current {
		return callers(skip, pcbuf)
	}
	low, high := bounds(gp)
	return walk(gp, routineOf(gp).record.frame, low, high, skip, pcbuf)
}

// lineat finds the line of a call from its return address, where the compiler left it in an instruction that does
// nothing (`movz xzr, line`). For another address it takes the nearest call after it.
func lineat(r *functionrow, pc uintptr) int {
	for i := uintptr(0); i < 64; i++ {
		code := *(*uint32)(unsafe.Pointer((pc + i*4) &^ 3))
		if code&0xffe0001f == 0xd280001f {
			return int(code >> 5 & 0xffff)
		}
		if code == 0xd65f03c0 { // The end of the function.
			break
		}
	}
	return r.line
}

// printframe prints a function and says whether it did. `first` is set until something is printed.
func printframe(pc uintptr, first *bool) bool {
	r := functionat(pc - 1)
	if r == nil {
		if !*first {
			print(hex(pc), "\n")
		}
		return false
	}
	name := gostringnocopy(r.name)
	level, _, _ := gotraceback()
	if level <= 1 && name != "runtime.runFinalizers" && !(name == "runtime.gopanic" && !*first) &&
		(bytealg.IndexByteString(name, '.') < 0 || stringslite.HasPrefix(name, "runtime.") && !isExportedRuntime(name)) {
		return false
	}
	*first = false
	if name == "runtime.gopanic" {
		name = "panic"
	}
	print(name, "(...)\n\t", gostringnocopy(r.file), ":", lineat(r, pc))
	if pc-1 > r.code {
		print(" +", hex(pc-r.code))
	}
	print("\n")
	return true
}

// printframes prints the functions from a frame up, from the one that returns to `from` if that is not 0.
func printframes(pc, frame uintptr, most int, gp *g, from uintptr) {
	first := true
	if pc != 0 {
		printframe(pc+4, &first)
		most--
	}
	low, high := bounds(current)
	if frame <= low || frame > high {
		low, high = 0, ^uintptr(0)
	}
	for most > 0 && frame > low && frame+16 <= high && frame&7 == 0 {
		at := *(*uintptr)(unsafe.Pointer(frame + 8))
		above := *(*uintptr)(unsafe.Pointer(frame))
		if at == 0 {
			return
		}
		if at == from {
			from = 0
		}
		if leaf := leafcaller(gp, at); from == 0 {
			if gp.sig != 0 && at == gp.sigpc {
				at += 4 // A fault and not a call.
			}
			if printframe(at, &first) {
				most--
			}
			if leaf != 0 && printframe(leaf, &first) {
				most--
			}
		}
		if above <= frame {
			return
		}
		frame = above
	}
}

func traceback(pc, sp, lr uintptr, gp *g) {
	if gp == current {
		printframes(0, uintptr(framepointer()), 100, gp, pc)
	} else {
		printframes(0, routineOf(gp).record.frame, 100, gp, 0)
	}
	printcreatedby(gp)
}

func tracebackothers(me *g) {
	for _, gp := range allgs {
		if gp == me || gp == current || readgstatus(gp) == _Gdead || !routineOf(gp).started {
			continue
		}
		print("\n")
		goroutineheader(gp)
		traceback(0, 0, 0, gp)
	}
}

func tracebacksomeothers(me *g, show func(*g) bool) {}

func printcreatedby(gp *g) {
	if r := functionat(gp.gopc - 1); gp.goid != 1 && r != nil {
		print("created by ", gostringnocopy(r.name), " in goroutine ", gp.parentGoid, "\n\t", gostringnocopy(r.file), ":",
			lineat(r, gp.gopc), " +", hex(gp.gopc-r.code), "\n")
	}
}

func (ci *Frames) Next() (frame Frame, more bool) {
	if len(ci.callers) == 0 {
		return Frame{}, false
	}
	pc := ci.callers[0]
	ci.callers = ci.callers[1:]
	return frameat(pc), len(ci.callers) > 0
}

func frameat(pc uintptr) Frame {
	r := functionat(pc - 1)
	if r == nil {
		return Frame{PC: pc}
	}
	return Frame{PC: pc - 1, Func: (*Func)(unsafe.Pointer(r)), Function: funcNameForPrint(gostringnocopy(r.name)),
		File: gostringnocopy(r.file), Line: lineat(r, pc), startLine: r.line, Entry: r.code}
}

func FuncForPC(pc uintptr) *Func { return (*Func)(unsafe.Pointer(functionat(pc))) }

func (f *Func) row() *functionrow { return (*functionrow)(unsafe.Pointer(f)) }

func (f *Func) Name() string {
	if f == nil {
		return ""
	}
	return funcNameForPrint(gostringnocopy(f.row().name))
}

func (f *Func) Entry() uintptr { return f.row().code }

func (f *Func) FileLine(pc uintptr) (file string, line int) {
	r := f.row()
	if pc == r.code {
		return gostringnocopy(r.file), r.line
	}
	return gostringnocopy(r.file), lineat(r, pc&^3)
}

func (f *Func) startLine() int32 { return int32(f.row().line) }

func runtime_expandFinalInlineFrame(stk []uintptr) []uintptr { return stk }

func pprof_goroutineProfileWithLabels(p []profilerecord.StackRecord, labels []unsafe.Pointer) (n int, ok bool) {
	buffer := make([]uintptr, maxProfStackDepth)
	for _, gp := range allgs {
		if readgstatus(gp) == _Gdead || gp == finalroutine {
			continue
		}
		if n++; n > len(p) {
			continue
		}
		if r := routineOf(gp); r.started {
			p[n-1].Stack = append([]uintptr(nil), buffer[:gcallers(gp, 0, buffer)]...)
		} else { // It is at the start of its function.
			p[n-1].Stack = []uintptr{**(**uintptr)(unsafe.Pointer(&r.fn)) + 1}
		}
		if labels != nil {
			labels[n-1] = gp.labels
		}
	}
	return n, n <= len(p)
}

func getcallerfp() uintptr { return uintptr(framepointer()) }
