package reflectlite

import (
	"internal/abi"
	"unsafe"
)

// pkgPath is the package of a name that is not exported. Names and types have numbers of their own here, so the offset
// of the path belongs to resolveNameOff.
func pkgPath(n abi.Name) string {
	if n.Bytes == nil || *n.Bytes&(1<<2) == 0 {
		return ""
	}
	i, l := n.ReadVarint(1)
	off := 1 + i + l
	if n.HasTag() {
		i2, l2 := n.ReadVarint(off)
		off += i2 + l2
	}
	at := (*[4]byte)(unsafe.Pointer(n.DataChecked(off, "name offset field")))
	number := int32(uint32(at[0]) | uint32(at[1])<<8 | uint32(at[2])<<16 | uint32(at[3])<<24)
	path := abi.Name{Bytes: (*byte)(resolveNameOff(unsafe.Pointer(n.Bytes), number))}
	return path.Name()
}
