package main

import (
	"errors"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"runtime"
	"runtime/debug"
	"strings"
)

type T struct{ n *int }

func (t *T) get() int { return *t.n }

func where() string {
	_, file, line, ok := runtime.Caller(1)
	return fmt.Sprint(filepath.Base(file), ":", line, " ", ok)
}

func chain(s ...string) *T { fmt.Println(s, where()); return &T{} }

func (t *T) next(
	a int) *T {
	_, _, line, _ := runtime.Caller(1)
	fmt.Println("next", a, line)
	return t
}

func clean(s string) {
	for _, line := range strings.Split(s, "\n") {
		if i := strings.Index(line, " +0x"); i >= 0 {
			line = line[:i]
		}
		if i := strings.LastIndex(line, "("); i >= 0 && !strings.HasPrefix(line, "\t") {
			line = line[:i]
		}
		if strings.HasPrefix(line, "\t") {
			line = "\t" + filepath.Base(line)
		}
		fmt.Println(line)
	}
}

func catch(f func()) {
	defer func() {
		r := recover()
		fmt.Println("caught", r)
		var e runtime.Error
		if err, ok := r.(error); ok {
			fmt.Println(errors.As(err, &e))
		}
		clean(string(debug.Stack()))
	}()
	f()
}

func main() {
	log.SetFlags(log.Lshortfile)
	log.SetOutput(os.Stdout)
	log.Println("one")
	log.Println(
		"two",
		where(),
	)
	chain("a",
		"b").
		next(1).
		next(2)
	x := []int{1}
	i := 3
	catch(func() { fmt.Println(x[i]) })
	catch(func() {
		var t *T
		fmt.Println(t.get())
	})
	catch(func() { panic("mine") })
	pcs := make([]uintptr, 10)
	frames := runtime.CallersFrames(pcs[:runtime.Callers(1, pcs)])
	for {
		f, more := frames.Next()
		if strings.HasPrefix(f.Function, "main.") {
			fmt.Println(f.Function, f.Line, f.Func.Name(), filepath.Base(f.File))
		}
		if !more {
			break
		}
	}
	done := make(chan bool)
	go func() {
		defer close(done)
		clean(string(debug.Stack()))
	}()
	<-done
	defer fmt.Println("deferred")
	func() {
		defer func() {
			panic(fmt.Errorf("second after %v", recover()))
		}()
		panic("first")
	}()
}
