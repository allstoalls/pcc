package main

// Language features without packages.

type Shape interface {
	Area() float64
	Name() string
}
type Square struct{ side float64 }
type Circle struct {
	r    float64
	tags []string
}

func (s Square) Area() float64  { return s.side * s.side }
func (s Square) Name() string   { return "square" }
func (c *Circle) Area() float64 { return 3 * c.r * c.r }
func (c *Circle) Name() string  { return "circle" }

type Base struct{ id int }

func (b *Base) SetID(n int) { b.id = n }
func (b Base) ID() int      { return b.id }

type Derived struct {
	Base
	name string
}

type Number interface{ ~int | ~int64 | ~float64 }

func Sum[T Number](xs ...T) (total T) {
	for _, x := range xs {
		total += x
	}
	return
}

type Stack[T any] struct{ items []T }

func (s *Stack[T]) Push(x T) { s.items = append(s.items, x) }
func (s *Stack[T]) Pop() (T, bool) {
	var zero T
	if len(s.items) == 0 {
		return zero, false
	}
	x := s.items[len(s.items)-1]
	s.items = s.items[:len(s.items)-1]
	return x, true
}

func divide(a, b int) (q int, err error) {
	defer func() {
		if r := recover(); r != nil {
			err = r.(error)
			q = -1
		}
	}()
	return a / b, nil
}

func deferOrder() {
	for i := 0; i < 3; i++ {
		defer println("deferred", i)
	}
	println("body")
}

func counter() func() int {
	n := 0
	return func() int { n++; return n }
}

func classify(x any) string {
	switch v := x.(type) {
	case nil:
		return "nil"
	case int:
		if v > 10 {
			return "big int"
		}
		return "int"
	case string:
		return "string " + v
	case []int:
		return "slice"
	case error:
		return "error " + v.Error()
	case Shape:
		return "shape " + v.Name()
	case func() int:
		return "func"
	}
	return "other"
}

type myErr struct{ code int }

func (e myErr) Error() string { return "my error" }

const (
	A = iota * 10
	B
	C
	_
	D
)

type Weekday int

func (d Weekday) String() string { return [...]string{"Sun", "Mon", "Tue"}[d] }

func seq(n int) func(func(int, string) bool) {
	return func(yield func(int, string) bool) {
		for i := 0; i < n; i++ {
			if !yield(i, "v") {
				println("stopped")
				return
			}
		}
	}
}

func find(n int) int {
	for i := range seq(10) {
		if i == n {
			return i * 100
		}
	}
	return -1
}

func main() {
	shapes := []Shape{Square{2}, &Circle{r: 1}}
	for i, s := range shapes {
		println(i, s.Name(), int(s.Area()))
	}
	d := Derived{Base{1}, "d"}
	d.SetID(7)
	println(d.ID(), d.name)
	f := d.SetID
	f(9)
	g := Base.ID
	println(d.id, g(d.Base))
	println(Sum(1, 2, 3), int(Sum(1.5, 2.5)))
	var st Stack[string]
	st.Push("a")
	st.Push("b")
	x, ok := st.Pop()
	println(x, ok, len(st.items))
	q, err := divide(7, 2)
	println(q, err == nil)
	q, err = divide(7, 0)
	println(q, err.Error())
	deferOrder()
	c := counter()
	c()
	println(c(), c())
	for _, v := range []any{nil, 3, 30, "s", []int{1}, myErr{2}, Square{1}, c, 2.5} {
		println(classify(v))
	}
	println(A, B, C, D, Weekday(1).String())
	m := map[string]int{"one": 1, "two": 2, "three": 3}
	m["four"] = 4
	delete(m, "one")
	total := 0
	for k, v := range m {
		total += v * len(k)
	}
	v, has := m["one"]
	println(len(m), total, v, has)
	arr := [5]int{1, 2, 3}
	sl := arr[1:3]
	sl = append(sl, 99)
	println(len(sl), cap(sl), arr[3])
	sl = append(sl, 5, 6, 7)
	sl[0] = 1000
	println(arr[1], len(sl), cap(sl) >= 6)
	for i, r := range "aé漢" {
		println(i, r)
	}
	bs := []byte("hey")
	bs[0] = 'H'
	println(string(bs), string(rune(0x6f22)))
outer:
	for i := 0; i < 3; i++ {
		for j := 0; j < 3; j++ {
			if j == 2 {
				continue outer
			}
			if i == 2 {
				break outer
			}
			println(i, j)
		}
	}
	println(find(3), find(20))
	for i, s := range seq(5) {
		if i == 2 {
			break
		}
		println(i, s)
	}
	switch {
	case total > 1000:
		println("big")
	case total > 0:
		println("small")
		fallthrough
	default:
		println("fell")
	}
	var fs []func() int
	for i := 0; i < 3; i++ {
		fs = append(fs, func() int { return i * i })
	}
	println(fs[0](), fs[1](), fs[2]())
	var u8 uint8 = 250
	u8 += 10
	var i8 int8 = -128
	i8--
	println(u8, i8, -7/2, -7%2, 7&^5, 1<<10>>3, uint32(1)<<31)
	z := complex(1, 2) * complex(3, -1)
	println(int(real(z)), int(imag(z)), min(3, 1, 2), max(2.5, 1) == 2.5)
	type pt struct{ x, y int }
	pm := map[pt]string{{1, 2}: "a"}
	println(pm[pt{1, 2}], pt{1, 2} == pt{1, 2}, any(pt{1, 2}) == any(pt{1, 3}))
	func() {
		defer func() { println("recovered", recover().(error).Error()) }()
		var np *Derived
		println(np.name)
	}()
	func() {
		defer func() { println("recovered", recover().(error).Error()) }()
		i := 5
		println(arr[i:][0], sl[i+20])
	}()
	func() {
		defer func() { println("recovered", recover().(error).Error()) }()
		var s Shape = Square{1}
		println(s.(*Circle).r)
	}()
	clear(m)
	println(len(m), copy(bs, "xyz"), string(bs))
}
