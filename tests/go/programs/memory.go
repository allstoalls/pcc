package main

import (
	"fmt"
	"reflect"
	"runtime"
	"runtime/debug"
	"sort"
	"strings"
	"sync"
	"sync/atomic"
	"unique"
	"unsafe"
	"weak"
)

type node struct {
	name        string
	left, right *node
	back        *node
	data        []int
}

var (
	kept  []*node
	table = map[string]*node{}
	inner *int
)

func tree(depth int, back *node) *node {
	n := &node{name: fmt.Sprint("n", depth), back: back, data: make([]int, depth)}
	if depth > 0 {
		n.left, n.right = tree(depth-1, n), tree(depth-1, n)
	}
	return n
}

func (n *node) count() int {
	if n == nil {
		return 0
	}
	return 1 + len(n.data) + n.left.count() + n.right.count()
}

// Memory that only cycles of pointers keep is given back.
func cycles() {
	runtime.GC()
	var before, after runtime.MemStats
	runtime.ReadMemStats(&before)
	sum := 0
	for i := range 300 {
		sum += tree(9, nil).count()
		if i%100 == 0 {
			kept = append(kept, tree(3, nil))
		}
	}
	runtime.GC()
	runtime.ReadMemStats(&after)
	total := 0
	for _, n := range kept {
		total += n.count()
	}
	fmt.Println("cycles", sum, total, after.HeapAlloc < before.HeapAlloc+8<<20, after.NumGC > before.NumGC)
}

// A pointer into the middle of an object keeps all of it.
//
//go:noinline
func interior() {
	block := new([1000]int)
	for i := range block {
		block[i] = i
	}
	inner = &block[700]
	words := strings.Repeat("abcdefgh", 4000)
	table["word"] = &node{name: words[8000:8004]}
}

func collect() {
	for range 3 {
		waste := make([][]byte, 0)
		for i := range 2000 {
			waste = append(waste, make([]byte, i))
		}
		runtime.GC()
		runtime.KeepAlive(waste)
	}
}

// Goroutines that wait keep what only their stacks point to.
func stacks() {
	start, answers := make(chan struct{}), make(chan int)
	for i := range 50 {
		go func() {
			own := tree(4, nil)
			own.data = append(own.data, i)
			<-start
			answers <- own.count() + own.data[len(own.data)-1]
		}()
	}
	collect()
	close(start)
	sum := 0
	for range 50 {
		sum += <-answers
	}
	fmt.Println("stacks", sum)
}

// Go puts several objects of a few bytes without pointers in one block, and may never run their finalizers.
type closer struct {
	id   int
	room [3]int
}

func finalizers() {
	var ended atomic.Int64
	done := make(chan int, 30)
	func() {
		for i := range 10 {
			c := &closer{id: i}
			runtime.SetFinalizer(c, func(c *closer) { ended.Add(int64(c.id)); done <- 1 })
			d := &node{name: fmt.Sprint(i)}
			runtime.AddCleanup(d, func(n int) { ended.Add(int64(100 * n)); done <- 1 }, i)
			s := &closer{id: i}
			runtime.SetFinalizer(s, func(*closer) { panic("removed") })
			runtime.SetFinalizer(s, nil)
		}
	}()
	for count := 0; count < 20; {
		collect()
		select {
		case <-done:
			count++
		default:
		}
	}
	fmt.Println("finalizers", ended.Load())
}

var again *closer

func revived() {
	done := make(chan bool)
	func() {
		c := &closer{id: 7}
		runtime.SetFinalizer(c, func(c *closer) { again = c; done <- true })
	}()
	for waiting := true; waiting; {
		collect()
		select {
		case <-done:
			waiting = false
		default:
		}
	}
	collect()
	fmt.Println("revived", again.id)
}

func weakly() {
	strong := &node{name: "strong"}
	a, b := weak.Make(strong), weak.Make(strong)
	var gone weak.Pointer[node]
	func() { gone = weak.Make(&node{name: "gone"}) }()
	for gone.Value() != nil {
		collect()
	}
	fmt.Println("weak", a == b, a.Value().name, gone.Value() == nil, unique.Make("x"+a.Value().name) == unique.Make("xstrong"))
	runtime.KeepAlive(strong)
}

// Types that the program makes while it runs, and values behind unsafe pointers and uintptr fields.
func made() {
	typ := reflect.StructOf([]reflect.StructField{
		{Name: "A", Type: reflect.TypeFor[*node]()},
		{Name: "B", Type: reflect.ArrayOf(3, reflect.TypeFor[*int]())},
		{Name: "N", Type: reflect.TypeFor[uintptr]()},
	})
	all := reflect.MakeSlice(reflect.SliceOf(typ), 20, 40)
	for i := range 20 {
		value := all.Index(i)
		value.Field(0).Set(reflect.ValueOf(tree(2, nil)))
		number := i
		value.Field(1).Index(i % 3).Set(reflect.ValueOf(&number))
	}
	index := reflect.MakeMap(reflect.MapOf(reflect.TypeFor[string](), typ))
	for i := range 20 {
		index.SetMapIndex(reflect.ValueOf(fmt.Sprint(i)), all.Index(i))
	}
	all = reflect.Append(all.Slice(0, 5), all.Index(19))
	collect()
	sum := 0
	for _, key := range index.MapKeys() {
		value := index.MapIndex(key)
		sum += value.Field(0).Interface().(*node).count()
		for j := range 3 {
			if p := value.Field(1).Index(j); !p.IsNil() {
				sum += int(p.Elem().Int())
			}
		}
	}
	fmt.Println("made", sum, all.Len(), all.Index(5).Field(0).Interface().(*node).count())
	raw := unsafe.Pointer(&kept[0].name)
	holder := struct{ at unsafe.Pointer }{raw}
	collect()
	fmt.Println("raw", *(*string)(holder.at))
}

func pools() {
	pool := sync.Pool{New: func() any { return new([64]int) }}
	var group sync.WaitGroup
	var wrong atomic.Int64
	for g := range 8 {
		group.Add(1)
		go func() {
			defer group.Done()
			for range 3000 {
				block := pool.Get().(*[64]int)
				for i := range block {
					block[i] = g
				}
				runtime.Gosched()
				for _, v := range block {
					if v != g {
						wrong.Add(1)
					}
				}
				pool.Put(block)
			}
		}()
	}
	collect()
	group.Wait()
	fmt.Println("pools", wrong.Load())
}

// Slices, maps and interfaces that grow, shrink and move.
func containers() {
	index := map[int][]*node{}
	var any []any
	for i := range 5000 {
		index[i%97] = append(index[i%97], &node{name: fmt.Sprint(i)})
		if i%5 == 0 {
			delete(index, (i*31)%97)
		}
		any = append(any, i, fmt.Sprint(i), &node{data: []int{i}})
		if len(any) > 600 {
			copy(any, any[300:])
			clear(any[len(any)-300:])
			any = any[:len(any)-300]
		}
	}
	collect()
	keys, length := make([]int, 0), 0
	for key, list := range index {
		keys = append(keys, key)
		for _, n := range list {
			length += len(n.name)
		}
	}
	sort.Ints(keys)
	sum := 0
	for _, value := range any {
		switch value := value.(type) {
		case int:
			sum += value
		case string:
			sum += len(value)
		case *node:
			sum += value.data[0]
		}
	}
	fmt.Println("containers", len(keys), keys[0], length, len(any), sum)
}

type list struct {
	next *list
	big  [300]int
}

func large() {
	var head *list
	for i := range 2000 {
		head = &list{next: head}
		head.big[299] = i
	}
	blocks := make([][]*int, 0)
	for i := range 20 {
		block := make([]*int, 100000)
		block[99999] = &i
		blocks = append(blocks, block)
	}
	collect()
	sum := 0
	for at := head; at != nil; at = at.next {
		sum += at.big[299]
	}
	for _, block := range blocks {
		sum += *block[99999]
	}
	fmt.Println("large", sum)
}

func main() {
	debug.SetGCPercent(50)
	interior()
	cycles()
	stacks()
	finalizers()
	revived()
	weakly()
	made()
	pools()
	containers()
	large()
	fmt.Println(*inner, table["word"].name)
}
