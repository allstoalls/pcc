// What an expression reads before and after the calls in it. The language leaves this open; programs rely on the order
// of the official compiler, where calls, receive operations and a few others come first and variables are read late.
package main

import (
	"errors"
	"fmt"
	"strings"
)

type id [16]byte
type large struct {
	A, B, C, D, E int
}
type pair struct{ X, Y int }
type row struct {
	N int
	P *pair
	S []int
	L large
}
type shape interface{ Area() int }

func (p pair) Area() int       { return p.X * p.Y }
func (p *pair) Move(d int) int { p.X += d; return p.X }
func (l large) Sum() int       { return l.A + l.B + l.C + l.D + l.E }

var global = 1

func set[T any](p *T, v T) T { old := *p; *p = v; return old }
func bump(p *int) int        { *p += 10; return *p }
func five(b *byte, u *uint16) int {
	*b, *u = 5, 5
	return 0
}
func bumpGlobal() int           { global *= 2; return global }
func fill(p *id) error          { p[0], p[15] = 7, 9; return nil }
func fails(p *int) (int, error) { *p++; return *p, errors.New("no") }
func three(a, b, c int) string  { return fmt.Sprint(a, b, c) }
func anything(list ...any) string {
	return fmt.Sprint(list...)
}

func parsed() (v id, err error) { return v, fill(&v) }
func plain() (int, int)         { x := 1; return x, bump(&x) }
func twice() (int, int, int)    { x := 1; return x, bump(&x), x }
func added() (int, int)         { x := 1; return x + 1, bump(&x) }
func field() (int, large, int)  { l := large{A: 1}; return l.A, l, bump(&l.A) }
func through() (int, int)       { x := 1; p := &x; return *p, bump(p) }
func text() (string, string)    { s := "old"; return s, set(&s, "new") }
func sliced() ([]int, int)      { s := []int{1, 2}; return s[:1], len(set(&s, nil)) }
func element() (int, int)       { s := []int{1, 2}; return s[0], bump(&s[0]) }
func logical() (bool, int)      { x := 1; return x == 1 && x < 5, bump(&x) }
func compared() (bool, int)     { x := 1; return x == 1, bump(&x) }
func mapped() (int, int) {
	m := map[string]int{"a": 1}
	return m["a"], func() int { m["a"] = 5; return 0 }()
}
func converted() (any, any, int) {
	x, p := 1, pair{1, 2}
	return x, p, bump(&x) + set(&p, pair{3, 4}).X
}
func asserted() (int, any)  { var a any = 1; return a.(int), set(&a, any(2)) }
func pointer() (*pair, int) { p := &pair{1, 2}; q := p; return p, set(&p, &pair{5, 6}).X + q.X }
func function() (int, int) {
	f := func() int { return 1 }
	g := f
	return f(), func() int { f = nil; return g() }()
}
func literal() (pair, [2]int, int)  { x := 1; return pair{x, 2}, [2]int{x, x}, bump(&x) }
func closure() (func() int, int)    { x := 1; return func() int { return x }, bump(&x) }
func negative() (int, int, float64) { x := 1; return -x, bump(&x), float64(x) }
func array() (int, [3]int, int) {
	a := [3]int{1, 2, 3}
	i := 0
	return a[i], a, bump(&a[0]) + set(&i, 2)
}
func named() (x int, y int) {
	x = 1
	return 5, func() int { return x }()
}
func deferred() (x int, err error) {
	defer func() { x *= 2 }()
	x = 1
	return x, func() error { x = 20; return nil }()
}

func main() {
	fmt.Println(parsed())
	fmt.Println(plain())
	fmt.Println(twice())
	fmt.Println(added())
	fmt.Println(field())
	fmt.Println(through())
	fmt.Println(text())
	fmt.Println(sliced())
	fmt.Println(element())
	fmt.Println(logical())
	fmt.Println(compared())
	fmt.Println(mapped())
	fmt.Println(converted())
	fmt.Println(asserted())
	fmt.Println(pointer())
	fmt.Println(function())
	fmt.Println(literal())
	f, n := closure()
	fmt.Println(f(), n)
	fmt.Println(negative())
	fmt.Println(array())
	fmt.Println(named())
	fmt.Println(deferred())

	// Arguments, operands and receivers.
	x := 1
	fmt.Println(three(x, bump(&x), x))
	fmt.Println(three(x+1, 0, bump(&x)+x))
	fmt.Println(anything(x, bump(&x), x))
	y := x + bump(&x)
	fmt.Println(y, x)
	y = x*2 + bump(&x)*x
	fmt.Println(y, x)
	fmt.Println(global+bumpGlobal(), bumpGlobal()+global, global)
	s := "a"
	fmt.Println(s + set(&s, "b") + s + strings.ToUpper(s))
	p := pair{1, 2}
	fmt.Println(p.Area() + p.Move(3) + p.Area())
	fmt.Println(p.X, p.Move(1), p.X, p)
	l := large{1, 2, 3, 4, 5}
	fmt.Println(l.Sum(), l.A, set(&l, large{}).B, l.Sum(), l)
	var sh shape = p
	area := sh.Area() + set(&sh, shape(pair{10, 10})).Area() + sh.Area()
	fmt.Println(area)
	m := p.Area
	fmt.Println(set(&p, pair{}).X, m(), p)
	b, u := byte(1), uint16(1)
	fmt.Println(b, u, five(&b, &u), b, u)
	fmt.Println(any(pair{x, 2}), any(x+1), any(large{A: x}) == any(large{}), x > 20, bump(&x), pair{x, 2})
	fmt.Println(pair{x, 2} == pair{11, 2}, [2]int{x, x} == [2]int{21, 21}, uint8(x), int64(x), complex(float64(x), 0), bump(&x))

	// Assignments: the place, and the old value of an operation.
	list, i := []int{0, 0, 0, 0}, 0
	list[i] = set(&i, 2) + 5
	fmt.Println(list, i)
	list[i], i = bump(&list[3]), 1
	fmt.Println(list, i)
	x = 1
	x += bump(&x)
	fmt.Println(x)
	x = x + bump(&x)
	fmt.Println(x)
	global += bumpGlobal()
	fmt.Println(global)
	list[i] += func() int { list[1] = 100; i = 0; return 1 }()
	fmt.Println(list, i)
	r := row{N: 1, P: &pair{1, 1}, S: []int{1, 2, 3}}
	r.P.X = func() int { r.P = &pair{7, 7}; return 3 }()
	fmt.Println(*r.P, r.N)
	r.N, r.S[r.N] = func() int { r.N = 2; return 0 }(), 50
	fmt.Println(r.N, r.S)
	a, c := x, bump(&x)
	fmt.Println(a, c, x)
	a, c = c, a
	fmt.Println(a, c)
	table := map[string]int{"k": 1}
	table["k"] += func() int { table["k"] = 10; return 1 }()
	fmt.Println(table)
	key := "k"
	table[key] = len(set(&key, "other"))
	fmt.Println(table, key)
	v, err := fails(&x)
	fmt.Println(v, err, x)

	// Values in literals, sends, receives, comparisons and conditions.
	ch := make(chan int, 3)
	ch <- x + bump(&x)
	ch <- 5
	fmt.Println(x, <-ch, x, <-ch)
	fmt.Println([]int{x, bump(&x), x}, map[int]int{x: bump(&x)}, row{N: x, P: &pair{bump(&x), x}}.N, pair{x, bump(&x)})
	if x == bump(&x) {
		fmt.Println("read late")
	}
	if x > 0 && x != bump(&x) || x == 0 {
		fmt.Println("read early")
	}
	switch x + bump(&x) {
	case 2 * x:
		fmt.Println("late")
	case 2*x - 10:
		fmt.Println("early")
	}
	for i, n := x, bump(&x); i < n; i += 5 {
		fmt.Println(i, n)
	}
	fmt.Println(min(x, bump(&x)), max(x, 1), bump(&x), len(list[:i]), append(list[:1], x, bump(&x)))
	fmt.Printf("%q %v %v %v %v\n", string([]byte{byte(x), 65}), bump(&x) > 0, []byte(s), set(&s, "changed"), s)
	var any1 any = x
	fmt.Println(any1 == any(x), bump(&x), any1.(int), any1 == any(x))
	fmt.Println(func() (string, int) { return fmt.Sprint(x), bump(&x) }())
	defer fmt.Println("deferred", x, bump(&x), x)
	defer three(x, bump(&x), x)
	q := &pair{1, 1}
	fmt.Println(q.X, q.Move(1), (*q).X, *q, q.Area(), set(&q, &pair{9, 9}).X, q.X)
	w := [2]large{{A: 1}, {A: 2}}
	k := 0
	fmt.Println(w[k].A, set(&k, 1), w[k].A, w[k], set(&w[1], large{A: 5}).A, w[k])
}
