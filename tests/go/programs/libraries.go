package main

import (
	"bufio"
	"bytes"
	"context"
	"encoding/base64"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"math"
	"math/big"
	"math/rand"
	"os"
	"path/filepath"
	"regexp"
	"slices"
	"maps"
	"strings"
	"text/template"
	"time"
	"unicode"
	"unicode/utf8"
	"crypto/sha256"
	"crypto/md5"
	"crypto/sha1"
	"crypto/hmac"
	"hash/crc32"
	"container/heap"
	"container/list"
	"net/url"
	"reflect"
	"compress/gzip"
)

type Inner struct {
	A int     `json:"a"`
	B *string `json:"b,omitempty"`
}
type Doc struct {
	Name  string            `json:"name"`
	Tags  []string          `json:"tags"`
	Attrs map[string]any    `json:"attrs"`
	In    Inner             `json:"in"`
	F     float64           `json:"f"`
	T     time.Duration     `json:"t"`
	Raw   json.RawMessage   `json:"raw"`
	M     map[int]string    `json:"m"`
	skip  int
}

type IntHeap []int

func (h IntHeap) Len() int           { return len(h) }
func (h IntHeap) Less(i, j int) bool { return h[i] < h[j] }
func (h IntHeap) Swap(i, j int)      { h[i], h[j] = h[j], h[i] }
func (h *IntHeap) Push(x any)        { *h = append(*h, x.(int)) }
func (h *IntHeap) Pop() any {
	old := *h
	n := len(old)
	x := old[n-1]
	*h = old[:n-1]
	return x
}

type Calc struct{ k int }

func (c Calc) Add(a, b int) int            { return a + b + c.k }
func (c *Calc) Describe(s string, xs ...float64) (string, error) {
	return fmt.Sprint(s, len(xs), xs), nil
}

func main() {
	s := "bee"
	d := Doc{Name: "x\"<>", Tags: []string{"a", "b"}, Attrs: map[string]any{"k": 1.5, "z": nil, "l": []int{1}}, In: Inner{1, &s}, F: 1e21, T: time.Second, Raw: json.RawMessage(`{"q":1}`), M: map[int]string{2: "two", 1: "one"}}
	b, err := json.Marshal(d)
	fmt.Println(string(b), err)
	var back Doc
	err = json.Unmarshal(b, &back)
	fmt.Println(back.Name, back.Tags, back.Attrs, *back.In.B, back.F, back.T, string(back.Raw), back.M, err)
	err = json.Unmarshal([]byte(`{"name": 5}`), &back)
	fmt.Println(err)
	var anyv any
	json.Unmarshal([]byte(`[1, {"a": [true, null, "s\u00e9"]}]`), &anyv)
	fmt.Println(anyv)
	b, _ = json.MarshalIndent(map[string]int{"b": 1, "a": 2}, "", "  ")
	fmt.Println(string(b))
	re := regexp.MustCompile(`(\w+)@(\w+)\.com`)
	fmt.Println(re.FindStringSubmatch("hi bob@example.com"), re.ReplaceAllString("a@b.com", "$2:$1"))
	t := template.Must(template.New("t").Parse("Hello {{.Name}}{{range $i, $x := .Tags}} {{$i}}={{$x}}{{end}}{{if gt .F 1.0}} big{{end}}\n"))
	t.Execute(os.Stdout, d)
	fmt.Println(math.Sqrt(2), math.Sin(1), math.Pow(2, 0.5), math.Inf(1), math.NaN(), math.Floor(-1.5), math.MaxInt64, math.Exp(1), math.Log(10), math.Mod(7, 3))
	x := new(big.Int)
	x.SetString("123456789012345678901234567890", 10)
	y := new(big.Int).Exp(x, big.NewInt(5), nil)
	fmt.Println(y, new(big.Int).Mod(y, big.NewInt(97)), new(big.Int).Div(y, x))
	r := rand.New(rand.NewSource(1))
	fmt.Println(r.Intn(100), r.Intn(100), r.Float64())
	fmt.Println(filepath.Join("a", "../b", "c.txt"), filepath.Ext("x.go"), filepath.Base("/q/w"))
	xs := []int{3, 1, 2}
	slices.Sort(xs)
	m := map[string]int{"q": 1, "w": 2}
	fmt.Println(xs, slices.Contains(xs, 2), slices.Sorted(maps.Keys(m)))
	sc := bufio.NewScanner(strings.NewReader("l1\nl2\n"))
	for sc.Scan() {
		fmt.Print(sc.Text(), ";")
	}
	fmt.Println(unicode.IsUpper('Ä'), utf8.RuneCountInString("héé"))
	fmt.Printf("%x\n%x\n%x\n", sha256.Sum256([]byte("abc")), md5.Sum([]byte("abc")), sha1.Sum([]byte("abc")))
	h := hmac.New(sha256.New, []byte("key"))
	h.Write([]byte("msg"))
	fmt.Println(hex.EncodeToString(h.Sum(nil)), crc32.ChecksumIEEE([]byte("hello")), base64.StdEncoding.EncodeToString([]byte("hello?")))
	hp := &IntHeap{5, 2, 8}
	heap.Init(hp)
	heap.Push(hp, 1)
	fmt.Println(heap.Pop(hp), heap.Pop(hp))
	l := list.New()
	l.PushBack(1)
	l.PushFront(0)
	for e := l.Front(); e != nil; e = e.Next() {
		fmt.Print(e.Value, " ")
	}
	u, err := url.Parse("https://u:p@h.com:80/a%20b?x=1&y=2#f")
	fmt.Println(u.Host, u.Path, u.Query()["y"], u.Fragment, err)
	var buf bytes.Buffer
	binary.Write(&buf, binary.BigEndian, struct {
		A uint16
		B int32
	}{1, -2})
	fmt.Println(buf.Bytes(), binary.LittleEndian.Uint32([]byte{1, 2, 3, 4}))
	ctx, cancel := context.WithTimeout(context.WithValue(context.Background(), "k", "v"), 10*time.Millisecond)
	defer cancel()
	<-ctx.Done()
	fmt.Println(ctx.Err(), ctx.Value("k"))
	log.SetFlags(0)
	log.SetOutput(os.Stdout)
	log.Println("logged")
	tm := time.Date(2026, 12, 31, 23, 59, 58, 5e6, time.UTC)
	fmt.Println(tm.Format(time.RFC3339Nano), tm.Add(3*time.Second).Weekday(), tm.Unix(), tm.YearDay())
	pt, err := time.Parse("2006-01-02 15:04", "2026-02-30 10:00")
	fmt.Println(pt, err)
	c := &Calc{10}
	v := reflect.ValueOf(c)
	out := v.MethodByName("Add").Call([]reflect.Value{reflect.ValueOf(1), reflect.ValueOf(2)})
	fmt.Println(out[0].Int(), v.NumMethod(), v.Type().Method(0).Name, v.Type())
	out = v.MethodByName("Describe").Call([]reflect.Value{reflect.ValueOf("n"), reflect.ValueOf(1.5), reflect.ValueOf(2.5)})
	fmt.Println(out[0], out[1].IsNil())
	swap := reflect.MakeFunc(reflect.TypeOf(func(int, string) (string, int) { return "", 0 }), func(a []reflect.Value) []reflect.Value {
		return []reflect.Value{a[1], a[0]}
	}).Interface().(func(int, string) (string, int))
	fmt.Println(swap(1, "one"))
	f := v.MethodByName("Add").Interface().(func(int, int) int)
	fmt.Println(f(5, 6), reflect.DeepEqual(d, d), reflect.DeepEqual([]int{1}, []int{2}))
	rt := reflect.TypeOf(d)
	for i := range rt.NumField() {
		fmt.Print(rt.Field(i).Name, ":", rt.Field(i).Type, ":", rt.Field(i).Tag.Get("json"), " ")
	}
	fmt.Println()
	mm := reflect.MakeMap(reflect.TypeOf(map[string]int{}))
	mm.SetMapIndex(reflect.ValueOf("a"), reflect.ValueOf(7))
	fmt.Println(mm.Interface(), reflect.SliceOf(reflect.TypeOf(1.5)), reflect.New(rt).Elem().Field(1).IsNil())
	var zb bytes.Buffer
	zw := gzip.NewWriter(&zb)
	zw.Write(bytes.Repeat([]byte("hello "), 200))
	zw.Close()
	zr, err := gzip.NewReader(&zb)
	all, err := io.ReadAll(zr)
	fmt.Println(len(all), err, string(all[:11]))
}
