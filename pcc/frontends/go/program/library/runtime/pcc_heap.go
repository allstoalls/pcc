// The heap: spans of equal elements with the size classes of Go, and a collector that marks from the variables of the
// program and the stacks, takes every word that points into an element for a pointer, and sweeps at once.

package runtime

import (
	"internal/abi"
	"internal/runtime/atomic"
	"internal/runtime/gc"
	"internal/runtime/sys"
	"unsafe"
)

const (
	blockShift  = 13
	blockBytes  = 1 << blockShift
	heapRoom    = 1 << 38
	heapBlocks  = heapRoom >> blockShift
	largest     = 32768
	markWords   = 16
	exactRuns   = 128
	firstLimit  = 32 << 20
	returnBytes = 1 << 20
)

type span struct {
	start  uintptr
	size   uintptr // Of an element; 0 for free blocks.
	blocks uintptr
	factor uint32 // To divide by the size.
	count  uint32
	base   uint32 // The first element of the 64 that free is about.
	kind   uint8
	noscan bool
	dirty  bool // Its memory has been used before.
	unused bool // The system has its memory back.
	place  uintptr // Its number in spans.
	free   uint64  // Elements nobody has, among 64.
	next   *span
	before *span
	taken  [markWords]uint64
	marks  [markWords]uint64
}

var (
	heapStart  uintptr
	heapUsed   uintptr // Bytes of the room that spans have had.
	owners     *[heapBlocks]*span
	spans      *[heapBlocks]*span
	spanCount  uintptr
	spareSpans *span
	emptySpan  span
	filling    [2 * gc.NumSizeClasses]*span
	partial    [2 * gc.NumSizeClasses]*span
	runs       [exactRuns + 1]*span // Free blocks by their number; the last list has all longer ones.

	systemNext, systemEnd uintptr // For what the collector itself needs.
	lasting               *lastingChunk

	allocated, allocatedBefore uintptr // Bytes since the last collection, and in all before it.
	liveBytes, collectAt       uintptr
	objectCount, freedCount    uint64
	markStack                  *[heapRoom >> 4]uintptr
	markTop                    uintptr
	collecting, stopped        bool
	collections                uint32
	pauseTotal                 int64
	pauses                     [256]uint64
	ends                       [256]uint64
	gcLimit                    int32 = 100
)

type lastingChunk struct {
	next      *lastingChunk
	used, end uintptr
}

func rootlist() *rootTable

type rootTable struct {
	count int
	first [1 << 24]struct {
		at   uintptr
		size uintptr
	}
}

func reserve(size uintptr) uintptr {
	p, err := mmap(nil, size, _PROT_READ|_PROT_WRITE, _MAP_ANON|_MAP_PRIVATE|0x40, -1, 0)
	if err != 0 {
		throw("the system gives no memory")
	}
	return uintptr(p)
}

func heapstart() {
	heapStart = (reserve(heapRoom+blockBytes) + blockBytes - 1) &^ (blockBytes - 1)
	owners = (*[heapBlocks]*span)(unsafe.Pointer(reserve(heapBlocks * 8)))
	spans = (*[heapBlocks]*span)(unsafe.Pointer(reserve(heapBlocks * 8)))
	markStack = (*[heapRoom >> 4]uintptr)(unsafe.Pointer(reserve(heapRoom >> 1)))
	for i := range filling {
		filling[i] = &emptySpan
	}
	collectAt = firstLimit
}

// system gives memory with zeros for as long as the program runs. The collector does not look into it.
func system(size uintptr) uintptr {
	size = (size + 15) &^ 15
	if size > systemEnd-systemNext {
		room := uintptr(1 << 20)
		if size > room {
			return reserve(size)
		}
		systemNext = reserve(room)
		systemEnd = systemNext + room
	}
	p := systemNext
	systemNext += size
	return p
}

// persistentalloc gives memory for as long as the program runs, with pointers that count.
func persistentalloc(size, align uintptr, sysStat *sysMemStat) unsafe.Pointer {
	if align < 8 {
		align = 8
	}
	c := lasting
	var at uintptr
	if c != nil {
		at = (c.used + align - 1) &^ (align - 1)
	}
	if c == nil || at+size > c.end {
		room := uintptr(1 << 18)
		if size+align+64 > room {
			room = size + align + 64
		}
		c = (*lastingChunk)(unsafe.Pointer(reserve(room)))
		c.next, c.used, c.end = lasting, uintptr(unsafe.Pointer(c))+24, uintptr(unsafe.Pointer(c))+room
		lasting = c
		at = (c.used + align - 1) &^ (align - 1)
	}
	c.used = at + size
	return unsafe.Pointer(at)
}

func newspan() *span {
	s := spareSpans
	if s != nil {
		spareSpans = s.next
		*s = emptySpan
		return s
	}
	return (*span)(unsafe.Pointer(system(unsafe.Sizeof(span{}))))
}

// Free blocks

func runIndex(blocks uintptr) uintptr {
	if blocks > exactRuns {
		return exactRuns
	}
	return blocks - 1
}

func takeRun(s *span) {
	if s.before != nil {
		s.before.next = s.next
	} else {
		runs[runIndex(s.blocks)] = s.next
	}
	if s.next != nil {
		s.next.before = s.before
	}
	s.next, s.before = nil, nil
}

func putRun(s *span) {
	s.size = 0
	i := runIndex(s.blocks)
	s.before, s.next = nil, runs[i]
	if s.next != nil {
		s.next.before = s
	}
	runs[i] = s
	first := (s.start - heapStart) >> blockShift
	owners[first] = s
	owners[first+s.blocks-1] = s
}

func givenBlocks(blocks uintptr) *span {
	for i := runIndex(blocks); i <= exactRuns; i++ {
		var best *span
		for s := runs[i]; s != nil; s = s.next {
			if s.blocks >= blocks && (best == nil || s.blocks < best.blocks || s.blocks == best.blocks && s.start < best.start) {
				best = s
				if i < exactRuns || s.blocks == blocks {
					break
				}
			}
		}
		if best == nil {
			continue
		}
		takeRun(best)
		if best.blocks > blocks {
			rest := newspan()
			rest.start = best.start + blocks<<blockShift
			rest.blocks = best.blocks - blocks
			rest.dirty, rest.unused = best.dirty, best.unused
			best.blocks = blocks
			putRun(rest)
		}
		return best
	}
	size := blocks << blockShift
	if heapUsed+size > heapRoom {
		throw("out of memory")
	}
	s := newspan()
	s.start, s.blocks = heapStart+heapUsed, blocks
	heapUsed += size
	return s
}

func freeBlocks(s *span) {
	s.dirty, s.unused = true, false
	first := (s.start - heapStart) >> blockShift
	if first > 0 {
		b := owners[first-1]
		if b != nil && b.size == 0 && b.start+b.blocks<<blockShift == s.start {
			takeRun(b)
			s.start = b.start
			s.blocks += b.blocks
			b.next = spareSpans
			spareSpans = b
		}
	}
	after := (s.start-heapStart)>>blockShift + s.blocks
	if after<<blockShift < heapUsed {
		b := owners[after]
		if b != nil && b.size == 0 && b.start == s.start+s.blocks<<blockShift {
			takeRun(b)
			s.blocks += b.blocks
			b.next = spareSpans
			spareSpans = b
		}
	}
	putRun(s)
}

func giveSpan(size uintptr, blocks uintptr, count uint32, kind uint8, noscan bool) *span {
	s := givenBlocks(blocks)
	s.size, s.count, s.kind, s.noscan = size, count, kind, noscan
	s.base, s.free = 0, 0
	s.next, s.before = nil, nil
	for i := range s.taken {
		s.taken[i], s.marks[i] = 0, 0
	}
	first := (s.start - heapStart) >> blockShift
	for i := uintptr(0); i < blocks; i++ {
		owners[first+i] = s
	}
	s.place = spanCount
	spans[spanCount] = s
	spanCount++
	return s
}

// Allocation

func newmemory(size uintptr, noscan, zero bool) unsafe.Pointer {
	if size == 0 {
		return unsafe.Pointer(&zerobase)
	}
	if allocated >= collectAt && !stopped {
		collect()
	}
	if size > largest {
		return largememory(size, noscan, zero)
	}
	var class uint8
	if size <= 1024-8 {
		class = gc.SizeToSizeClass8[(size+7)>>3]
	} else {
		class = gc.SizeToSizeClass128[(size-1024+127)>>7]
	}
	kind := class << 1
	if noscan {
		kind |= 1
	}
	s := filling[kind]
	for s.free == 0 {
		s = more(s, kind, noscan)
	}
	i := uintptr(s.base) + uintptr(sys.TrailingZeros64(s.free))
	s.free &= s.free - 1
	p := s.start + i*s.size
	allocated += s.size
	objectCount++
	if s.dirty && (zero || !noscan) {
		clearwords(p, s.size)
	}
	return unsafe.Pointer(p)
}

func clearwords(p, size uintptr) {
	if size > 64 {
		memclrNoHeapPointers(unsafe.Pointer(p), size)
		return
	}
	for end := p + size; p < end; p += 8 {
		*(*uintptr)(unsafe.Pointer(p)) = 0
	}
}

// more finds other free elements of a kind.
func more(s *span, kind uint8, noscan bool) *span {
	for s.base+64 < s.count {
		s.base += 64
		if s.look() {
			return s
		}
	}
	s = partial[kind]
	if s != nil {
		partial[kind] = s.next
		s.next = nil
	} else {
		class := kind >> 1
		blocks := uintptr(gc.SizeClassToNPages[class])
		size := uintptr(gc.SizeClassToSize[class])
		s = giveSpan(size, blocks, uint32(blocks<<blockShift/size), kind, noscan)
		s.factor = gc.SizeClassToDivMagic[class]
	}
	s.base = 0
	filling[kind] = s
	s.look()
	return s
}

func (s *span) look() bool {
	s.free = ^s.taken[s.base>>6]
	if left := s.count - s.base; left < 64 {
		s.free &= 1<<left - 1
	}
	return s.free != 0
}

func largememory(size uintptr, noscan, zero bool) unsafe.Pointer {
	blocks := (size + blockBytes - 1) >> blockShift
	s := giveSpan(blocks<<blockShift, blocks, 1, 0, noscan)
	allocated += s.size
	objectCount++
	if s.dirty && (zero || !noscan) {
		memclrNoHeapPointers(unsafe.Pointer(s.start), s.size)
	}
	return unsafe.Pointer(s.start)
}

func mallocgc(size uintptr, typ *_type, needzero bool) unsafe.Pointer {
	return newmemory(size, typ == nil || typ.PtrBytes == 0, needzero)
}

func roundupsize(size uintptr, noscan bool) uintptr {
	if size <= 1024-8 {
		return uintptr(gc.SizeClassToSize[gc.SizeToSizeClass8[(size+7)>>3]])
	}
	if size <= largest {
		return uintptr(gc.SizeClassToSize[gc.SizeToSizeClass128[(size-1024+127)>>7]])
	}
	return (size + blockBytes - 1) &^ (blockBytes - 1)
}

// owner gives the element that an address is in: its start and the span, or 0.
func owner(at uintptr) (uintptr, *span) {
	i := at - heapStart
	if i >= heapUsed {
		return 0, nil
	}
	s := owners[i>>blockShift]
	if s == nil || s.size == 0 || at-s.start >= uintptr(s.count)*s.size {
		return 0, nil
	}
	return at - (at-s.start)%s.size, s
}

func sysAlloc(n uintptr, sysStat *sysMemStat, vmaName string) unsafe.Pointer { return unsafe.Pointer(reserve(n)) }
func sysFree(v unsafe.Pointer, n uintptr, sysStat *sysMemStat)                { munmap(v, n) }

// Collection

func mark(at uintptr) {
	i := at - heapStart
	if i >= heapUsed {
		return
	}
	s := owners[i>>blockShift]
	if s == nil || s.size == 0 {
		return
	}
	i = at - s.start
	n := uintptr(0)
	if s.count != 1 {
		n = uintptr(uint64(i) * uint64(s.factor) >> 32)
		if n >= uintptr(s.count) {
			return
		}
	} else if i >= s.size {
		return
	}
	bit := uint64(1) << (n & 63)
	if s.marks[n>>6]&bit != 0 {
		return
	}
	s.marks[n>>6] |= bit
	if !s.noscan {
		markStack[markTop] = s.start + n*s.size
		markTop++
	}
}

func markrange(from, to uintptr) {
	low, used := heapStart, heapUsed
	for ; from < to; from += 8 {
		word := *(*uintptr)(unsafe.Pointer(from))
		if word-low < used {
			mark(word)
		}
	}
}

func drain() {
	for markTop > 0 {
		markTop--
		at := markStack[markTop]
		s := owners[(at-heapStart)>>blockShift]
		markrange(at, at+s.size)
	}
}

func marked(at uintptr) bool {
	p, s := owner(at)
	if p == 0 {
		return true
	}
	n := (p - s.start) / s.size
	return s.marks[n>>6]&(1<<(n&63)) != 0
}

func markroots() {
	table := rootlist()
	for i := 0; i < table.count; i++ {
		r := &table.first[i]
		markrange(r.at, r.at+r.size)
		drain()
	}
	for c := lasting; c != nil; c = c.next {
		markrange(uintptr(unsafe.Pointer(c)), c.used)
		drain()
	}
	for _, gp := range allgs {
		if gp != current && gp.stack.hi != 0 && readgstatus(gp) != _Gdead {
			if r := routineOf(gp); r.started {
				markrange(r.record.stack, gp.stack.hi)
				drain()
			}
		}
	}
}

var ownRecord record

func collect() {
	// A function with a landing keeps the registers of its caller in its frame.
	ownRecord.stack = lowstack()
	if landed(&ownRecord) {
		return
	}
	began := nanotime()
	gp := current
	gp.m.mallocing++
	collecting = true
	markroots()
	markrange(ownRecord.stack, gp.stack.hi)
	drain()
	settlehooks()
	sweepspans()
	collecting = false
	gp.m.mallocing--
	now := nanotime()
	pauses[collections&255], ends[collections&255] = uint64(now-began), uint64(now)
	pauseTotal += now - began
	collections++
	collectAt = ^uintptr(0)
	if gcLimit >= 0 {
		collectAt = liveBytes / 100 * uintptr(gcLimit)
		if least := uintptr(firstLimit) / 100 * uintptr(gcLimit); collectAt < least {
			collectAt = least
		}
	}
	poolcleanup := poolcleanup
	if poolcleanup != nil {
		gp.m.locks++ // A collection can happen anywhere in the runtime, so the loops of sync must not give way.
		poolcleanup()
		gp.m.locks--
	}
	runqueued()
}

func sweepspans() {
	allocatedBefore += allocated
	allocated, liveBytes = 0, 0
	for i := range filling {
		filling[i], partial[i] = &emptySpan, nil
	}
	live := uint64(0)
	for i := uintptr(0); i < spanCount; {
		s := spans[i]
		some, room := uint32(0), (s.count+63)>>6
		for j := uint32(0); j < room; j++ {
			some += uint32(sys.OnesCount64(s.marks[j]))
			s.taken[j], s.marks[j] = s.marks[j], 0
		}
		if some == 0 {
			spanCount--
			last := spans[spanCount]
			spans[i] = last
			last.place = i
			freeBlocks(s)
			continue
		}
		live += uint64(some)
		liveBytes += uintptr(some) * s.size
		s.dirty = true
		s.base, s.free = 0, 0
		if some < s.count {
			s.next = partial[s.kind]
			partial[s.kind] = s
		}
		i++
	}
	freedCount = objectCount - live
	for s := runs[exactRuns]; s != nil; s = s.next {
		if !s.unused && s.blocks<<blockShift >= returnBytes {
			madvise(unsafe.Pointer(s.start), s.blocks<<blockShift, _MADV_FREE)
			s.unused = true
		}
	}
}

func GC()                     { collect() }
func gcStart(trigger gcTrigger) { collect() }
func gcenable()               {}

func setGCPercent(in int32) (out int32) {
	out = gcLimit
	gcLimit = in
	collectAt = ^uintptr(0)
	if in >= 0 {
		collectAt = max(liveBytes, firstLimit) / 100 * uintptr(in)
	}
	return out
}

//go:linkname setGCPercent runtime/debug.setGCPercent

func setMemoryLimit(in int64) (out int64) { return 1<<63 - 1 }

//go:linkname setMemoryLimit runtime/debug.setMemoryLimit

func runtime_debug_freeOSMemory() { collect() }

//go:linkname runtime_debug_freeOSMemory runtime/debug.freeOSMemory

func readGCStats(pauseNs *[]uint64) {
	p := (*pauseNs)[:0]
	n := min(collections, 256)
	for i := uint32(0); i < n; i++ {
		p = append(p, pauses[(collections-1-i)&255])
	}
	for i := uint32(0); i < n; i++ {
		p = append(p, ends[(collections-1-i)&255])
	}
	last := uint64(0)
	if n > 0 {
		last = ends[(collections-1)&255]
	}
	*pauseNs = append(p, last, uint64(collections), uint64(pauseTotal))
}

//go:linkname readGCStats runtime/debug.readGCStats

func ReadMemStats(m *MemStats) {
	*m = MemStats{}
	m.Alloc = uint64(liveBytes + allocated)
	m.TotalAlloc = uint64(allocatedBefore + allocated)
	m.Sys = uint64(heapUsed)
	m.Mallocs, m.Frees = objectCount, freedCount
	m.HeapAlloc, m.HeapSys, m.HeapInuse = m.Alloc, m.Sys, m.Alloc
	for s := runs[exactRuns]; s != nil; s = s.next {
		if s.unused {
			m.HeapReleased += uint64(s.blocks << blockShift)
		}
	}
	m.HeapIdle = m.HeapSys - m.HeapInuse
	m.HeapObjects = objectCount - freedCount
	m.NextGC = uint64(liveBytes + collectAt)
	m.PauseTotalNs = uint64(pauseTotal)
	m.NumGC = collections
	m.EnableGC = true
	m.PauseNs, m.PauseEnd = pauses, ends
	if collections > 0 {
		m.LastGC = ends[(collections-1)&255]
	}
}

func sync_runtime_registerPoolCleanup(f func()) { poolcleanup = f }
func unique_runtime_registerUniqueMapCleanup(f func()) {}

// What waits for the end of an object

const (
	hookFinalizer = iota
	hookCleanup
	hookWeak
)

type hook struct {
	next   *hook
	hidden uintptr // The address of the object, inverted.
	kind   uint8
	id     uint64
	fn     func()
	handle *atomic.Uintptr
}

var (
	hooks      []*hook
	hookCount  int
	hookID     uint64
	queued     []func()
	finalroutine *g
	finalidle  bool
)

func hookPlace(object uintptr) int { return int(object >> 4 * 0x9E3779B97F4A7C15 >> 20 % uintptr(len(hooks))) }

func addhook(object uintptr, kind uint8, fn func()) *hook {
	if hookCount >= len(hooks) {
		old := hooks
		hooks = make([]*hook, max(64, 2*len(old)))
		for _, h := range old {
			for h != nil {
				next := h.next
				i := hookPlace(^h.hidden)
				h.next = hooks[i]
				hooks[i] = h
				h = next
			}
		}
	}
	hookID++
	h := new(hook)
	h.hidden, h.kind, h.id, h.fn = ^object, kind, hookID, fn
	i := hookPlace(object)
	h.next = hooks[i]
	hooks[i] = h
	hookCount++
	return h
}

func findhook(object uintptr, kind uint8) *hook {
	if len(hooks) == 0 {
		return nil
	}
	for h := hooks[hookPlace(object)]; h != nil; h = h.next {
		if h.hidden == ^object && h.kind == kind {
			return h
		}
	}
	return nil
}

func drophook(object uintptr, kind uint8, id uint64) {
	if len(hooks) == 0 {
		return
	}
	for at := &hooks[hookPlace(object)]; *at != nil; at = &(*at).next {
		if h := *at; h.hidden == ^object && h.kind == kind && (id == 0 || h.id == id) {
			*at = h.next
			hookCount--
			return
		}
	}
}

var (
	endedFirst *hook
	endedLast  *hook
)

// settlehooks runs between marking and sweeping. It allocates nothing.
func settlehooks() {
	// What an object with a finalizer points to lives until the finalizer has run.
	for _, h := range hooks {
		for ; h != nil; h = h.next {
			if h.kind == hookFinalizer && !marked(^h.hidden) {
				p, s := owner(^h.hidden)
				if !s.noscan {
					markrange(p, p+s.size)
				}
				drain()
			}
		}
	}
	for i := range hooks {
		for h := hooks[i]; h != nil; h = h.next {
			if h.kind == hookWeak && !marked(^h.hidden) {
				h.handle.Store(0)
			}
		}
	}
	for i := range hooks {
		for h := hooks[i]; h != nil; h = h.next {
			if h.kind == hookFinalizer && !marked(^h.hidden) {
				h.id = 0 // Its turn has come.
			}
		}
	}
	for i := range hooks {
		at := &hooks[i]
		for *at != nil {
			h := *at
			ended := h.kind == hookFinalizer && h.id == 0
			if h.kind == hookWeak {
				ended = h.handle.Load() == 0
			} else if h.kind == hookCleanup {
				ended = !marked(^h.hidden) && !finalized(h.hidden)
			}
			if !ended {
				at = &h.next
				continue
			}
			*at = h.next
			h.next = nil
			hookCount--
			if h.kind == hookWeak {
				continue
			}
			if endedLast == nil {
				endedFirst = h
			} else {
				endedLast.next = h
			}
			endedLast = h
		}
	}
	for h := endedFirst; h != nil; h = h.next {
		mark(uintptr(unsafe.Pointer(h)))
		if h.kind == hookFinalizer {
			mark(^h.hidden)
		}
	}
	drain()
}

// finalized tells whether the object gets one more round because its finalizer runs now.
func finalized(hidden uintptr) bool {
	for h := endedFirst; h != nil; h = h.next {
		if h.hidden == hidden && h.kind == hookFinalizer {
			return true
		}
	}
	for h := hooks[hookPlace(^hidden)]; h != nil; h = h.next {
		if h.hidden == hidden && h.kind == hookFinalizer && h.id == 0 {
			return true
		}
	}
	return false
}

func runqueued() {
	if endedFirst == nil {
		return
	}
	if finalroutine == nil {
		r := newroutine(runhooks, stackBytes)
		finalroutine = &r.g
		r.g.atomicstatus.Store(_Grunnable)
		pushready(r)
	} else if finalidle {
		finalidle = false
		ready(finalroutine, 0, false)
	}
}

func runhooks() {
	for {
		for endedFirst != nil {
			h := endedFirst
			endedFirst = h.next
			if endedFirst == nil {
				endedLast = nil
			}
			h.next = nil
			h.fn()
		}
		finalidle = true
		gopark(nil, nil, waitReasonFinalizerWait, traceBlockSystemGoroutine, 1)
	}
}

func SetFinalizer(obj any, finalizer any) {
	e := efaceOf(&obj)
	if e._type == nil {
		throw("runtime.SetFinalizer: first argument is nil")
	}
	if e._type.Kind() != abi.Pointer {
		throw("runtime.SetFinalizer: first argument is " + toRType(e._type).string() + ", not pointer")
	}
	if e.data == nil {
		throw("nil elem type!")
	}
	p, _ := owner(uintptr(e.data))
	if p == 0 {
		return // A variable of the program.
	}
	f := efaceOf(&finalizer)
	drophook(p, hookFinalizer, 0)
	if f._type == nil {
		return
	}
	if f._type.Kind() != abi.Func {
		throw("runtime.SetFinalizer: second argument is " + toRType(f._type).string() + ", not a function")
	}
	ft := (*functype)(unsafe.Pointer(f._type))
	if ft.IsVariadic() || ft.InCount != 1 {
		throw("runtime.SetFinalizer: cannot pass " + toRType(e._type).string() + " to finalizer " + toRType(f._type).string())
	}
	hidden := ^uintptr(e.data)
	code := f.data
	wanted := ft.InSlice()[0]
	var fn func()
	if wanted.Kind() == abi.Interface {
		typ := e._type
		fn = func() {
			table := unsafe.Pointer(typ)
			if inter := (*interfacetype)(unsafe.Pointer(wanted)); len(inter.Methods) != 0 {
				table = unsafe.Pointer(getitab(inter, typ, false))
			}
			(*(*func(a, b unsafe.Pointer))(unsafe.Pointer(&code)))(table, unsafe.Pointer(^hidden))
		}
	} else {
		fn = func() { (*(*func(a unsafe.Pointer))(unsafe.Pointer(&code)))(unsafe.Pointer(^hidden)) }
	}
	addhook(p, hookFinalizer, fn)
}

func AddCleanup[T, S any](ptr *T, cleanup func(S), arg S) Cleanup {
	if ptr == nil {
		panic("runtime.AddCleanup: ptr is nil")
	}
	p, _ := owner(uintptr(unsafe.Pointer(ptr)))
	if p == 0 {
		return Cleanup{}
	}
	h := addhook(p, hookCleanup, func() { cleanup(arg) })
	return Cleanup{h.id, p}
}

func (c Cleanup) Stop() {
	if c.id != 0 {
		drophook(c.ptr, hookCleanup, c.id)
	}
}

func internal_weak_runtime_registerWeakPointer(p unsafe.Pointer) unsafe.Pointer {
	if p == nil {
		return nil
	}
	base, _ := owner(uintptr(p))
	if base == 0 {
		base = uintptr(p)
	}
	for h := findhook(base, hookWeak); h != nil; h = h.next {
		if h.kind == hookWeak && h.hidden == ^base && h.handle.Load() == ^uintptr(p) {
			return unsafe.Pointer(h.handle)
		}
	}
	handle := new(atomic.Uintptr)
	handle.Store(^uintptr(p))
	addhook(base, hookWeak, nil).handle = handle
	return unsafe.Pointer(handle)
}

func internal_weak_runtime_makeStrongFromWeak(u unsafe.Pointer) unsafe.Pointer {
	if u == nil {
		return nil
	}
	word := (*atomic.Uintptr)(u).Load()
	if word == 0 {
		return nil
	}
	return unsafe.Pointer(^word)
}
