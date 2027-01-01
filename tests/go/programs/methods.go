package main

// Methods with type parameters of their own (Go 1.27, https://go.dev/ref/spec#Method_declarations).

import (
	"cmp"
	"fmt"
	"math/rand/v2"
	"reflect"
	"strconv"
)

type T struct{ n int }

func (x T) m[P any](v P) (P, int)    { return v, x.n }
func (x *T) set[P ~int | ~int8](v P) { x.n = int(v) }
func (T) Only[_ any](v int) int      { return v + 1 }

type List[E any] []E

func (l List[E]) Map[F any](f func(E) F) (r List[F]) {
	for _, x := range l {
		r = append(r, f(x))
	}
	return
}
func (l List[E]) Fold[A, B any](start A, step func(A, E) A, end func(A) B) B {
	for _, x := range l {
		start = step(start, x)
	}
	return end(start)
}
func (l List[E]) With[P *E](p P) List[E] { return append(l[:len(l):len(l)], *p) }

type Converter[F any] interface{ convert(F) string }
type G[F any] struct{ f F }

func (g G[F]) Use[H Converter[F]](h H) string { return h.convert(g.f) }
func (g G[F]) Twice(f F) []F {
	return g.Pair[F](f, func(x F) F { return x })
}
func (g *G[F]) Pair[H any](f F, to func(F) H) []H { return []H{to(g.f), to(f)} }

type text struct{ base int }

func (t text) convert(i int) string { return strconv.FormatInt(int64(i), t.base) }

type Embedding struct {
	*T
	G[int]
	rest string
}

type only interface{ Only(int) int }
type small int8

type Tree[K cmp.Ordered, V any] struct {
	key         K
	value       V
	left, right *Tree[K, V]
}

func (t *Tree[K, V]) Put(key K, value V) *Tree[K, V] {
	switch {
	case t == nil:
		return &Tree[K, V]{key: key, value: value}
	case key < t.key:
		t.left = t.left.Put(key, value)
	default:
		t.right = t.right.Put(key, value)
	}
	return t
}
func (t *Tree[K, V]) Each[R any](f func(K, V) R) []R {
	if t == nil {
		return nil
	}
	return append(append(t.left.Each(f), f(t.key, t.value)), t.right.Each[R](f)...)
}

func apply[A, B any](f func(A) B, a A) B { return f(a) }

func main() {
	x := T{7}
	fmt.Println(x.m(2.5))
	fmt.Println(x.m[any]("s"))
	x.set(small(5))
	(&x).set[int](x.n * 2)
	value := x.m[string]
	expression := T.m[[]int]
	pointer := (*T).set[small]
	x.n = 1
	fmt.Println(value("bound"))
	fmt.Println(expression(x, []int{1}))
	pointer(&x, 3)
	fmt.Println(x, T.Only[bool](x, 4))
	var typed func(T, int) (int, int) = T.m
	var closed func(rune) (rune, int) = x.m
	fmt.Println(typed(x, 9))
	fmt.Println(closed('a'))

	l := List[string]{"foo", "foobar", "42"}
	lengths := l.Map(func(s string) int { return len(s) })
	fmt.Println(lengths, lengths.Map(strconv.Itoa), reflect.TypeOf(lengths.Map(strconv.Itoa)))
	fmt.Println(lengths.Fold(0.5, func(a float64, n int) float64 { return a + float64(n) }, func(a float64) string { return fmt.Sprint("sum ", a) }))
	six := 6
	fmt.Println(lengths.With(&six), len(lengths))
	var mapped func(List[string], func(string) bool) List[bool] = List[string].Map
	fmt.Println(mapped(l, func(s string) bool { return s > "foo" }))

	e := Embedding{T: &T{3}, G: G[int]{255}, rest: "r"}
	fmt.Println(e.m('x'))
	e.set(4)
	fmt.Println(e.Use(text{16}), e.Use[text](text{2}), e.T.n, e.Twice(1), e.Pair(1, strconv.Itoa))
	fmt.Println(apply(e.Use[text], text{8}), Embedding.Use[text](e, text{10}))

	_, is := any(x).(only)
	fmt.Println(is, reflect.TypeOf(x).NumMethod(), reflect.TypeOf(l).NumMethod(), reflect.TypeFor[G[int]]().NumMethod())

	var tree *Tree[string, int]
	for i, k := range []string{"d", "a", "c", "b"} {
		tree = tree.Put(k, i)
	}
	fmt.Println(tree.Each(func(k string, v int) string { return k + strconv.Itoa(v) }))

	r := rand.New(rand.NewPCG(1, 2))
	fmt.Println(r.N(int8(100)), r.N(uint64(1)<<40), r.N[int](6), r.IntN(10), rand.N(1))
	defer func() { fmt.Println(recover()) }()
	r.N(-1)
}
