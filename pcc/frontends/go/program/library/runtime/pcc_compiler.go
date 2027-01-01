// Functions that code of the compiler calls.

package runtime

import (
	"internal/abi"
	"internal/goarch"
	"internal/runtime/maps"
	"internal/runtime/math"
	"internal/runtime/sys"
	"unsafe"
)

// The compiler says what it wants memory for with the descriptor of an element and the number of elements. An element of
// a slice can be each of them together, as an array.
func allocate(traced *descriptor, count uintptr) unsafe.Pointer {
	if traced.size*count == 0 {
		return unsafe.Pointer(&zerobase)
	}
	return newobjects(traced, count, true)
}

func allocateslice(traced *descriptor, each, size uintptr, length, capacity int) unsafe.Pointer {
	bytes, overflow := math.MulUintptr(size, uintptr(capacity))
	if overflow || bytes > maxAlloc || length < 0 || length > capacity {
		bytes, overflow := math.MulUintptr(size, uintptr(length))
		if overflow || bytes > maxAlloc || length < 0 {
			panicmakeslicelen()
		}
		panicmakeslicecap()
	}
	if bytes == 0 {
		return unsafe.Pointer(&zerobase)
	}
	return newobjects(traced, each*uintptr(capacity), true)
}

// grow gives a slice with room for length elements, of which the last count are new. See growslice.
func grow(old unsafe.Pointer, length, capacity, count int, traced *descriptor, each, size uintptr) slice {
	before := length - count
	if length < 0 {
		panic(errorString("growslice: len out of range"))
	}
	if size == 0 {
		return slice{unsafe.Pointer(&zerobase), length, length}
	}
	wanted := nextslicecap(length, capacity)
	bytes, overflow := math.MulUintptr(size, uintptr(wanted))
	if overflow || bytes > maxAlloc {
		panic(errorString("growslice: len out of range"))
	}
	noscan := traced.words == 0
	bytes = roundupsize(bytes, noscan)
	wanted = int(bytes / size)
	bytes = uintptr(wanted) * size
	used := uintptr(before) * size
	p := newobjects(traced, uintptr(wanted)*each, !noscan)
	if noscan {
		memclrNoHeapPointers(add(p, used), bytes-used)
	} else {
		deferredcount(traced, nil, old, 0, used)
	}
	memmove(p, old, used)
	return slice{p, length, wanted}
}

func fillmap(t *abi.MapType, m *maps.Map, rows unsafe.Pointer, count int, size, second uintptr) {
	for i := 0; i < count; i++ {
		row := add(rows, uintptr(i)*size)
		typedmemmove(t.Elem, mapassign(t, m, row), add(row, second))
	}
}

func tryinterface(inter *interfacetype, t *_type) *itab {
	if t == nil {
		return nil
	}
	return getitab(inter, t, true)
}

func assertinterface(inter *interfacetype, t *_type) *itab {
	if t == nil {
		panic(&TypeAssertionError{nil, nil, &inter.Type, ""})
	}
	return getitab(inter, t, false)
}

func convertinterface(inter *interfacetype, t *_type) *itab {
	if t == nil {
		return nil
	}
	return getitab(inter, t, false)
}

// Equality and hashes of types that have no function of their own

func equalvalues(t *_type, p, q unsafe.Pointer) bool {
	if t.TFlag&abi.TFlagRegularMemory != 0 {
		return memequal(p, q, t.Size_)
	}
	switch t.Kind_ {
	case abi.String:
		return strequal(p, q)
	case abi.Float32:
		return f32equal(p, q)
	case abi.Float64:
		return f64equal(p, q)
	case abi.Complex64:
		return c64equal(p, q)
	case abi.Complex128:
		return c128equal(p, q)
	case abi.Interface:
		if len((*interfacetype)(unsafe.Pointer(t)).Methods) == 0 {
			return nilinterequal(p, q)
		}
		return interequal(p, q)
	case abi.Array:
		a := (*arraytype)(unsafe.Pointer(t))
		for i := uintptr(0); i < a.Len; i++ {
			if !equalvalues(a.Elem, add(p, i*a.Elem.Size_), add(q, i*a.Elem.Size_)) {
				return false
			}
		}
		return true
	case abi.Struct:
		s := (*structtype)(unsafe.Pointer(t))
		for i := range s.Fields {
			f := &s.Fields[i]
			if f.Name.IsBlank() {
				continue
			}
			if !equalvalues(f.Typ, add(p, f.Offset), add(q, f.Offset)) {
				return false
			}
		}
		return true
	}
	return memequal(p, q, t.Size_)
}

type typeclosure struct {
	code uintptr
	typ  *_type
}

func equaltype(p, q unsafe.Pointer) bool {
	return equalvalues((*typeclosure)(unsafe.Pointer(sys.GetClosurePtr())).typ, p, q)
}

func hashtype(p unsafe.Pointer, h uintptr) uintptr {
	return typehash((*typeclosure)(unsafe.Pointer(sys.GetClosurePtr())).typ, p, h)
}

func memequal(a, b unsafe.Pointer, size uintptr) bool {
	if a == b {
		return true
	}
	for size >= 8 {
		if *(*uint64)(a) != *(*uint64)(b) {
			return false
		}
		a, b, size = add(a, 8), add(b, 8), size-8
	}
	for size > 0 {
		if *(*uint8)(a) != *(*uint8)(b) {
			return false
		}
		a, b, size = add(a, 1), add(b, 1), size-1
	}
	return true
}

func memequal_varlen(a, b unsafe.Pointer) bool { throw("memequal_varlen"); return false }

func mapsAlgInit() { maps.AlgInit() }

// Types

func nametable() unsafe.Pointer
func typetable() *list
func codetable() *list
func linktable() *list
func itabtable() *list

func resolveNameOff(ptrInModule unsafe.Pointer, off nameOff) name {
	if off == 0 {
		return name{}
	}
	if off < 0 {
		return name{Bytes: (*byte)(reflected(int32(off)))}
	}
	return name{Bytes: (*byte)(add(nametable(), uintptr(off)))}
}

func typeAt(off int32) *_type {
	if off == 0 || off == -1 {
		return nil
	}
	if off < 0 {
		return (*_type)(reflected(off))
	}
	return (*_type)(unsafe.Pointer(typetable().first[off-1]))
}

func resolveTypeOff(ptrInModule unsafe.Pointer, off typeOff) *_type { return typeAt(int32(off)) }
func (t rtype) typeOff(off typeOff) *_type                          { return typeAt(int32(off)) }

func (t rtype) textOff(off textOff) unsafe.Pointer {
	if off == -1 {
		return unsafe.Pointer(abi.FuncPCABIInternal(unreachableMethod))
	}
	if off < 0 {
		return reflected(int32(off))
	}
	return unsafe.Pointer(codetable().first[off-1])
}

// What reflect adds while the program runs has numbers from -2 down.
var (
	added  []unsafe.Pointer
	places map[unsafe.Pointer]int32
)

func reflected(off int32) unsafe.Pointer { return added[-off-2] }

func reflect_addReflectOff(ptr unsafe.Pointer) int32 {
	if places == nil {
		places = make(map[unsafe.Pointer]int32)
	}
	off, found := places[ptr]
	if !found {
		added = append(added, ptr)
		off = -int32(len(added)) - 1
		places[ptr] = off
	}
	return off
}

func reflect_compiledTypelinks() ([]*_type, [][]*_type) {
	l := linktable()
	return unsafe.Slice((**_type)(unsafe.Pointer(&l.first)), l.count), nil
}

func itabsinit() {
	l := itabtable()
	size := uintptr(itabInitSize)
	for uintptr(l.count)*2 > size {
		size *= 2
	}
	itabTable = (*itabTableType)(persistentalloc((2+size)*8, 8, &memstats.other_sys))
	itabTable.size = size
	for i := 0; i < l.count; i++ {
		itabTable.add((*itab)(unsafe.Pointer(l.first[i])))
	}
}

func cmpstring(a, b string) int {
	n := min(len(a), len(b))
	p, q := uintptr(unsafe.Pointer(unsafe.StringData(a))), uintptr(unsafe.Pointer(unsafe.StringData(b)))
	for ; n >= 8 && *at64(p) == *at64(q); n -= 8 {
		p += 8
		q += 8
	}
	for ; n > 0; n-- {
		if x, y := *at8(p), *at8(q); x != y {
			if x < y {
				return -1
			}
			return 1
		}
		p++
		q++
	}
	if len(a) != len(b) {
		if len(a) < len(b) {
			return -1
		}
		return 1
	}
	return 0
}

// plaininterface finds the interface type without a name that has the same methods. The compiler makes one table for
// all interface types with the same methods, so that equal values have equal tables.
func plaininterface(inter *interfacetype) *interfacetype {
	if inter.Type.TFlag&abi.TFlagNamed != 0 {
		if u := inter.Type.Uncommon(); u != nil {
			if number := *(*typeOff)(add(unsafe.Pointer(u), 12)); number != 0 {
				return (*interfacetype)(unsafe.Pointer(toRType(&inter.Type).typeOff(number)))
			}
		}
	}
	return inter
}

func getitab(inter *interfacetype, typ *_type, canfail bool) *itab {
	asked := inter
	inter = plaininterface(inter)
	if len(inter.Methods) == 0 {
		throw("a table for an interface without methods")
	}
	if typ.TFlag&abi.TFlagUncommon == 0 {
		if canfail {
			return nil
		}
		name := toRType(&inter.Type).nameOff(inter.Methods[0].Name)
		panic(&TypeAssertionError{nil, typ, &asked.Type, name.Name()})
	}
	m := itabTable.find(inter, typ)
	if m == nil {
		m = (*itab)(persistentalloc(unsafe.Sizeof(itab{})+uintptr(len(inter.Methods)-1)*goarch.PtrSize, 0, &memstats.other_sys))
		m.Inter = inter
		m.Type = typ
		m.Hash = typ.Hash
		itabInit(m, true)
		itabAdd(m)
	}
	if m.Fun[0] != 0 {
		return m
	}
	if canfail {
		return nil
	}
	panic(&TypeAssertionError{concrete: typ, asserted: &asked.Type, missingMethod: itabInit(m, false)})
}
