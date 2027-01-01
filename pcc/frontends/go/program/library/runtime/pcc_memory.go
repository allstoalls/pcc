// Moving and filling memory. The compiler also calls these as memmove and memset.

package runtime

import "unsafe"

func at64(p uintptr) *uint64 { return (*uint64)(unsafe.Pointer(p)) }
func at32(p uintptr) *uint32 { return (*uint32)(unsafe.Pointer(p)) }
func at8(p uintptr) *uint8   { return (*uint8)(unsafe.Pointer(p)) }

func memmove(to, from unsafe.Pointer, n uintptr) {
	d, s := uintptr(to), uintptr(from)
	if n <= 16 {
		if n >= 8 {
			a, b := *at64(s), *at64(s + n - 8)
			*at64(d) = a
			*at64(d + n - 8) = b
		} else if n >= 4 {
			a, b := *at32(s), *at32(s + n - 4)
			*at32(d) = a
			*at32(d + n - 4) = b
		} else if n > 0 {
			a, b, c := *at8(s), *at8(s + n>>1), *at8(s + n - 1)
			*at8(d) = a
			*at8(d + n>>1) = b
			*at8(d + n - 1) = c
		}
		return
	}
	if n <= 32 {
		a, b, c, e := *at64(s), *at64(s + 8), *at64(s + n - 16), *at64(s + n - 8)
		*at64(d) = a
		*at64(d + 8) = b
		*at64(d + n - 16) = c
		*at64(d + n - 8) = e
		return
	}
	if d == s {
		return
	}
	if d-s >= n {
		// The last words are read before anything is written over them.
		w, x, y, z := *at64(s + n - 32), *at64(s + n - 24), *at64(s + n - 16), *at64(s + n - 8)
		end := d + n
		for left := n; left > 32; left -= 32 {
			a, b, c, e := *at64(s), *at64(s + 8), *at64(s + 16), *at64(s + 24)
			*at64(d) = a
			*at64(d + 8) = b
			*at64(d + 16) = c
			*at64(d + 24) = e
			d += 32
			s += 32
		}
		*at64(end - 32) = w
		*at64(end - 24) = x
		*at64(end - 16) = y
		*at64(end - 8) = z
		return
	}
	w, x, y, z := *at64(s), *at64(s + 8), *at64(s + 16), *at64(s + 24)
	start := d
	d += n
	s += n
	for left := n; left > 32; left -= 32 {
		d -= 32
		s -= 32
		a, b, c, e := *at64(s), *at64(s + 8), *at64(s + 16), *at64(s + 24)
		*at64(d) = a
		*at64(d + 8) = b
		*at64(d + 16) = c
		*at64(d + 24) = e
	}
	*at64(start) = w
	*at64(start + 8) = x
	*at64(start + 16) = y
	*at64(start + 24) = z
}

func memfill(to unsafe.Pointer, with uint8, n uintptr) {
	d, word := uintptr(to), uint64(with)*0x0101010101010101
	if n >= 8 {
		end := d + n
		for d+32 <= end {
			*at64(d) = word
			*at64(d + 8) = word
			*at64(d + 16) = word
			*at64(d + 24) = word
			d += 32
		}
		for d+8 <= end {
			*at64(d) = word
			d += 8
		}
		*at64(end - 8) = word
		return
	}
	for ; n > 0; n-- {
		*at8(d) = with
		d++
	}
}

func memclrNoHeapPointers(ptr unsafe.Pointer, n uintptr) { memfill(ptr, 0, n) }
