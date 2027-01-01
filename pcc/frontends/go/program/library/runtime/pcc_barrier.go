// The collector stops the program while it marks, so that no write needs to be told to it.

package runtime

import (
	"internal/abi"
	"unsafe"
)

func wbBufFlush()                                                                  {}
func wbBufFlush1(pp *p)                                                            {}
func bulkBarrierPreWrite(dst, src, size uintptr, typ *abi.Type)                    {}
func bulkBarrierPreWriteSrcOnly(dst, src, size uintptr, typ *abi.Type)             {}
func bulkBarrierBitmap(dst, src, size, maskOffset uintptr, bits *uint8)            {}
func typeBitsBulkBarrier(typ *_type, dst, src, size uintptr)                       {}
func typedslicecopy(typ *_type, dst unsafe.Pointer, dstLen int, src unsafe.Pointer, srcLen int) int {
	n := min(dstLen, srcLen)
	if n > 0 && dst != src {
		memmove(dst, src, uintptr(n)*typ.Size_)
	}
	return n
}
