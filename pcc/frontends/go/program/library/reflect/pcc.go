// Calls of functions whose type is known only while the program runs. The compiler writes three functions for each
// type of function; see `adapters` of the compiler.

package reflect

import (
	"internal/abi"
	"unsafe"
)

// calladapter calls `adapter(code, context, memory)`. Written by the compiler.
func calladapter(adapter, code, context, memory unsafe.Pointer)

// adapters are the functions for a type: for calls, for calls with a receiver, and for functions made by MakeFunc.
func adapters(t *funcType) *[3]unsafe.Pointer {
	at := unsafe.Sizeof(*t) + uintptr(int(t.InCount)+t.NumOut())*8
	if t.TFlag&abi.TFlagUncommon != 0 {
		at += unsafe.Sizeof(uncommonType{})
	}
	return (*[3]unsafe.Pointer)(add(unsafe.Pointer(t), at, "the compiler puts them there"))
}

func (v Value) call(op string, in []Value) []Value {
	t := (*funcType)(unsafe.Pointer(v.typ()))
	var fn, context unsafe.Pointer
	method := v.flag&flagMethod != 0
	if method {
		_, t, fn = methodReceiver(op, v, int(v.flag)>>flagMethodShift)
		storeRcvr(v, unsafe.Pointer(&context))
	} else {
		if v.flag&flagIndir != 0 {
			fn = *(*unsafe.Pointer)(v.ptr)
		} else {
			fn = v.ptr
		}
		context = fn
	}
	if fn == nil {
		panic("reflect.Value.Call: call of nil function")
	}
	slices, variadic, n := op == "CallSlice", t.IsVariadic(), t.NumIn()
	if slices && !variadic {
		panic("reflect: CallSlice of non-variadic function")
	}
	if !slices && variadic {
		n--
	}
	if len(in) < n {
		panic("reflect: " + op + " with too few input arguments")
	}
	if len(in) > n && (slices || !variadic) {
		panic("reflect: " + op + " with too many input arguments")
	}
	for _, x := range in {
		if x.Kind() == Invalid {
			panic("reflect: " + op + " using zero Value argument")
		}
	}
	for i := 0; i < n; i++ {
		if have, want := in[i].Type(), t.In(i); !have.AssignableTo(toRType(want)) {
			panic("reflect: " + op + " using " + have.String() + " as type " + stringFor(want))
		}
	}
	if !slices && variadic {
		m := len(in) - n
		rest := MakeSlice(toRType(t.In(n)), m, m)
		elem := toRType(t.In(n)).Elem()
		for i := 0; i < m; i++ {
			x := in[n+i]
			if have := x.Type(); !have.AssignableTo(elem) {
				panic("reflect: cannot use " + have.String() + " as type " + elem.String() + " in " + op)
			}
			rest.Index(i).Set(x)
		}
		in = append(append(make([]Value, 0, n+1), in[:n]...), rest)
	}
	memory := make([]unsafe.Pointer, len(in)+t.NumOut()+1)
	for i, x := range in {
		x.mustBeExported()
		want := t.In(i)
		x = x.assignTo("reflect.Value.Call", want, nil)
		if x.flag&flagIndir != 0 {
			memory[i] = x.ptr
		} else {
			word := new(unsafe.Pointer)
			*word = x.ptr
			memory[i] = unsafe.Pointer(word)
		}
	}
	out := make([]Value, t.NumOut())
	for i := range out {
		memory[len(in)+i] = unsafe_New(t.Out(i))
	}
	way := adapters(t)[0]
	if method {
		way = adapters(t)[1]
	}
	if way == nil {
		callany(t, *(*unsafe.Pointer)(fn), context, memory, method)
	} else {
		calladapter(way, *(*unsafe.Pointer)(fn), context, unsafe.Pointer(&memory[0]))
	}
	for i := range out {
		out[i] = held(t.Out(i), memory[len(in)+i])
	}
	return out
}

// held is the value of a type at an address that nobody else has.
func held(t *abi.Type, p unsafe.Pointer) Value {
	if t.Size() == 0 {
		return Zero(toRType(t))
	}
	if t.IsDirectIface() {
		return Value{t, *(*unsafe.Pointer)(p), flag(t.Kind())}
	}
	return Value{t, p, flagIndir | flag(t.Kind())}
}

type madefunc struct {
	code unsafe.Pointer
	ftyp *funcType
	fn   func([]Value) []Value
}

func made(t *funcType, fn func([]Value) []Value, f flag) Value {
	code := adapters(t)[2]
	if code == nil {
		code = anystub(t)
	}
	return Value{&t.Type, unsafe.Pointer(&madefunc{code, t, fn}), f | flag(Func)}
}

func MakeFunc(typ Type, fn func(args []Value) (results []Value)) Value {
	t := typ.common()
	if toType(t).Kind() != Func {
		panic("reflect: call of MakeFunc with non-Func type")
	}
	return made((*funcType)(unsafe.Pointer(t)), fn, 0)
}

func makeMethodValue(op string, v Value) Value {
	if v.flag&flagMethod == 0 {
		panic("reflect: internal error: invalid use of makeMethodValue")
	}
	t := (*funcType)(unsafe.Pointer(v.Type().(*rtype)))
	receiver := Value{v.typ(), v.ptr, v.flag&(flagRO|flagAddr|flagIndir) | flag(v.typ().Kind())}
	methodReceiver(op, receiver, int(v.flag)>>flagMethodShift)
	way := "Call"
	if t.IsVariadic() {
		way = "CallSlice"
	}
	bound := v
	return made(t, func(in []Value) []Value { return bound.call(way, in) }, v.flag&flagRO)
}

func makeFuncStub()    {}
func methodValueCall() {}

// calledstub is what a function of MakeFunc calls. `memory` has the addresses of the arguments and of the results.
func calledstub(context, memory unsafe.Pointer) {
	m := (*madefunc)(context)
	t, rows := m.ftyp, (*[1 << 16]unsafe.Pointer)(memory)
	in := make([]Value, t.NumIn())
	for i := range in {
		one := t.In(i)
		p := unsafe_New(one)
		typedmemmove(one, p, rows[i])
		in[i] = held(one, p)
	}
	out := m.fn(in)
	if len(out) != t.NumOut() {
		panic("reflect: wrong return count from function created by MakeFunc")
	}
	for i, x := range out {
		if x.typ() == nil {
			panic("reflect: function created by MakeFunc using " + funcName(m.fn) + " returned zero Value")
		}
		if x.flag&flagRO != 0 {
			panic("reflect: function created by MakeFunc using " + funcName(m.fn) + " returned value obtained from unexported field")
		}
		one := t.Out(i)
		x = x.assignTo("reflect.MakeFunc", one, nil)
		if p := rows[len(in)+i]; x.flag&flagIndir != 0 {
			typedmemmove(one, p, x.ptr)
		} else {
			*(*unsafe.Pointer)(p) = x.ptr
		}
	}
}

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
