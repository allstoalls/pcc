package main

import (
	"fmt"
	"io"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"os/signal"
	"runtime"
	"runtime/debug"
	"strings"
	"syscall"
	"time"
)

func main() {
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		fmt.Println(err)
		return
	}
	go func() {
		for {
			c, err := ln.Accept()
			if err != nil {
				return
			}
			go func() { io.Copy(c, c); c.Close() }()
		}
	}()
	c, err := net.Dial("tcp", ln.Addr().String())
	fmt.Println(err)
	fmt.Fprintf(c, "ping\n")
	buf := make([]byte, 10)
	n, err := c.Read(buf)
	fmt.Printf("%q %v\n", buf[:n], err)
	c.Close()
	ln.Close()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		body, _ := io.ReadAll(r.Body)
		w.Header().Set("X-Test", "1")
		fmt.Fprintf(w, "%s %s %s", r.Method, r.URL.Path, body)
	}))
	resp, err := http.Post(srv.URL+"/path", "text/plain", strings.NewReader("hello"))
	if err != nil {
		fmt.Println(err)
		return
	}
	b, _ := io.ReadAll(resp.Body)
	fmt.Println(resp.Status, resp.Header.Get("X-Test"), string(b))
	srv.Close()
	out, err := exec.Command("/bin/echo", "from", "child").Output()
	fmt.Printf("%q %v\n", out, err)
	err = exec.Command("/bin/sh", "-c", "exit 3").Run()
	fmt.Println(err)
	sig := make(chan os.Signal, 1)
	signal.Notify(sig, syscall.SIGUSR1)
	syscall.Kill(os.Getpid(), syscall.SIGUSR1)
	select {
	case s := <-sig:
		fmt.Println("signal", s)
	case <-time.After(2 * time.Second):
		fmt.Println("no signal")
	}
	fmt.Println(runtime.GOOS, runtime.GOARCH, runtime.NumGoroutine() > 0, len(debug.Stack()) > 0)
	_, file, _, ok := runtime.Caller(0)
	fmt.Println(strings.HasSuffix(file, "main.go"), ok)
	pc, _, _, _ := runtime.Caller(0)
	fmt.Println(runtime.FuncForPC(pc).Name())
	_, err = net.Dial("tcp", "127.0.0.1:1")
	fmt.Println(err)
	c1, c2 := net.Pipe()
	go func() { c1.SetDeadline(time.Now().Add(10 * time.Millisecond)) }()
	_, err = c1.Read(buf)
	fmt.Println(err)
	c2.Close()
}
