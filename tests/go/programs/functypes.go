// Calls and functions of types that the program makes while it runs.
package main

import (
	"errors"
	"fmt"
	"reflect"
	"runtime"
)

type (
	empty struct{}
	pair  struct {
		A int8
		B float32
	}
	four struct {
		A, B int32
		C, D uint16
	}
	floats struct{ X, Y, Z float64 }
	large  struct {
		Name  string
		Parts [3]int
		Last  float32
	}
	nested struct {
		P pair
		E empty
		B bool
	}
	shape interface{ Area() float64 }
	box   struct{ W, H float64 }
)

func (b box) Area() float64 { return b.W * b.H }

func values() []any {
	return []any{true, int8(-3), uint16(65000), int32(-70000), uint64(1) << 63, float32(1.5), 2.25, complex64(complex(1, -2)),
		complex(3, 4), "text", []int{1, 2, 3}, map[string]int{"a": 1}, &box{2, 3}, box{4, 5}, pair{-1, 0.5}, four{1, -2, 3, 4},
		floats{1, 2, 3}, large{"large", [3]int{7, 8, 9}, 0.25}, nested{pair{5, 6}, empty{}, true}, empty{}, [0]int{},
		[2]int16{11, 12}, errors.New("an error"), struct{ P *int }{nil}, uintptr(9), func() int { return 42 }}
}

func shown(list []reflect.Value) string {
	text := ""
	for _, v := range list {
		x := v.Interface()
		switch y := x.(type) {
		case *box:
			text += fmt.Sprint("&", *y)
		case func() int:
			text += fmt.Sprint("func ", y())
		default:
			text += fmt.Sprintf("%T:%v", x, x)
		}
		text += " "
	}
	return text
}

// both makes a function of a type made here, and calls it by reflection and through a function of a known type.
func both(in, out []any) {
	types := func(list []any) (found []reflect.Type) {
		for _, x := range list {
			found = append(found, reflect.TypeOf(x))
		}
		return
	}
	// A last type that no other function has makes the type of the function new to the compiler.
	fresh := reflect.StructOf([]reflect.StructField{{Name: "Fresh", Type: reflect.TypeOf(0), Tag: reflect.StructTag(fmt.Sprint(len(in), len(out)))}})
	t := reflect.FuncOf(append(types(in), fresh), types(out), false)
	heard := ""
	f := reflect.MakeFunc(t, func(given []reflect.Value) (results []reflect.Value) {
		runtime.GC()
		heard = shown(given[:len(in)]) + fmt.Sprint(given[len(in)].Field(0).Int())
		for _, x := range out {
			results = append(results, reflect.ValueOf(x))
		}
		return
	})
	var given []reflect.Value
	for _, x := range in {
		given = append(given, reflect.ValueOf(x))
	}
	last := reflect.New(fresh).Elem()
	last.Field(0).SetInt(int64(len(in)*100 + len(out)))
	results := f.Call(append(given, last))
	fmt.Println(len(in), len(out), heard, "->", shown(results))
}

// known takes its address as a value of a type of the compiler, and a call through the same type made here must agree.
func known(a int8, b float32, c string, d bool, e large, f float64, g [2]int16, h uint8, i uint16, j int64, k float32, l uint8, m error,
	n uint8) (string, float64, error) {
	return fmt.Sprint(a, b, c, d, e, f, g, h, i, j, k, l, m, n), f * 2, m
}

type owner struct{ dependency int }

func main() {
	all := values()
	for i := range all {
		both(all[i:i+1], all[i:i+1])
		both(all[:i], nil)
		both(nil, all[:min(i, 12)])
		if i >= 2 {
			both(all[i-2:i+1], all[i-2:i+1])
		}
	}
	for _, out := range [][]any{{1.5, 2.5}, {float32(1), float32(2), float32(3), float32(4)}, {1.0, 2.0, 3.0, 4.0, 5.0},
		{float32(1), 2.0}, {1, 2.0}, {int8(1), int16(2), int32(3), int8(4)}, {int32(1), int32(2), int32(3), int32(4), int32(5)},
		{int32(1), int32(2), int32(3), int32(4), int32(5), float32(6)}, {"a", "b", "c"}, {"a", "b", "c", 1}, {1, 2, 3, int8(4)}, {int8(1), 2}} {
		both([]any{1, 2, 3, 4, 5, 6, 7, int8(8), int8(9), int32(10), int8(11), 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, float32(9), 10.0}, out)
	}

	// Types of the compiler with functions of types made here, and the reverse.
	t := reflect.TypeOf(known)
	var in, out []reflect.Type
	for i := range t.NumIn() {
		in = append(in, t.In(i))
	}
	for i := range t.NumOut() {
		out = append(out, t.Out(i))
	}
	fmt.Println(reflect.FuncOf(in, out, false) == t)

	// What injectors of dependencies do: the results of a constructor become one structure.
	make1 := func(p struct{ N int }) (*owner, error) { return &owner{p.N}, nil }
	kind := reflect.TypeOf(make1)
	result := reflect.StructOf([]reflect.StructField{{Name: "Field0", Type: kind.Out(0), Tag: `name:"own"`}})
	made := reflect.MakeFunc(reflect.FuncOf([]reflect.Type{kind.In(0)}, []reflect.Type{result, kind.Out(1)}, false),
		func(given []reflect.Value) []reflect.Value {
			found := reflect.ValueOf(make1).Call(given)
			row := reflect.New(result).Elem()
			row.Field(0).Set(found[0])
			return []reflect.Value{row, found[1]}
		})
	found := made.Call([]reflect.Value{reflect.ValueOf(struct{ N int }{5})})
	fmt.Println(made.Type(), found[0].Field(0).Interface().(*owner).dependency, found[1].IsNil())

	// Interfaces, a variable number of arguments, and a panic that passes the function.
	area := reflect.FuncOf([]reflect.Type{reflect.TypeFor[shape](), result}, []reflect.Type{reflect.TypeOf(0.0)}, false)
	g := reflect.MakeFunc(area, func(given []reflect.Value) []reflect.Value {
		return []reflect.Value{reflect.ValueOf(given[0].Interface().(shape).Area())}
	})
	fmt.Println(g.Call([]reflect.Value{reflect.ValueOf(box{3, 4}), reflect.Zero(result)})[0])
	many := reflect.FuncOf([]reflect.Type{result, reflect.TypeOf([]string{})}, []reflect.Type{reflect.TypeOf(0)}, true)
	h := reflect.MakeFunc(many, func(given []reflect.Value) []reflect.Value {
		if given[1].Len() == 0 {
			panic("nothing given")
		}
		return []reflect.Value{reflect.ValueOf(given[1].Len())}
	})
	fmt.Println(many, h.Call([]reflect.Value{reflect.Zero(result), reflect.ValueOf("a"), reflect.ValueOf("b")})[0])
	func() {
		defer func() { fmt.Println("recovered:", recover()) }()
		h.Call([]reflect.Value{reflect.Zero(result)})
	}()

	// The value of such a function type goes through an interface and a channel like any other.
	queue := reflect.MakeChan(reflect.ChanOf(reflect.BothDir, area), 1)
	queue.Send(g)
	x, _ := queue.Recv()
	fmt.Println(reflect.ValueOf(x.Interface()).Call([]reflect.Value{reflect.ValueOf(box{5, 6}), reflect.Zero(result)})[0])
}
