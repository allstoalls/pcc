package main

// Profiles of runtime/pprof and net/http/pprof.

import (
	"bytes"
	"compress/gzip"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	_ "net/http/pprof"
	"runtime"
	"runtime/pprof"
	"strings"
	"time"
)

var sink uint64

//go:noinline
func busy(until time.Time) {
	for time.Now().Before(until) {
		spin()
	}
}

//go:noinline
func spin() {
	for i := uint64(0); i < 100000; i++ {
		sink = sink*31 + i
	}
}

func text(data []byte) string {
	r, err := gzip.NewReader(bytes.NewReader(data))
	if err != nil {
		return err.Error()
	}
	all, err := io.ReadAll(r)
	return string(all) + fmt.Sprint(err)
}

func main() {
	var b bytes.Buffer
	fmt.Println(pprof.StartCPUProfile(&b))
	fmt.Println(pprof.StartCPUProfile(&b))
	busy(time.Now().Add(700 * time.Millisecond))
	pprof.StopCPUProfile()
	all := text(b.Bytes())
	fmt.Println(strings.Contains(all, "main.spin"), strings.Contains(all, "main.busy"), strings.Contains(all, "main.main"))
	stop := make(chan bool)
	go func() { <-stop }()
	runtime.Gosched()
	for _, p := range pprof.Profiles() {
		if p.Name() == "goroutineleak" { // Not supported.
			continue
		}
		b.Reset()
		err := p.WriteTo(&b, 0)
		fmt.Println(p.Name(), err, strings.HasSuffix(text(b.Bytes()), "<nil>"))
	}
	b.Reset()
	pprof.Lookup("goroutine").WriteTo(&b, 1)
	fmt.Println(strings.Contains(b.String(), "main.main.func1"))
	stop <- true
	s := httptest.NewServer(http.DefaultServeMux)
	for _, path := range []string{"", "profile?seconds=1", "cmdline", "symbol", "heap?debug=1", "goroutine?debug=2", "allocs", "block"} {
		r, err := http.Get(s.URL + "/debug/pprof/" + path)
		if err != nil {
			fmt.Println(err)
			continue
		}
		n, err := io.Copy(io.Discard, r.Body)
		fmt.Println(path, r.StatusCode, n > 0, err)
	}
}
