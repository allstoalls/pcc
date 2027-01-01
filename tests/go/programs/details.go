package main

// Cases that larger programs brought up.

import (
	"errors"
	"fmt"
	"os"
	"reflect"
	"runtime/debug"
	"strings"
)

// One call gives all arguments of a predeclared function.

var calls int

func two() (int, int)                  { calls++; return 7, 3 }
func bytes() ([]byte, string)          { calls++; return make([]byte, 3), "hello" }
func grow() ([]int, int, int)          { calls++; return []int{1}, 2, 3 }
func remove() (map[string]int, string) { calls++; return shared, "a" }
func floats() (float64, float64)       { return 1, 2 }

var shared = map[string]int{"a": 1, "b": 2}
var first = min(two())

func later() {
	defer println(two())
	defer delete(remove())
	println("in", len(shared))
}

// Names that are not exported keep their package where reflect compares them.

type hidden interface{ inside() string }
type other interface{ outside() string }
type holder struct {
	visible int
	Shown   string `json:"shown"`
	inner   *holder
}

func (holder) inside() string { return "inside" }

func names() {
	t := reflect.TypeOf(holder{})
	for _, i := range []reflect.Type{reflect.TypeFor[hidden](), reflect.TypeFor[other](), reflect.TypeFor[fmt.Stringer]()} {
		fmt.Println(i, t.Implements(i), i.Method(0).Name, i.Method(0).PkgPath)
	}
	for i := range t.NumField() {
		f := t.Field(i)
		fmt.Println(f.Name, f.PkgPath, f.Tag.Get("json"), f.IsExported())
	}
	same := reflect.StructOf([]reflect.StructField{{Name: "A", Type: reflect.TypeFor[int]()}})
	fmt.Println(t.PkgPath(), t)
	fmt.Println(same, errors.As(fmt.Errorf("w: %w", &os.PathError{Op: "o", Path: "p", Err: os.ErrExist}), new(*os.PathError)))
}

// The call of a nil function is a fault of its caller.

func nothing() {
	defer func() {
		fmt.Println(recover())
		for _, line := range strings.Split(string(debug.Stack()), "\n") {
			if i := strings.Index(line, "main.go:"); i >= 0 {
				fmt.Println(strings.Fields(line[i:])[0])
			}
		}
	}()
	var f func(int) int
	fmt.Println(f(3))
}

func main() {
	fmt.Println(min(two()), max(two()), first, calls)
	fmt.Println(copy(bytes()), append(grow()), calls)
	later()
	fmt.Println(len(shared), calls, complex(floats()))
	names()
	nothing()
}
