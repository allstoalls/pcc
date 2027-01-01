package main

import (
	"errors"
	"fmt"
	"os"
	"sort"
	"strconv"
	"strings"
)

type P struct {
	X, Y int
	N    string
	In   *P
	m    map[string]int
}
type T struct{ error }

func (p P) String() string { return "P(" + strconv.Itoa(p.X) + ")" }

type plain struct {
	A int
	B []string
	C map[string]float64
}

var ErrX = errors.New("x failed")

func main() {
	fmt.Println("hello", 42, 3.5, true, nil, 'a', []int{1, 2}, map[string]int{"b": 2, "a": 1})
	fmt.Printf("%d %5d|%-5d|%05d %x %X %o %b %c %q %U\n", 1, 2, 3, 4, 255, 255, 8, 5, 'x', 'y', 'z')
	fmt.Printf("%s %q %v %+v %#v %T\n", "s", "q\n", P{1, 2, "n", nil, nil}, plain{1, []string{"a"}, nil}, plain{1, nil, map[string]float64{"k": 1.5}}, plain{})
	fmt.Printf("%f %.2f %e %g %8.3f|%v %v\n", 1.5, 2.345, 12345.678, 1e21, 3.14159, 1e6, float32(0.1))
	fmt.Printf("%t %p %v %d%%\n", true, nil, &plain{A: 1}, 50)
	fmt.Printf("%!|%d\n", "bad")
	err := fmt.Errorf("wrap: %w", ErrX)
	fmt.Println(err, errors.Is(err, ErrX), errors.Unwrap(err) == ErrX)
	xs := []string{"pear", "apple", "fig"}
	sort.Strings(xs)
	fmt.Println(xs, strings.Join(xs, "-"), strings.Split("a,b,c", ","), strings.ToUpper("abc"), strings.Repeat("ab", 3))
	sort.Slice(xs, func(i, j int) bool { return len(xs[i]) < len(xs[j]) })
	fmt.Println(xs, strings.Fields(" a  b "), strings.Replace("aaa", "a", "b", 2), strings.Contains("hello", "ell"), strings.Index("chicken", "ken"))
	n, err := strconv.Atoi("12x")
	fmt.Println(n, err)
	f, _ := strconv.ParseFloat("1.25e3", 64)
	fmt.Println(f, strconv.Quote("hi\t"), strconv.FormatInt(-255, 16))
	var sb strings.Builder
	for i := range 3 {
		fmt.Fprintf(&sb, "%d;", i)
	}
	fmt.Println(sb.String(), sb.Len())
	fmt.Fprintln(os.Stderr, "to stderr")
	var a, b int
	k, err := fmt.Sscanf("10 20", "%d %d", &a, &b)
	fmt.Println(k, err, a+b)
	fmt.Println(len(os.Args), os.Getenv("NOPE") == "")
	if _, err := os.Open("/nonexistent/file"); err != nil {
		fmt.Println(err, errors.Is(err, os.ErrNotExist))
	}
	var pe *os.PathError
	_, err = os.ReadFile("/nope")
	fmt.Println(errors.As(err, &pe), pe.Op, pe.Path)
	defer fmt.Println("deferred")
	os.WriteFile(os.Args[0]+".txt", []byte("data\n"), 0o644)
	data, err := os.ReadFile(os.Args[0] + ".txt")
	fmt.Printf("%q %v\n", data, err)
	os.Remove(os.Args[0] + ".txt")
}
