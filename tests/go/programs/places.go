package main

// What the places of a statement name is found before any of them changes, and values of every size go there.

import "fmt"

type out struct {
	d   *int
	b   []byte
	err error
}
type state struct {
	out
	c   chan out
	all map[string]out
	n   [2]out
}

func (s *state) next(wait bool) (ok bool) {
	if wait {
		s.out, ok = <-s.c
	} else {
		select {
		case s.out, ok = <-s.c:
		default:
			return false
		}
	}
	return ok
}
func give() (o out, err error) { return out{b: []byte("g")}, nil }

func main() {
	s := &state{c: make(chan out, 3), all: map[string]out{"x": {b: []byte("m")}}}
	s.c <- out{b: []byte("a")}
	s.c <- out{b: []byte("b"), err: fmt.Errorf("e")}
	fmt.Println(s.next(true), string(s.b), s.err)
	fmt.Println(s.next(false), string(s.b), s.err)
	fmt.Println(s.next(false), string(s.b), s.err)
	close(s.c)
	fmt.Println(s.next(false), string(s.b), s.err)
	fmt.Println(s.next(true), string(s.b), s.err)
	var ok bool
	s.out, ok = s.all["x"]
	fmt.Println(ok, string(s.b))
	s.n[1], ok = s.all["y"]
	fmt.Println(ok, string(s.n[1].b))
	var i any = s.out
	s.n[0], ok = i.(out)
	fmt.Println(ok, string(s.n[0].b))
	s.n[1], s.err = give()
	s.n[0], s.n[1] = s.n[1], s.n[0]
	fmt.Println(string(s.n[0].b), string(s.n[1].b))
	places()
}

// What the places of a range clause or of a select case name is found before any of them changes.
func places() {
	i, a := 2, [3]int{}
	for i, a[i] = range []int{7, 8, 9} {
		fmt.Println(i, a)
	}
	l := []int{5, 6, 7}
	for l[0], l[1] = range l {
		fmt.Println(l)
	}
	o := []out{{b: []byte("1")}, {b: []byte("2")}}
	var n [2]int
	k := 1
	for n[k], o[0] = range o {
		k = 0
		fmt.Println(n, string(o[0].b), string(o[1].b))
	}
	var r [3]rune
	for i, r[i%3] = range "a\u00e9z" {
		fmt.Println(i, r)
	}
	m := map[int]int{1: 2}
	for i, a[i%3] = range m {
		fmt.Println(i, a)
	}
	c := make(chan int, 2)
	c <- 1
	c <- 0
	i = 0
	var seen [2]bool
	for range 2 {
		select {
		case i, seen[i] = <-c:
			fmt.Println(i, seen)
		}
	}
}
