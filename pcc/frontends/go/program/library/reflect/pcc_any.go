// Calls of functions whose type the program made with FuncOf: the compiler could not write adapters for them. What the
// compiler does with a type at compile time happens here while the program runs: see `scalars` and `Shape` of the
// compiler, and the layout of arguments of its back end for arm64.

package reflect

import (
	"internal/abi"
	"internal/goarch"
	"internal/goos"
	"runtime"
	"unsafe"
)

// anycalls and anystubs are tables of functions, and callblock calls one of anycalls. Written by the compiler.
func anycalls() unsafe.Pointer
func anystubs() unsafe.Pointer
func callblock(function, code, block unsafe.Pointer)

// The tables, which only a program that can make types of functions has.
var callsofany, stubsofany unsafe.Pointer

// Offsets in the block of memory of a call.
const (
	blockFloats  = 64
	blockResults = 128
	blockStack   = 176
	blockLast    = 48 // Words of the stack before the closure, at most.
)

// initFuncTypes leaves room for the three functions of the compiler, which stay nil.
func initFuncTypes(n int) Type {
	funcTypesMutex.Lock()
	defer funcTypesMutex.Unlock()
	if callsofany == nil {
		callsofany, stubsofany = anycalls(), anystubs()
	}
	if n >= len(funcTypes) {
		newFuncTypes := make([]Type, n+1)
		copy(newFuncTypes, funcTypes)
		funcTypes = newFuncTypes
	}
	if funcTypes[n] == nil {
		funcTypes[n] = StructOf([]StructField{
			{Name: "FuncType", Type: TypeOf(funcType{})},
			{Name: "Args", Type: ArrayOf(n+3, TypeOf(&rtype{}))},
		})
	}
	return funcTypes[n]
}

// part is a number or a pointer of a value that travels in registers. `to` is its place in the block.
type part struct {
	size, from, to uintptr
	float          bool
}

// partsof has the parts of a value, or says that the value travels in memory.
func partsof(t *abi.Type) (found []part, registers bool) {
	word := goarch.PtrSize
	switch Kind(t.Kind()) {
	case Float32, Float64:
		return []part{{size: t.Size(), float: true}}, true
	case Complex64, Complex128:
		half := t.Size() / 2
		return []part{{size: half, float: true}, {size: half, from: half, float: true}}, true
	case String, Interface:
		return []part{{size: uintptr(word)}, {size: uintptr(word), from: uintptr(word)}}, true
	case Slice:
		return []part{{size: uintptr(word)}, {size: uintptr(word), from: uintptr(word)}, {size: uintptr(word), from: 2 * uintptr(word)}}, true
	case Array:
		return nil, t.Size() == 0
	case Struct:
		fields := (*structType)(unsafe.Pointer(t)).Fields
		for i := range fields {
			inner, fits := partsof(fields[i].Typ)
			if !fits || len(found)+len(inner) > 4 {
				return nil, false
			}
			for _, one := range inner {
				one.from += fields[i].Offset
				found = append(found, one)
			}
		}
		return found, true
	}
	return []part{{size: t.Size()}}, true
}

// anyshape says where everything of a call is. The places of parts are offsets in the block.
type anyshape struct {
	given, results [][]part
	memory         bool // The caller gives an address for all results, as the first argument.
	offsets        []uintptr
	size           uintptr
	kind           int // The row of anystubs.
	out, context   uintptr
	stack          uintptr
}

type places struct{ whole, floats, stack uintptr }

func (p *places) next(size uintptr, float bool) uintptr {
	if float && p.floats < 8 {
		p.floats++
		return blockFloats + 8*(p.floats-1)
	}
	if !float && p.whole < 8 {
		p.whole++
		return 8 * (p.whole - 1)
	}
	if goos.IsDarwin == 0 && goos.IsIos == 0 {
		size = 8
	}
	p.stack = align(p.stack, size)
	p.stack += size
	return blockStack + p.stack - size
}

func shapeof(t *funcType, receiver bool) *anyshape {
	if goarch.IsArm64 == 0 {
		panic("reflect: pcc calls functions of types that the program makes only on arm64")
	}
	s, p := new(anyshape), new(places)
	parts := 0
	for i := 0; i < t.NumOut(); i++ {
		one := t.Out(i)
		found, registers := partsof(one)
		if !registers {
			s.memory = true
		}
		parts += len(found)
		s.results = append(s.results, found)
		s.size = align(s.size, uintptr(one.Align()))
		s.offsets = append(s.offsets, s.size)
		s.size += one.Size()
	}
	if parts > 6 {
		s.memory = true
	}
	if s.memory {
		s.out = p.next(8, false)
	} else {
		s.answer(parts)
	}
	if receiver {
		s.context = p.next(8, false)
	}
	for i := 0; i < t.NumIn(); i++ {
		found, registers := partsof(t.In(i))
		if !registers {
			found = []part{{size: 8, to: p.next(8, false)}}
		} else {
			for j := range found {
				found[j].to = p.next(found[j].size, found[j].float)
			}
		}
		s.given = append(s.given, found)
	}
	if !receiver {
		s.context = p.next(8, false)
	}
	s.stack = p.stack
	return s
}

// answer finds how results in registers travel: as the structure of their parts does in C.
func (s *anyshape) answer(parts int) {
	size, most, same := uintptr(0), uintptr(1), parts <= 4
	var first *part
	for _, found := range s.results {
		for i := range found {
			one := &found[i]
			if first == nil {
				first = one
			}
			if !one.float || one.size != first.size {
				same = false
			}
			size = align(size, one.size)
			one.to = blockResults + size
			size += one.size
			most = max(most, one.size)
		}
	}
	size = align(size, most)
	if parts > 0 && same {
		s.kind = 1
		at := uintptr(blockResults)
		for _, found := range s.results {
			for i := range found {
				found[i].to = at
				at += 8
			}
		}
		return
	}
	switch {
	case size <= 16:
		s.kind = 0
	case size <= 20:
		s.kind = 2
	case size <= 24:
		s.kind = 3
	case size <= 32:
		s.kind = 4
	case size <= 40:
		s.kind = 5
	default:
		s.kind = 6
	}
}

// Parts travel as numbers. counted tells the heap of the pointers that a value has got that way, and hold keeps other
// goroutines away while only the block has them.
func counted(t *abi.Type, at unsafe.Pointer)
func hold(more int32)

func copypart(to, from unsafe.Pointer, size uintptr) {
	switch size {
	case 1:
		*(*uint8)(to) = *(*uint8)(from)
	case 2:
		*(*uint16)(to) = *(*uint16)(from)
	case 4:
		*(*uint32)(to) = *(*uint32)(from)
	default:
		*(*uint64)(to) = *(*uint64)(from)
	}
}

// callany calls code with a closure or with a receiver. `rows` has the addresses of the arguments and of the results.
func callany(t *funcType, code, context unsafe.Pointer, rows []unsafe.Pointer, receiver bool) {
	s := shapeof(t, receiver)
	words, row := uintptr(0), 0
	if s.stack > 0 {
		words, row = 16, 1
	}
	if s.stack > 16*8 {
		words, row = 128, 2
	}
	if s.stack > 128*8 {
		panic("reflect: pcc has no call with so many arguments as " + stringFor(&t.Type))
	}
	memory := make([]uintptr, blockStack/8+words)
	block := unsafe.Pointer(&memory[0])
	var out unsafe.Pointer
	if s.memory {
		kept := make([]uintptr, s.size/8+1)
		out = unsafe.Pointer(&kept[0])
		*(*uintptr)(unsafe.Add(block, s.out)) = uintptr(out)
	}
	*(*uintptr)(unsafe.Add(block, s.context)) = uintptr(context)
	for i, found := range s.given {
		if _, registers := partsof(t.In(i)); !registers {
			*(*uintptr)(unsafe.Add(block, found[0].to)) = uintptr(rows[i])
			continue
		}
		for _, one := range found {
			copypart(unsafe.Add(block, one.to), unsafe.Add(rows[i], one.from), one.size)
		}
	}
	if s.kind > 2 {
		row += 6
	} else {
		row += 3 * s.kind
	}
	callblock(*(*unsafe.Pointer)(unsafe.Add(callsofany, 8*row)), code, block)
	hold(1)
	for i, found := range s.results {
		to, one := rows[len(s.given)+i], t.Out(i)
		if s.memory {
			typedmemmove(one, to, unsafe.Add(out, s.offsets[i]))
			typedmemclr(one, unsafe.Add(out, s.offsets[i]))
			continue
		}
		typedmemclr(one, to)
		for _, part := range found {
			copypart(unsafe.Add(to, part.from), unsafe.Add(block, part.to), part.size)
		}
		counted(one, to)
	}
	hold(-1)
	runtime.KeepAlive(context)
}

// anystub is the code for a function that MakeFunc makes.
func anystub(t *funcType) unsafe.Pointer {
	s := shapeof(t, false)
	at := s.context / 8
	if s.context >= blockStack {
		at = 8 + (s.context-blockStack)/8
	}
	if at >= 8+blockLast {
		panic("reflect: pcc makes no function with so many arguments as " + stringFor(&t.Type))
	}
	return *(*unsafe.Pointer)(unsafe.Add(stubsofany, 8*(uintptr(s.kind)*(8+blockLast)+at)))
}

// calledany is what the functions of anystubs call. The block has the registers, and `stack` what was on the stack.
func calledany(context, block, stack unsafe.Pointer) {
	t := (*madefunc)(context).ftyp
	s := shapeof(t, false)
	at := func(place uintptr) unsafe.Pointer {
		if place >= blockStack {
			return unsafe.Add(stack, place-blockStack)
		}
		return unsafe.Add(block, place)
	}
	rows := make([]unsafe.Pointer, len(s.given)+len(s.results)+1)
	for i, found := range s.given {
		one := t.In(i)
		if _, registers := partsof(one); !registers {
			rows[i] = *(*unsafe.Pointer)(at(found[0].to))
			continue
		}
		rows[i] = unsafe_New(one)
		for _, part := range found {
			copypart(unsafe.Add(rows[i], part.from), at(part.to), part.size)
		}
		counted(one, rows[i])
	}
	for i := range s.results {
		rows[len(s.given)+i] = unsafe_New(t.Out(i))
	}
	var out unsafe.Pointer
	if s.memory {
		out = *(*unsafe.Pointer)(at(s.out))
	}
	calledstub(context, unsafe.Pointer(&rows[0]))
	for i, found := range s.results {
		from := rows[len(s.given)+i]
		if s.memory {
			typedmemmove(t.Out(i), unsafe.Add(out, s.offsets[i]), from)
			continue
		}
		for _, one := range found {
			copypart(at(one.to), unsafe.Add(from, one.from), one.size)
		}
	}
}
