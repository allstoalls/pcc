// A collection can happen where the runtime looks for the next goroutine: a timer starts one and needs memory. The
// collector then calls a function of sync, and its loop must not give way in the middle of that.
package main

import (
	"fmt"
	"runtime/debug"
	"sync"
	"time"
)

func main() {
	debug.SetGCPercent(1)
	pools := make([]sync.Pool, 4)
	stop, wake, done := make(chan struct{}), make(chan int), make(chan int)
	for range 10 {
		go func() {
			count := 0
			for {
				select {
				case n := <-wake:
					count += n
				case <-stop:
					done <- count
					return
				}
			}
		}()
	}
	timers := make([]*time.Timer, 400)
	for i := range timers {
		timers[i] = time.AfterFunc(time.Hour, func() {})
	}
	sent, all := 0, 0
	for range 100 {
		for i := range pools {
			pools[i].Put(&pools[i])
		}
		for _, timer := range timers {
			timer.Reset(11 * time.Millisecond)
		}
		time.Sleep(13 * time.Millisecond)
		for range 20 {
			wake <- 1
			sent++
			all++
		}
	}
	close(stop)
	for range 10 {
		sent -= <-done
	}
	fmt.Println("Every value that was sent has been received, in spite of collections inside of timers:", sent == 0, all, len(pools), len(timers))
}
