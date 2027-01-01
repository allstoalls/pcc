// System calls that wait: the other goroutines go on meanwhile.
package main

import (
	"errors"
	"fmt"
	"os"
	"os/signal"
	"runtime"
	"sync"
	"syscall"
	"time"
)

func read(fd int, n int) string {
	room, got := make([]byte, n), 0
	for got < n {
		m, err := syscall.Read(fd, room[got:])
		if errors.Is(err, syscall.EINTR) {
			continue
		}
		if err != nil || m == 0 {
			return fmt.Sprint(string(room[:got]), " ", m, " ", err)
		}
		got += m
	}
	return string(room)
}

func pipe() (int, int) {
	var p [2]int
	if err := syscall.Pipe(p[:]); err != nil {
		panic(err)
	}
	return p[0], p[1]
}

func main() {
	// A reader of a pipe that nobody has made non-blocking, and a writer that needs a timer.
	r, w := pipe()
	done := make(chan string)
	go func() { done <- read(r, 5) }()
	for _, part := range []string{"a", "bc", "de"} {
		time.Sleep(15 * time.Millisecond)
		syscall.Write(w, []byte(part))
	}
	fmt.Println(<-done)

	// Many goroutines wait at the same time, each for the one before it, and the collector runs meanwhile.
	const many = 20
	first, last := pipe()
	from := first
	var all sync.WaitGroup
	for i := range many {
		in, out := pipe()
		all.Add(1)
		go func(from int) {
			defer all.Done()
			kept := []string{fmt.Sprint("kept ", i)}
			for range 3 {
				text := read(from, 4)
				syscall.Write(out, []byte(text))
			}
			if kept[0] != fmt.Sprint("kept ", i) {
				panic(kept[0])
			}
		}(from)
		from = in
	}
	rows := [][]int{}
	for i := range 2000 {
		rows = append(rows, make([]int, i%100))
	}
	runtime.GC()
	time.Sleep(30 * time.Millisecond)
	runtime.GC()
	for i := range 3 {
		syscall.Write(last, []byte(fmt.Sprintf("%04d", i)))
		fmt.Println(read(from, 4), len(rows))
	}
	all.Wait()

	// An error and a panic after a long call, which a deferred function of the same goroutine sees.
	in, out := pipe()
	go func() {
		defer func() { done <- fmt.Sprint(recover()) }()
		text := read(in, 1)
		var none *struct{ x int }
		fmt.Println(text, none.x)
	}()
	time.Sleep(25 * time.Millisecond)
	syscall.Close(out)
	fmt.Println(<-done)

	// A signal comes while the program waits and a system call is under way.
	heard := make(chan os.Signal, 1)
	signal.Notify(heard, syscall.SIGUSR1)
	in, out = pipe()
	go func() { done <- read(in, 2) }()
	time.Sleep(25 * time.Millisecond)
	go func() {
		time.Sleep(10 * time.Millisecond)
		syscall.Kill(os.Getpid(), syscall.SIGUSR1)
	}()
	fmt.Println(<-heard)
	syscall.Write(out, []byte("ok"))
	fmt.Println(<-done)

	// A child that the program waits for, while timers go on.
	ticks := 0
	stop := make(chan bool)
	go func() {
		for {
			select {
			case <-time.After(time.Millisecond):
				ticks++
			case <-stop:
				stop <- true
				return
			}
		}
	}()
	pid, err := syscall.ForkExec("/bin/sleep", []string{"sleep", "0.2"}, &syscall.ProcAttr{})
	if err != nil {
		panic(err)
	}
	var status syscall.WaitStatus
	for {
		got, err := syscall.Wait4(pid, &status, 0, nil)
		if err != syscall.EINTR {
			fmt.Println(got == pid, err, status.ExitStatus())
			break
		}
	}
	stop <- true
	<-stop
	fmt.Println(ticks > 20)
	go read(first, 1) // Nobody writes, and the program ends all the same.
	time.Sleep(25 * time.Millisecond)
}
