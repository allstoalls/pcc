// The heap. Its objects are those that all of pcc's languages share (pcc/runtime/py/py_deferred_counts.py): a pointer
// in memory counts for the object that it points into, and one in a frame does not. So the heap is settled from time to
// time: the stacks are read, and what neither memory nor a stack refers to goes. Cycles go when the shared collector
// looks for them.

package runtime

import (
	"internal/abi"
	"internal/runtime/atomic"
	"unsafe"
)

const (
	objectHeader = 32
	firstLimit   = 32 << 20
	settleLeast  = 4 << 20
	rangeRoom    = 1 << 24
)

// A descriptor says which words of an object are pointers. The compiler writes one for every type.
type descriptor struct {
	version, prefix, size, words uintptr
	lasts                        uintptr // Not 0 for the descriptor of a type in Go: values do not count for it.
	spare                        uintptr
	mask                                     [1 << 20]uint64
}

var (
	systemNext, systemEnd uintptr // For what the runtime itself needs.
	lasting               *lastingChunk
	untraced              *descriptor // Of bytes.

	settledAt, settleRoom  uintptr // Bytes that had been given at the last time, and how many more may come.
	collectAt, peakBytes   uintptr
	pooledAt               uintptr
	stackRanges            *[rangeRoom / 8]uintptr
	collecting, stopped    bool
	collections            uint32
	pauseTotal             int64
	pauses                 [256]uint64
	ends                   [256]uint64
	gcLimit                int32 = 100
)

type lastingChunk struct {
	next      *lastingChunk
	used, end uintptr
}

// Functions and variables of the shared runtime. Written by the compiler.
func deferredalloc(traced *descriptor, count, clean uintptr) uintptr
func deferredowner(at uintptr) uintptr
func deferredcount(traced *descriptor, target, source unsafe.Pointer, first, size uintptr)
func deferredwatch(object unsafe.Pointer, watched uintptr)
func deferrednotice(code uintptr)
func deferredsettle(ranges unsafe.Pointer, pairs, cycles uintptr) uintptr
func deferredframes() *uintptr
func deferredframesend() *uintptr
func deferredbytes() *uintptr
func deferredbytesfreed() *uintptr
func deferredobjects() *uint64
func deferredobjectsfreed() *uint64

func reserve(size uintptr) uintptr {
	p, err := mmap(nil, size, _PROT_READ|_PROT_WRITE, _MAP_ANON|_MAP_PRIVATE|0x40, -1, 0)
	if err != 0 {
		throw("the system gives no memory")
	}
	return uintptr(p)
}

func heapstart() {
	untraced = (*descriptor)(persistentalloc(48, 8, nil))
	untraced.version, untraced.prefix, untraced.size = 3, objectHeader, 1
	stackRanges = (*[rangeRoom / 8]uintptr)(unsafe.Pointer(reserve(rangeRoom)))
	settleRoom, collectAt = settleLeast, firstLimit
	deferrednotice(abi.FuncPCABI0(noticed))
}

// persistentalloc gives memory with zeros for as long as the program runs. The pointers in it count.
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

// Allocation

func newobjects(traced *descriptor, count uintptr, zero bool) unsafe.Pointer {
	if traced.lasts != 0 {
		return persistentalloc(traced.size*count, 16, nil)
	}
	if *deferredbytes()-settledAt >= settleRoom && !stopped {
		settle(false)
	}
	clean := uintptr(0)
	if zero {
		clean = 1
	}
	o := deferredalloc(traced, count, clean)
	if o == 0 {
		throw("out of memory")
	}
	if checkEvery != 0 {
		checknew(o)
	}
	return unsafe.Pointer(o + objectHeader)
}

func mallocgc(size uintptr, typ *_type, needzero bool) unsafe.Pointer {
	if size == 0 {
		return unsafe.Pointer(&zerobase)
	}
	if typ == nil || typ.PtrBytes == 0 {
		return newobjects(untraced, size, needzero)
	}
	return newobjects(tracedOf(typ), (size+typ.Size_-1)/typ.Size_, true)
}

// A madeType is a type that the program made while it ran, with its descriptor.
type madeType struct {
	next   *madeType
	typ    *_type
	traced *descriptor
}

var madeTypes [256]*madeType

// tracedOf gives the descriptor of a type with pointers. That of a type in the program ends with the mask at GCData.
func tracedOf(typ *_type) *descriptor {
	if typ.TFlag&abi.TFlagGCMaskOnDemand == 0 && deferredowner(uintptr(unsafe.Pointer(typ.GCData))) == 0 {
		return (*descriptor)(unsafe.Pointer(uintptr(unsafe.Pointer(typ.GCData)) - 48))
	}
	first := &madeTypes[uintptr(unsafe.Pointer(typ))>>6&255]
	for t := *first; t != nil; t = t.next {
		if t.typ == typ {
			return t.traced
		}
	}
	words := typ.PtrBytes / 8
	d := (*descriptor)(persistentalloc(48+(words+63)/64*8, 8, nil))
	d.version, d.prefix, d.size, d.words = 3, objectHeader, typ.Size_, words
	bits := uintptr(unsafe.Pointer(getGCMask(typ)))
	for i := uintptr(0); i < words; i++ {
		if *at8(bits + i>>3)>>(i&7)&1 != 0 {
			d.mask[i>>6] |= 1 << (i & 63)
		}
	}
	if begins := typ; begins.Kind() == abi.Struct { // reflect makes room for a type and what follows it this way.
		for begins.Kind() == abi.Struct && begins != abi.TypeFor[abi.Type]() && len((*structtype)(unsafe.Pointer(begins)).Fields) != 0 {
			begins = (*structtype)(unsafe.Pointer(begins)).Fields[0].Typ
		}
		if begins == abi.TypeFor[abi.Type]() {
			d.lasts = 1
		}
	}
	t := (*madeType)(persistentalloc(unsafe.Sizeof(madeType{}), 8, nil))
	t.next, t.typ, t.traced = *first, typ, d
	*first = t
	return d
}

// owner gives the start of the object that an address is in, or 0.
func owner(at uintptr) uintptr {
	o := deferredowner(at)
	if o == 0 {
		return 0
	}
	return o + objectHeader
}

func sysAlloc(n uintptr, sysStat *sysMemStat, vmaName string) unsafe.Pointer { return unsafe.Pointer(reserve(n)) }
func sysFree(v unsafe.Pointer, n uintptr, sysStat *sysMemStat)                { munmap(v, n) }

// Settling

var ownRecord record

func settle(cycles bool) {
	// A function with a landing keeps the registers of its caller in its frame.
	ownRecord.stack = lowstack()
	if landed(&ownRecord) {
		return
	}
	gp := current
	gp.m.mallocing++
	collecting = true
	pairs, bytes := uintptr(1), gp.stack.hi-ownRecord.stack
	stackRanges[0], stackRanges[1] = ownRecord.stack, gp.stack.hi
	for _, gp := range allgs {
		if r := routineOf(gp); gp != current && r.started && readgstatus(gp) != _Gdead {
			stackRanges[2*pairs], stackRanges[2*pairs+1] = r.record.stack, gp.stack.hi
			bytes += gp.stack.hi - r.record.stack
			pairs++
		}
	}
	if l := holder; l != nil {
		from := uintptr(unsafe.Pointer(l))
		stackRanges[2*pairs], stackRanges[2*pairs+1] = from, from+unsafe.Sizeof(lane{})&^7
		pairs++
	}
	deferredsettle(unsafe.Pointer(stackRanges), pairs, 0)
	if cycles || *deferredbytes()-*deferredbytesfreed() >= collectAt {
		began := nanotime()
		deferredsettle(unsafe.Pointer(stackRanges), pairs, 1)
		watchagain()
		now := nanotime()
		pauses[collections&255], ends[collections&255] = uint64(now-began), uint64(now)
		pauseTotal += now - began
		collections++
		collectAt = ^uintptr(0)
		if gcLimit >= 0 {
			collectAt = collectlimit(*deferredbytes() - *deferredbytesfreed())
		}
		cycles = true
	}
	given := *deferredbytes()
	peakBytes = max(peakBytes, given-*deferredbytesfreed())
	settledAt, settleRoom = given, max(settleLeast, 4*bytes)
	collecting = false
	gp.m.mallocing--
	if poolcleanup := poolcleanup; poolcleanup != nil && (cycles || given-pooledAt >= firstLimit) {
		pooledAt = given
		gp.m.locks++ // The heap settles anywhere in the runtime, so the loops of sync must not give way.
		poolcleanup()
		gp.m.locks--
	}
	runqueued()
}

func collectlimit(live uintptr) uintptr {
	return live + max(live, firstLimit)/100*uintptr(gcLimit)
}

func GC()                     { settle(true) }
func gcStart(trigger gcTrigger) { settle(true) }
func gcenable()               {}

func setGCPercent(in int32) (out int32) {
	out = gcLimit
	gcLimit = in
	collectAt = ^uintptr(0)
	if in >= 0 {
		collectAt = collectlimit(*deferredbytes() - *deferredbytesfreed())
	}
	return out
}

//go:linkname setGCPercent runtime/debug.setGCPercent

func setMemoryLimit(in int64) (out int64) { return 1<<63 - 1 }

//go:linkname setMemoryLimit runtime/debug.setMemoryLimit

func runtime_debug_freeOSMemory() { settle(true) }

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
	given, freed := *deferredbytes(), *deferredbytesfreed()
	peakBytes = max(peakBytes, given-freed)
	m.Alloc = uint64(given - freed)
	m.TotalAlloc = uint64(given)
	m.Sys = uint64(peakBytes)
	m.Mallocs, m.Frees = *deferredobjects(), *deferredobjectsfreed()
	m.HeapAlloc, m.HeapSys, m.HeapInuse = m.Alloc, m.Sys, m.Alloc
	m.HeapIdle = m.HeapSys - m.HeapInuse
	m.HeapObjects = m.Mallocs - m.Frees
	m.NextGC = uint64(collectAt)
	m.PauseTotalNs = uint64(pauseTotal)
	m.NumGC = collections
	m.EnableGC = true
	m.PauseNs, m.PauseEnd = pauses, ends
	if collections > 0 {
		m.LastGC = ends[(collections-1)&255]
	}
}

func sync_runtime_registerPoolCleanup(f func())        { poolcleanup = f }
func unique_runtime_registerUniqueMapCleanup(f func()) {}

// What waits for the end of an object

const (
	hookFinalizer = iota
	hookCleanup
	hookWeak
)

// A hook lies in memory that lasts. The address of its object is a number, so it does not count.
type hook struct {
	next   *hook
	after  *hook // In the list of those whose time has come.
	object uintptr
	kind   uint8
	ended  bool
	id     uint64
	fn     func()
	handle *atomic.Uintptr
}

var (
	hooks        []*hook
	hookCount    int
	hookID       uint64
	spareHooks   *hook
	endedFirst   *hook
	endedLast    *hook
	finalroutine *g
	finalidle    bool
)

func hookPlace(object uintptr) int { return int(object >> 4 * 0x9E3779B97F4A7C15 >> 20 % uintptr(len(hooks))) }

func addhook(object uintptr, kind uint8, fn func()) *hook {
	if hookCount >= len(hooks) {
		old := hooks
		hooks = make([]*hook, max(64, 2*len(old)))
		for _, h := range old {
			for h != nil {
				next := h.next
				i := hookPlace(h.object)
				h.next = hooks[i]
				hooks[i] = h
				h = next
			}
		}
	}
	h := spareHooks
	if h != nil {
		spareHooks = h.next
	} else {
		h = (*hook)(persistentalloc(unsafe.Sizeof(hook{}), 8, nil))
	}
	hookID++
	h.object, h.kind, h.id, h.fn, h.after, h.ended = object, kind, hookID, fn, nil, false
	i := hookPlace(object)
	h.next = hooks[i]
	hooks[i] = h
	hookCount++
	watch(object)
	return h
}

func findhook(object uintptr, kind uint8) *hook {
	if len(hooks) == 0 {
		return nil
	}
	for h := hooks[hookPlace(object)]; h != nil; h = h.next {
		if h.object == object && h.kind == kind {
			return h
		}
	}
	return nil
}

// unhook takes a hook out of the table.
func unhook(h *hook) {
	for at := &hooks[hookPlace(h.object)]; *at != nil; at = &(*at).next {
		if *at == h {
			*at = h.next
			h.next = nil
			hookCount--
			return
		}
	}
}

func sparehook(h *hook) {
	h.fn, h.handle, h.after, h.object = nil, nil, nil, 0
	h.next = spareHooks
	spareHooks = h
}

func drophook(object uintptr, kind uint8, id uint64) {
	if len(hooks) == 0 {
		return
	}
	for h := hooks[hookPlace(object)]; h != nil; h = h.next {
		if h.object == object && h.kind == kind && !h.ended && (id == 0 || h.id == id) {
			unhook(h)
			sparehook(h)
			return
		}
	}
}

// watch asks the heap to tell noticed before the object goes. A variable of the program has no end.
func watch(object uintptr) {
	if owner(object) == object {
		deferredwatch(unsafe.Pointer(object-objectHeader), 1)
	}
}

func watchagain() {
	for _, h := range hooks {
		for ; h != nil; h = h.next {
			watch(h.object)
		}
	}
}

func queuehook(h *hook) {
	h.ended, h.after = true, nil
	if endedLast == nil {
		endedFirst = h
	} else {
		endedLast.after = h
	}
	endedLast = h
}

// noticed hears of an object that has hooks and that nothing refers to. It keeps the object, with 1, until its finalizer
// has run. The heap settles meanwhile, so nothing here allocates or writes a pointer to an object.
func noticed(o uintptr) uintptr {
	object := o + objectHeader
	keep := uintptr(0)
	for h := hooks[hookPlace(object)]; h != nil; h = h.next {
		if h.object != object {
			continue
		}
		if h.kind == hookWeak && !h.ended {
			h.handle.Store(0)
			queuehook(h)
		} else if h.kind == hookFinalizer {
			if !h.ended {
				queuehook(h)
			}
			keep = 1
		}
	}
	if keep != 0 {
		return 1
	}
	for h := hooks[hookPlace(object)]; h != nil; h = h.next {
		if h.object == object && h.kind == hookCleanup && !h.ended {
			queuehook(h)
		}
	}
	return 0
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
			runhook()
		}
		finalidle = true
		gopark(nil, nil, waitReasonFinalizerWait, traceBlockSystemGoroutine, 1)
	}
}

// runhook has a frame of its own, so that nothing of the object stays on the stack of a goroutine that waits.
//
//go:noinline
func runhook() {
	h := endedFirst
	endedFirst = h.after
	if endedFirst == nil {
		endedLast = nil
	}
	unhook(h)
	fn := h.fn
	sparehook(h)
	if fn != nil {
		fn()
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
	object := owner(uintptr(e.data))
	if object == 0 {
		return // A variable of the program.
	}
	f := efaceOf(&finalizer)
	drophook(object, hookFinalizer, 0)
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
	at := uintptr(e.data)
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
			(*(*func(a, b unsafe.Pointer))(unsafe.Pointer(&code)))(table, unsafe.Pointer(at))
		}
	} else {
		fn = func() { (*(*func(a unsafe.Pointer))(unsafe.Pointer(&code)))(unsafe.Pointer(at)) }
	}
	addhook(object, hookFinalizer, fn)
}

func AddCleanup[T, S any](ptr *T, cleanup func(S), arg S) Cleanup {
	if ptr == nil {
		panic("runtime.AddCleanup: ptr is nil")
	}
	object := owner(uintptr(unsafe.Pointer(ptr)))
	if object == 0 {
		return Cleanup{}
	}
	h := addhook(object, hookCleanup, func() { cleanup(arg) })
	return Cleanup{h.id, object}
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
	object := owner(uintptr(p))
	if object == 0 {
		object = uintptr(p)
	}
	for h := findhook(object, hookWeak); h != nil; h = h.next {
		if h.kind == hookWeak && h.object == object && h.handle.Load() == ^uintptr(p) {
			return unsafe.Pointer(h.handle)
		}
	}
	handle := new(atomic.Uintptr)
	handle.Store(^uintptr(p))
	addhook(object, hookWeak, nil).handle = handle
	return unsafe.Pointer(handle)
}

func internal_weak_runtime_makeStrongFromWeak(u unsafe.Pointer) unsafe.Pointer {
	if u == nil {
		return nil
	}
	hidden := (*atomic.Uintptr)(u).Load()
	if hidden == 0 {
		return nil
	}
	return unsafe.Pointer(^hidden)
}
