package main

// Goroutines, channels, select, garbage collection, maps that grow.

import (
	"runtime"
	"sync"
	"sync/atomic"
	"time"
)

type node struct {
	left, right *node
	v           int
}

func tree(d int) *node {
	if d == 0 {
		return &node{v: 1}
	}
	return &node{tree(d - 1), tree(d - 1), d}
}
func (n *node) sum() int {
	if n == nil {
		return 0
	}
	return n.v + n.left.sum() + n.right.sum()
}

func producer(n int, out chan<- int) {
	for i := 0; i < n; i++ {
		out <- i
	}
	close(out)
}

func main() {
	ch := make(chan int)
	go producer(5, ch)
	for v := range ch {
		println("got", v)
	}
	buf := make(chan string, 2)
	buf <- "a"
	buf <- "b"
	select {
	case buf <- "c":
		println("sent")
	default:
		println("full")
	}
	println(<-buf, <-buf, len(buf), cap(buf))
	var wg sync.WaitGroup
	var mu sync.Mutex
	var n atomic.Int64
	total := 0
	for i := range 100 {
		wg.Add(1)
		go func() {
			defer wg.Done()
			mu.Lock()
			total += i
			mu.Unlock()
			n.Add(1)
			runtime.Gosched()
		}()
	}
	wg.Wait()
	println(total, n.Load())
	done := make(chan struct{})
	t := time.After(20 * time.Millisecond)
	go func() {
		time.Sleep(5 * time.Millisecond)
		close(done)
	}()
	select {
	case <-done:
		println("done")
	case <-t:
		println("timeout")
	}
	<-t
	println("after")
	s := 0
	for i := 0; i < 30; i++ {
		s += tree(14).sum()
	}
	println(s)
	m := map[int][]int{}
	for i := 0; i < 20000; i++ {
		m[i%5000] = append(m[i%5000], i)
	}
	s = 0
	for k, v := range m {
		s += k * len(v)
	}
	println(len(m), s)
	var ms runtime.MemStats
	runtime.GC()
	runtime.ReadMemStats(&ms)
	println(ms.NumGC > 0, ms.HeapAlloc < 50<<20)
	var once sync.Once
	for range 3 {
		once.Do(func() { println("once") })
	}
	spin := make(chan bool)
	stop := false
	go func() { time.Sleep(time.Millisecond); stop = true; spin <- true }()
	k := 0
	for !stop {
		k++
	}
	<-spin
	println("preempted", k > 0)
	defer println("main deferred")
	func() {
		defer func() { println("r:", recover().(string)) }()
		defer func() { panic("second") }()
		panic("first")
	}()
	cond := sync.NewCond(&mu)
	ready := false
	go func() { mu.Lock(); ready = true; mu.Unlock(); cond.Broadcast() }()
	mu.Lock()
	for !ready {
		cond.Wait()
	}
	mu.Unlock()
	println("ready")
}
