package main

import (
	"context"
	"errors"
	"fmt"
	"net"
	"os"
	"sync"
	"time"
)

func timed(name string, f func() error) {
	start := time.Now()
	done := make(chan error, 1)
	go func() { done <- f() }()
	select {
	case err := <-done:
		fmt.Println(name, time.Since(start).Round(100*time.Millisecond), errors.Is(err, os.ErrDeadlineExceeded), err != nil)
	case <-time.After(3 * time.Second):
		fmt.Println(name, "HANG")
	}
}

// What waits for a socket stops at the deadline that somebody set for it.
func main() {
	silent, err := net.ListenPacket("udp", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	to := silent.LocalAddr().String()
	read := func(set func(c net.Conn)) error {
		c, err := net.Dial("udp", to)
		if err != nil {
			return err
		}
		defer c.Close()
		set(c)
		if _, err := c.Write([]byte("hello")); err != nil {
			return err
		}
		_, err = c.Read(make([]byte, 100))
		return err
	}
	soon := func() time.Time { return time.Now().Add(200 * time.Millisecond) }
	timed("read deadline", func() error { return read(func(c net.Conn) { c.SetReadDeadline(soon()) }) })
	timed("both", func() error { return read(func(c net.Conn) { c.SetDeadline(soon()) }) })
	timed("two", func() error {
		return read(func(c net.Conn) { c.SetReadDeadline(soon()); c.SetWriteDeadline(soon().Add(time.Second)) })
	})
	timed("later changed", func() error {
		return read(func(c net.Conn) { c.SetDeadline(time.Now().Add(time.Hour)); c.SetDeadline(soon()) })
	})
	timed("context", func() error {
		ctx, cancel := context.WithDeadline(context.Background(), soon())
		defer cancel()
		return read(func(c net.Conn) { d, _ := ctx.Deadline(); c.SetDeadline(d) })
	})
	timed("context only", func() error {
		ctx, cancel := context.WithTimeout(context.Background(), 200*time.Millisecond)
		defer cancel()
		<-ctx.Done()
		return ctx.Err()
	})
	timed("many", func() error {
		var wg sync.WaitGroup
		for range 20 {
			wg.Add(1)
			go func() {
				defer wg.Done()
				read(func(c net.Conn) { c.SetDeadline(soon()) })
			}()
		}
		wg.Wait()
		return nil
	})
	timed("resolver", func() error {
		r := &net.Resolver{PreferGo: true, Dial: func(ctx context.Context, network, address string) (net.Conn, error) {
			return net.Dial("udp", to)
		}}
		ctx, cancel := context.WithTimeout(context.Background(), 500*time.Millisecond)
		defer cancel()
		_, err := r.LookupIPAddr(ctx, "name.example")
		return err
	})
	timed("resolver own", func() error {
		r := &net.Resolver{PreferGo: true, Dial: func(ctx context.Context, network, address string) (net.Conn, error) {
			c, err := net.Dial("udp", to)
			if err != nil {
				return nil, err
			}
			return short{c.(*net.UDPConn)}, nil
		}}
		_, err := r.LookupIPAddr(context.Background(), "name.example")
		return err
	})
	tcp, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	timed("accept", func() error {
		tcp.(*net.TCPListener).SetDeadline(soon())
		_, err := tcp.Accept()
		return err
	})
}

// short turns the resolver's own deadline of five seconds into a tenth of it.
type short struct{ *net.UDPConn }

func (s short) SetDeadline(t time.Time) error {
	return s.UDPConn.SetDeadline(time.Now().Add(time.Until(t) / 20))
}
