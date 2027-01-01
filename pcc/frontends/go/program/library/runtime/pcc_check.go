// A check of the counts in pcc_heap.go, for who works on the compiler or on this library. With PCC_GO_CHECK=n in the
// environment the heap is read at each n-th allocation: an object whose count is less than the number of pointers to it
// in other objects goes too early, because something wrote a pointer and did not count it.

package runtime

import "unsafe"

const checkRoom = 1 << 22

type checked struct{ object, found uintptr }

var (
	checkEvery, checkCount uint32
	checkTable             *[checkRoom]checked
)

func checkstart() {
	n := 0
	for _, c := range gogetenv("PCC_GO_CHECK") {
		n = 10*n + int(c-'0')
	}
	if n > 0 {
		checkTable = (*[checkRoom]checked)(unsafe.Pointer(reserve(unsafe.Sizeof(*checkTable))))
		checkEvery = uint32(n)
	}
}

func checkplace(object uintptr) *checked {
	for i := object >> 4 * 0x9E3779B97F4A7C15 >> 42; ; i++ {
		if c := &checkTable[i%checkRoom]; c.object == object || c.object == 0 {
			return c
		}
	}
}

func checknew(object uintptr) {
	checkplace(object).object = object
	checkCount++
	if checkCount%checkEvery == 0 {
		checkheap()
	}
}

func checkpointers(object uintptr, f func(slot, target uintptr)) {
	if deferredowner(object+objectHeader) != object {
		return // It went.
	}
	d := *(**descriptor)(unsafe.Pointer(object + 16))
	count := *(*uintptr)(unsafe.Pointer(object + 24))
	for e := uintptr(0); e < count && d.words != 0; e++ {
		for w := uintptr(0); w < d.words; w++ {
			if d.mask[w>>6]>>(w&63)&1 != 0 {
				slot := object + objectHeader + e*d.size + w*8
				if to := deferredowner(*(*uintptr)(unsafe.Pointer(slot))); to != 0 && to != object {
					f(slot, to)
				}
			}
		}
	}
}

func checkheap() {
	every := checkEvery
	checkEvery = ^uint32(0)
	for i := range checkTable {
		checkTable[i].found = 0
	}
	for i := range checkTable {
		if c := &checkTable[i]; c.object != 0 {
			checkpointers(c.object, func(slot, target uintptr) {
				to := checkplace(target)
				to.object = target // It can be older than the check.
				to.found++
			})
		}
	}
	bad := uintptr(0)
	for i := range checkTable {
		c := &checkTable[i]
		if c.found != 0 && *(*uintptr)(unsafe.Pointer(c.object))&(1<<40-1) < c.found {
			bad = c.object
			d := *(**descriptor)(unsafe.Pointer(bad + 16))
			println("object", hex(bad), "of", d.size, "bytes with", d.words, "words, count", *(*uintptr)(unsafe.Pointer(bad))&(1<<40-1), "pointers", c.found)
			break
		}
	}
	if bad != 0 {
		for i := range checkTable {
			if c := &checkTable[i]; c.object != 0 {
				checkpointers(c.object, func(slot, target uintptr) {
					if target == bad {
						d := *(**descriptor)(unsafe.Pointer(c.object + 16))
						println("  at", slot-c.object-objectHeader, "of", hex(c.object), "with", d.size, "bytes and", d.words, "words")
					}
				})
			}
		}
		throw("a pointer was not counted")
	}
	checkEvery = every
}
