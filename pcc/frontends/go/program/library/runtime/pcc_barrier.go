// A pointer in memory counts (pcc_heap.go). What moves pointers as bytes counts them here first, where the official
// collector would hear of them.

package runtime

import (
	"internal/abi"
	"unsafe"
)

func wbBufFlush()       {}
func wbBufFlush1(pp *p) {}

// inframes tells whether an address is in a stack, where pointers do not count.
func inframes(at uintptr) bool { return at-*deferredframes() < *deferredframesend()-*deferredframes() }

func bulkBarrierPreWrite(dst, src, size uintptr, typ *abi.Type) {
	if inframes(dst) {
		return
	}
	if typ != nil {
		if typ.PtrBytes != 0 {
			deferredcount(tracedOf(typ), unsafe.Pointer(dst), unsafe.Pointer(src), 0, size)
		}
		return
	}
	o := deferredowner(dst)
	if o == 0 {
		throw("pointers move to a place without a type")
	}
	deferredcount(*(**descriptor)(unsafe.Pointer(o + 16)), unsafe.Pointer(dst), unsafe.Pointer(src), dst-o-objectHeader, size)
}

func bulkBarrierPreWriteSrcOnly(dst, src, size uintptr, typ *abi.Type) {
	if typ.PtrBytes != 0 && !inframes(dst) {
		deferredcount(tracedOf(typ), nil, unsafe.Pointer(src), 0, size)
	}
}

func bulkBarrierBitmap(dst, src, size, maskOffset uintptr, bits *uint8) { throw("bulkBarrierBitmap") }
func typeBitsBulkBarrier(typ *_type, dst, src, size uintptr)            { bulkBarrierPreWrite(dst, src, size, typ) }

// atomicwb has nothing to do: the write that follows it counts.
func atomicwb(ptr *unsafe.Pointer, new unsafe.Pointer) {}

func typedslicecopy(typ *_type, dst unsafe.Pointer, dstLen int, src unsafe.Pointer, srcLen int) int {
	n := min(dstLen, srcLen)
	if n > 0 && dst != src {
		size := uintptr(n) * typ.Size_
		bulkBarrierPreWrite(uintptr(dst), uintptr(src), size, typ)
		memmove(dst, src, size)
	}
	return n
}

// reflect_counted counts the pointers of a value that came to an empty place as numbers.
func reflect_counted(typ *_type, at unsafe.Pointer) {
	if typ.PtrBytes != 0 && !inframes(uintptr(at)) {
		deferredcount(tracedOf(typ), nil, at, 0, typ.Size_)
	}
}

//go:linkname reflect_counted reflect.counted

func reflect_hold(more int32) { current.m.locks += more }

//go:linkname reflect_hold reflect.hold

func reflect_typedmemmovepartial(typ *_type, dst, src unsafe.Pointer, off, size uintptr) {
	if typ.PtrBytes != 0 && !inframes(uintptr(dst)) {
		deferredcount(tracedOf(typ), dst, src, off, size)
	}
	memmove(dst, src, size)
}
