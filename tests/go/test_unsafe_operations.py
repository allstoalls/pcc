"""Package unsafe: layout constants, pointer conversions and borrowed spans.

https://go.dev/ref/spec#Package_unsafe and https://pkg.go.dev/unsafe#Pointer
The compiler implements the package itself. An unsafe.Pointer keeps the
nullness and the storage region of the pointer it came from, so a pointer
that could outlive its storage stays an error, and a uintptr is an integer
that keeps nothing alive. unsafe.Slice yields a view of existing storage;
there is still no allocated slice. A string made over storage that can change
or die may only be kept in a local variable. Programs are original sources.
Expected outputs were recorded from a development Go toolchain and the
labeled reference test compares them again when a toolchain is available.
"""
import os
import subprocess

import pytest

from pcc.frontends.go import GoDiagnostic, UnsupportedGo, compile_go, compile_go_packages
from tests.go.reference_build_cache import REFERENCE_BUILD_SECONDS, reference_build_slot
from tests.go.test_go_cli_program import REFERENCE, UNAVAILABLE, build, run

TARGETS = ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "arm64-apple-darwin")

# Layout constants, conversions, arithmetic, each helper and nil handling.
HELPERS = '''package main

import "unsafe"

type R struct {
	A uint8
	B uint32
	C [3]uint16
	D uint64
}

type P unsafe.Pointer
type U uintptr

var g [8]byte
var words = [4]uint32{1, 2, 3, 4}

func set(p unsafe.Pointer, v uint32) {
	if p != nil {
		*(*uint32)(p) = v
	}
}

func sum(xs ...int) int {
	p := unsafe.SliceData(xs)
	t := 0
	for i := 0; i < len(xs); i++ {
		if p != nil {
			t += *(*int)(unsafe.Add(unsafe.Pointer(p), uintptr(i)*unsafe.Sizeof(xs[:0])/3))
		}
	}
	return t
}

func text(n int) string { return unsafe.String(&g[0], n) }

func size[T any](x T) uintptr { return unsafe.Sizeof(x) }

func main() {
	var r R
	println(unsafe.Sizeof(r), unsafe.Alignof(r), unsafe.Offsetof(r.B), unsafe.Offsetof(r.C), unsafe.Offsetof(r.D))
	p := unsafe.Pointer(&r)
	*(*uint32)(unsafe.Add(p, unsafe.Offsetof(r.B))) = 77
	*(*uint16)(unsafe.Pointer(uintptr(p) + unsafe.Offsetof(r.C) + 2*unsafe.Sizeof(r.C[0]))) = 9
	set(unsafe.Pointer(&r.D), 5)
	println(r.A, r.B, r.C[0], r.C[1], r.C[2], r.D)
	f := 1.5
	println(*(*uint64)(unsafe.Pointer(&f)))
	*(*uint64)(unsafe.Pointer(&f)) = 0x4000000000000000
	println(f == 2)
	b := true
	println(*(*uint8)(unsafe.Pointer(&b)))
	s := unsafe.Slice(&words[0], len(words))
	for i := range s {
		s[i] *= 10
	}
	t := 0
	for _, w := range s {
		t += int(w)
	}
	println(len(s), cap(s), t, words[3])
	u := s[1:3]
	println(len(u), cap(u), u[0], u[1])
	for i := range g {
		unsafe.Slice(&g[0], len(g))[i] = 'a' + byte(i)
	}
	println(text(3), len(text(8)))
	h := "hello"
	hb := unsafe.Slice(unsafe.StringData(h), len(h))
	println(hb[1], len(hb), unsafe.String(unsafe.StringData(h), 4))
	println(sum(1, 2, 3), sum())
	var q P = P(p)
	println(unsafe.Pointer(q) == p, q != nil, U(uintptr(p)) == U(uintptr(unsafe.Pointer(q))))
	println(size(int8(1)), size(r), size("x"))
	var np *int
	ns := unsafe.Slice(np, 0)
	println(ns == nil, len(ns), unsafe.String(nil, 0) == "")
	ns = nil
	println(ns == nil)
}
'''

# Type punning of locals, generic layouts, evaluation order and span operations.
SPANS = '''package main

import "unsafe"

type R struct {
	A uint8
	B uint32
	C uint16
	D uint64
}

var g [8]byte
var word uint32

func size[T any](x T) uintptr  { return unsafe.Sizeof(x) }
func align[T any](x T) uintptr { return unsafe.Alignof(x) }
func total(xs ...int) int {
	t := 0
	for i, x := range xs {
		t += x * (i + 1)
	}
	return t
}
func bump(p *int) int {
	if p == nil {
		return 0
	}
	*p++
	return *p
}

func pun() (uint8, uint32, uint64, bool) {
	x := uint32(0x01020304)
	p := (*[4]byte)(unsafe.Pointer(&x))
	x = 0xaabbccdd
	first := p[0]
	p[3] = 0x11
	f := float32(1.5)
	b := true
	q := (*uint8)(unsafe.Pointer(&b))
	*q = 0
	d := 3.25
	return first, x, *(*uint64)(unsafe.Pointer(&d)) + uint64(*(*uint32)(unsafe.Pointer(&f))), b
}

func fields(p unsafe.Pointer) uint64 {
	if p == nil {
		return 0
	}
	b := *(*uint32)(unsafe.Add(p, unsafe.Offsetof(R{}.B)))
	c := *(*uint16)(unsafe.Pointer(uintptr(p) + unsafe.Offsetof(R{}.C)))
	d := *(*uint64)(unsafe.Pointer(uintptr(p) + 4*unsafe.Alignof(uint32(0))))
	return uint64(b)*1000000 + uint64(c)*1000 + d
}

func order() {
	n := 0
	a := [4]int{1, 2, 3, 4}
	s := unsafe.Slice(&a[0], 4)
	s[bump(&n)], s[bump(&n)] = s[0], s[3]
	println(a[0], a[1], a[2], a[3], n)
	i := 0
	i, s[i] = 2, 9
	println(i, a[0])
	s[1] += 5
	s[2]++
	println(a[1], a[2])
	t := s[1:3]
	t[0], t[1] = t[1], t[0]
	println(a[0], a[1], a[2], a[3], len(t), cap(t))
	u := t[:3]
	println(len(u), cap(u), u[2], u[len(u)-1])
	println(total(s...), total(t...), total(u[3:]...))
	clear(t)
	println(a[0], a[1], a[2], a[3])
	for i := range s {
		s[i] = i * i
	}
	sum := 0
	for _, v := range s {
		sum += v
	}
	println(sum, s == nil, len(s[4:]), s[:0] == nil)
	s = nil
	println(len(s), cap(s), s == nil)
	for range s {
		println("never")
	}
}

func strs() {
	copyInto := unsafe.Slice(&g[0], len(g))
	for i, r := range "unsafely" {
		copyInto[i] = byte(r)
	}
	s := unsafe.String(&g[0], 8)
	println(s, len(s), s[2:4], s == "unsafely", s < "v")
	for i, r := range s[:3] {
		println(i, r)
	}
	g[0] = 'U'
	println(s)
	c := "const"
	p := unsafe.StringData(c)
	if p != nil {
		println(*p, *(*byte)(unsafe.Add(unsafe.Pointer(p), 4)))
	}
	println(unsafe.String(p, 3), len(unsafe.String(nil, 0)))
}

func main() {
	a, b, c, d := pun()
	println(a, b, c, d)
	r := R{1, 22, 333, 444}
	println(fields(unsafe.Pointer(&r)), fields(nil))
	println(size(r), size(int8(1)), size("s"), size(uintptr(1)), align(r), align(uint16(1)))
	println(unsafe.Sizeof(r), unsafe.Alignof(r.C), unsafe.Offsetof(r.D), unsafe.Sizeof(unsafe.Pointer(nil)))
	order()
	strs()
	x := [3]uint16{1, 2, 3}
	p := unsafe.Pointer(&x[1])
	base := unsafe.Pointer(uintptr(p) &^ 1)
	println(*(*uint16)(base), uintptr(unsafe.Add(p, 2))-uintptr(p), uintptr(p)-uintptr(unsafe.Add(p, -2)))
	w := (*[2]uint16)(unsafe.Pointer(&word))
	w[1] = 0xbeef
	println(word)
	var np *int
	println(unsafe.Pointer(np) == nil, (*int)(unsafe.Pointer(uintptr(0))) == nil, uintptr(unsafe.Pointer(np)))
}
'''

# Records over package bytes, named pointer types, joins of regions and loops.
RECORDS = '''package main

import (
	"unsafe"
)

type Header struct {
	Kind uint8
	Len  uint16
	Sum  uint32
}
type Alias = unsafe.Pointer
type Handle unsafe.Pointer
type Bytes [16]byte

var packet Bytes
var saved uintptr

const Word = unsafe.Sizeof(uintptr(0))

var table [Word]int


func each(p Alias, n int) int {
	s := unsafe.Slice((*uint8)(p), n)
	t := 0
	for _, b := range s {
		t = t*3 + int(b)
	}
	return t
}
func choose(flag bool, a, b unsafe.Pointer) int {
	p := a
	if flag {
		p = b
	}
	if p == nil {
		return -1
	}
	return int(*(*uint8)(p))
}
func scope() int {
	out := 0
	for i := 0; i < 3; i++ {
		v := [2]int16{int16(i), int16(i * 7)}
		p := unsafe.Pointer(&v)
		out = out*100 + int(*(*int16)(unsafe.Add(p, 2)))
	}
	return out
}

func main() {
	h := (*Header)(unsafe.Pointer(&packet))
	h.Kind, h.Len, h.Sum = 7, 0x0102, 0xdeadbeef
	for _, x := range unsafe.Slice(&packet[0], 8) {
		print(x, " ")
	}
	println()
	var v Handle = Handle(unsafe.Pointer(&packet[4]))
	println(*(*uint32)(v) == h.Sum, Word, len(table))
	a, b := int32(-5), int64(1<<40)
	println(a, *(*int32)(unsafe.Pointer(&b)))
	println(each(unsafe.Pointer(h), 4), choose(true, nil, unsafe.Pointer(&packet[2])), choose(false, nil, unsafe.Pointer(h)))
	println(scope())
	saved = uintptr(unsafe.Pointer(&packet[3])) - uintptr(unsafe.Pointer(h))
	println(saved)
	bits := *(*[2]uint32)(unsafe.Pointer(&b))
	println(bits[0], bits[1])
	var arr [3]Header
	p := unsafe.Pointer(&arr)
	for i := uintptr(0); i < 3; i++ {
		(*Header)(unsafe.Add(p, i*unsafe.Sizeof(arr[0]))).Len = uint16(i + 1)
	}
	println(arr[0].Len, arr[1].Len, arr[2].Len, unsafe.Sizeof(arr))
	switch q := unsafe.Pointer(&arr[1]); q {
	case unsafe.Add(p, 8):
		println("second")
	default:
		println("other")
	}
	f := 2.5
	*(*uint64)(unsafe.Pointer(&f)) ^= 1 << 63
	println(*(*uint64)(unsafe.Pointer(&f)), f < 0)
}
'''

PROGRAMS = {
    "helpers": (HELPERS, (
        "24 8 4 8 16\n"
        "0 77 0 0 9 5\n"
        "4609434218613702656\n"
        "true\n"
        "1\n"
        "4 4 100 40\n"
        "2 3 20 30\n"
        "abc 8\n"
        "101 5 hell\n"
        "6 0\n"
        "true true true\n"
        "1 24 16\n"
        "true 0 true\n"
        "true\n"
    )),
    "spans": (SPANS, (
        "221 297520349 4614500769264041984 false\n"
        "22333444 0\n"
        "24 1 16 8 8 2\n"
        "24 2 16 8\n"
        "1 1 4 4 2\n"
        "2 9\n"
        "6 5\n"
        "9 5 6 4 2 3\n"
        "3 3 4 4\n"
        "53 17 0\n"
        "9 0 0 4\n"
        "14 false 0 false\n"
        "0 0 true\n"
        "unsafely 8 sa true true\n"
        "0 117\n"
        "1 110\n"
        "2 115\n"
        "Unsafely\n"
        "99 116\n"
        "con 0\n"
        "2 2 2\n"
        "3203334144\n"
        "true true 0\n"
    )),
    "records": (RECORDS, (
        "7 0 2 1 239 190 173 222 \n"
        "true 8 8\n"
        "-5 0\n"
        "196 2 -1\n"
        "714\n"
        "3\n"
        "0 256\n"
        "1 2 3 24\n"
        "second\n"
        "13836183955189006336 true\n"
    )),
}
HEADER = 'package main\nimport "unsafe"\n'
FAILURE = HEADER + """var n = {n}
var x [4]int32
func f() int {{ println("f"); return 1 }}
func main() {{
	s := unsafe.Slice(&x[0], len(x))
	var none *int32
	var null *byte
	_, _, _ = s, none, null
	{body}
}}
"""
# The runtime text of each terminal failure; exit status 2.
FAILURES = {
    "slice-negative": (-1, "_ = unsafe.Slice(&x[0], n)", "unsafe.Slice: len out of range"),
    "slice-nil": (1, "_ = unsafe.Slice(none, n)", "unsafe.Slice: ptr is nil and len is not zero"),
    "slice-overflow": (1 << 62, "_ = unsafe.Slice(&x[0], n)", "unsafe.Slice: len out of range"),
    "slice-unsigned-overflow": (1 << 46, "_ = unsafe.Slice(&x[0], uint64(n)<<17)", "unsafe.Slice: len out of range"),
    "string-negative": (-1, "_ = unsafe.String((*byte)(unsafe.Pointer(&x)), n)", "unsafe.String: len out of range"),
    "string-nil": (1, "_ = unsafe.String(null, n)", "unsafe.String: ptr is nil and len is not zero"),
    "index-high": (4, "println(s[n])", "index out of range [4] with length 4"),
    "index-negative": (-1, "println(s[n])", "index out of range [-1]"),
    "index-of-nil": (0, "s = nil; println(s[n])", "index out of range [0] with length 0"),
    "view-capacity": (5, "_ = s[:n]", "slice bounds out of range [:5] with capacity 4"),
    "view-order": (3, "_ = s[n:2]", "slice bounds out of range [3:2]"),
    "view-low": (5, "_ = s[n:]", "slice bounds out of range [5:4]"),
    "view-negative": (-2, "_ = s[n:]", "slice bounds out of range [-2:]"),
    # The right operand is evaluated before the index check of the store.
    "store-after-operands": (7, "s[n] = int32(f())", "f\npanic: runtime error: index out of range [7] with length 4"),
}


def failure_program(name):
    n, body, text = FAILURES[name]
    message = text if text.startswith("f\n") else "panic: runtime error: " + text
    return FAILURE.format(n=n, body=body), message + "\n"


@pytest.mark.parametrize("name", sorted(PROGRAMS))
@pytest.mark.parametrize("target", TARGETS)
def test_programs_lower_to_ir_for_each_target_without_a_tool(name, target, monkeypatch):
    from tests.go.test_execution import forbid_external_compiler
    forbid_external_compiler(monkeypatch)
    text = str(compile_go(PROGRAMS[name][0], name + ".go", target_triple=target))
    # The package has no run-time counterpart: no call or symbol names it.
    assert not [line for line in text.splitlines() if "@" in line and "unsafe" in line and "constant" not in line]


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_owned_programs_print_the_expected_values(name, tmp_path):
    text, expected = PROGRAMS[name]
    built, binary = build(tmp_path, name, text)
    assert built == 0
    assert run(binary) == (0, "", expected)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("name", sorted(FAILURES))
def test_owned_run_time_checks_end_the_program(name, tmp_path):
    text, expected = failure_program(name)
    built, binary = build(tmp_path, name, text)
    assert built == 0
    assert run(binary) == (2, "", expected)


@pytest.mark.integration
@pytest.mark.pcc_gate(unavailable=None if REFERENCE else "reference unrun: no Go toolchain (PCC_GO_REFERENCE or go)")
@pytest.mark.xdist_group(name="go-reference")
def test_reference_prints_the_same_values_and_failures(tmp_path):
    cache = os.environ.get("PCC_GO_REFERENCE_CACHE")
    env = dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off", GOSUMDB="off", GOWORK="off",
               GO111MODULE="off", CGO_ENABLED="0", GOCACHE=cache or str(tmp_path / "cache"))
    cases = {name: (text, 0, expected) for name, (text, expected) in PROGRAMS.items()}
    for name in FAILURES:
        text, expected = failure_program(name)
        cases[name] = (text, 2, expected)
    with reference_build_slot(cache):
        for name, (text, status, expected) in cases.items():
            source = tmp_path / (name + ".go")
            source.write_text(text)
            subprocess.run([REFERENCE, "build", "-o", str(tmp_path / name), str(source)],
                           env=env, check=True, capture_output=True, timeout=REFERENCE_BUILD_SECONDS)
            code, output, error = run(tmp_path / name)
            assert (code, output) == (status, ""), name
            assert (error if status == 0 else error[:len(expected)]) == expected, name


LAYOUTS = """
type Empty struct{}
type Mixed struct{ A uint8; B uint64; C uint16 }
type Nested struct{ X [3]Mixed; Y int8 }
type Text struct{ N int8; S string }
type Raw struct{ Data unsafe.Pointer; Len int }
type Named uint16
"""
SIZES = (
    ("int8(0)", 1, 1), ("true", 1, 1), ("int16(0)", 2, 2), ("Named(0)", 2, 2), ("'x'", 4, 4), ("float32(0)", 4, 4),
    ("0", 8, 8), ("1.5", 8, 8), ("uintptr(0)", 8, 8), ("unsafe.Pointer(nil)", 8, 8), ("(*int8)(nil)", 8, 8),
    ('"text"', 16, 8), ("Empty{}", 0, 1), ("[0]uint64{}", 0, 8), ("[5]uint16{}", 10, 2),
    ("Mixed{}", 24, 8), ("Nested{}", 80, 8), ("Text{}", 24, 8), ("Raw{}", 16, 8), ("unsafe.Slice((*int8)(nil), 0)", 24, 8),
)


@pytest.mark.parametrize("target", TARGETS)
def test_sizes_and_alignments_are_typed_constants(target):
    lines = []
    for index, (value, size, align) in enumerate(SIZES):
        # A constant array length accepts only a constant; the difference
        # overflows uintptr unless both constants are exact.
        lines.append(f"const s{index} = unsafe.Sizeof({value}) - {size}\nconst a{index} uintptr = unsafe.Alignof({value}) - {align}\n"
                     f"var v{index} [1 - s{index} - a{index}]int8\n")
    used = "".join(f"_ = v{index}[0];" for index in range(len(SIZES)))
    compile_go(HEADER + LAYOUTS + "".join(lines) + "func main(){" + used + "}\n", "sizes.go", target_triple=target)
    with pytest.raises(GoDiagnostic, match="overflow|negative|representable"):
        compile_go(HEADER + "const wrong = unsafe.Sizeof(int8(0)) - 2\nfunc main(){}\n", target_triple=target)


ACCEPTED = (
    ("", "var p *struct{ A, B int }; const b = unsafe.Offsetof(p.B); println(b)"),
    ("", "x := 1; p := unsafe.Pointer(&x); q := unsafe.Pointer(uintptr(p)); println(*(*int)(q))"),
    ("", "x := 1; p := unsafe.Pointer(&x); if u := uintptr(p); u != 0 { println(u%8) }"),
    ("func f(p unsafe.Pointer) { saved = uintptr(p) }\nvar saved uintptr", "x := 1; f(unsafe.Pointer(&x))"),
    ("func f(p unsafe.Pointer) { switch p { case nil: println(0) } }", "x := 1; f(unsafe.Pointer(&x)); f(nil)"),
    ("type S struct{ p unsafe.Pointer; n int }", "println(unsafe.Sizeof(S{}), unsafe.Offsetof(S{}.n))"),
    ("func f[T any](x T) uintptr { return 1 << unsafe.Sizeof(x) }", "println(f(int8(1)), f(int64(1)))"),
    ("var g [4]byte\nfunc f() string { return unsafe.String(&g[0], 4) }", "println(f())"),
    ("func f(s string) string { return unsafe.String(unsafe.StringData(s), 1) }", 'println(f("ab"))'),
    ("", 'var b [4]byte; s := unsafe.String(&b[0], 4); println(s, len(s), s == "x")'),
)


@pytest.mark.parametrize("declarations,body", ACCEPTED)
def test_accepted_forms(declarations, body):
    assert str(compile_go(HEADER + declarations + "\nfunc main() { " + body + " }\n"))


# Each is a source error at the token after the mark.
INVALID = (
    ("_ = unsafe.@Pointer(0)", "invalid conversion from untyped int to unsafe.Pointer"),
    ("x := 1; _ = @uintptr(&x)", "invalid conversion from *int to uintptr"),
    ("x := 1; _ = @int(unsafe.Pointer(&x))", "invalid conversion from unsafe.Pointer to int"),
    ("x := 1; p := unsafe.Pointer(&x); _ = *@p", "indirection requires a pointer"),
    ("x := 1; p := unsafe.Pointer(&x); _ = p @+ 1", "pointers permit only equality"),
    ("x := 1; p := unsafe.Pointer(&x); _ = p @== &x", "mismatched pointer operand types"),
    ("x := 1; var p unsafe.Pointer = @&x; _ = p", "cannot use *int as unsafe.Pointer"),
    ("x := 1; var p *int = unsafe.@Pointer(&x); _ = p", "cannot use unsafe.Pointer as *int"),
    ("_ = unsafe.@Missing(1)", "undefined: unsafe.Missing"),
    ("_ = unsafe.@Sizeof", "unsafe.Sizeof (built-in) must be called"),
    ("_ = unsafe.@Pointer", "unsafe.Pointer (type) is not an expression"),
    ("_ = unsafe.@Sizeof()", "not enough arguments for unsafe.Sizeof"),
    ("_ = unsafe.@Sizeof(1, 2)", "too many arguments for unsafe.Sizeof"),
    ("unsafe.@Sizeof(1)", "only function calls may be expression statements"),
    ("x := 1; _ = unsafe.Add(@&x, 1)", "cannot use *int as unsafe.Pointer"),
    ("x := 1; _ = unsafe.Add(unsafe.Pointer(&x), @1.5)", "unsafe.Add length must be an integer"),
    ("x := 1; _ = unsafe.Slice(@x, 1)", "unsafe.Slice argument is not a pointer: int"),
    ("x := 1; _ = unsafe.Slice(&x, @-1)", "unsafe.Slice length must not be negative"),
    ('x := 1; _ = unsafe.Slice(&x, @"a")', "unsafe.Slice length must be an integer"),
    ("x := 1; _ = unsafe.String(@&x, 1)", "cannot use *int as *uint8"),
    ("_ = unsafe.StringData(@1)", "cannot use untyped int as string"),
    ("_ = unsafe.SliceData(@1)", "unsafe.SliceData argument is not a slice: untyped int"),
    ("x := 1; s := unsafe.Slice(&x, 1); _ = s @== s", "slice can only be compared to nil"),
    ("x := 1; s := unsafe.Slice(&x, 1); _ = s[@-1]", "slice index must be nonnegative"),
    ("x := 1; s := unsafe.Slice(&x, 1); _ = s@[2:1]", "slice indices are not in ascending order"),
    ("unsafe := 1; _ = unsafe.@Sizeof(0)", "package selector is shadowed by local variable unsafe"),
)


def refused(source, monkeypatch):
    from pcc.frontends.go.lowering import Lowerer
    monkeypatch.setattr(Lowerer, "lower", lambda *_: pytest.fail("a refused unsafe program reached IR"))
    with pytest.raises(GoDiagnostic) as caught:
        compile_go(source, "refused.go")
    return caught.value


@pytest.mark.parametrize("body,message", INVALID)
def test_invalid_uses_are_source_errors(body, message, monkeypatch):
    line = "func main() { " + body + " }\n"
    error = refused(HEADER + line.replace("@", ""), monkeypatch)
    assert not isinstance(error, UnsupportedGo) and message in error.message
    assert (error.line, error.column) == (3, line.index("@") + 1)


@pytest.mark.parametrize("source,position,message", (
    (HEADER + "func main() {}\n", (2, 8), "imported and not used"),
    (HEADER + "type P unsafe.Pointer\nfunc (p P) m() {}\nfunc main() {}\n", (4, 7), "cannot be a defined pointer type"),
    (HEADER + "var x unsafe.pointer\nfunc main() {}\n", (3, 14), "unexported package member"),
    (HEADER + "func f[T any](x T) { const c = unsafe.Sizeof(x) }\nfunc main() {}\n", (3, 28), "is not a constant"),
))
def test_invalid_declarations_are_source_errors(source, position, message, monkeypatch):
    error = refused(source, monkeypatch)
    assert not isinstance(error, UnsupportedGo) and message in error.message
    assert (error.line, error.column) == position


# Valid Go that the checker cannot prove safe or cannot store yet.
ESCAPES = (
    # A pointer or string must not outlive the variable it views.
    ("", "var p unsafe.Pointer; { x := 1; p = unsafe.Pointer(&x) }; if p != nil { println(*(*int)(p)) }", "pointer-escape"),
    ("", "var p unsafe.Pointer; { x := 1; p = unsafe.Add(unsafe.Pointer(&x), 0) }; _ = p", "pointer-escape"),
    ("", "x := 1; s := unsafe.Slice(&x, 1); { y := 2; s = unsafe.Slice(&y, 1) }; println(s[0])", "pointer-escape"),
    ("", 's := "a"; { var b [4]byte; s = unsafe.String(&b[0], 4) }; println(s)', "pointer-escape"),
    ("func f() string { var b [4]byte; return unsafe.String(&b[0], 4) }", "", "pointer-escape"),
    ("func f() string { var b [4]byte; s := unsafe.String(&b[0], 4); return s[1:2] }", "", "pointer-escape"),
    ("func f() (r string) { var b [4]byte; r = unsafe.String(&b[0], 4); return }", "", "pointer-escape"),
    ("func f(p *byte) string { return unsafe.String(p, 4) }", "", "pointer-escape"),
    ("func f(s string) {}", "var b [4]byte; f(unsafe.String(&b[0], 4))", "pointer-escape"),
    ("var g string", "var b [4]byte; g = unsafe.String(&b[0], 4)", "pointer-escape"),
    ("type T struct{ s string }", "var b [4]byte; _ = T{unsafe.String(&b[0], 4)}", "pointer-escape"),
    ("", 'var b [4]byte; s := "a"; p := &s; *p = unsafe.String(&b[0], 4)', "pointer-escape"),
    # An address read back from an integer variable names no known storage.
    ("", "x := 1; u := uintptr(unsafe.Pointer(&x)); println(*(*int)(unsafe.Pointer(u)))", "pointer-nil"),
    ("", "x := 1; u := uintptr(unsafe.Pointer(&x)); p := unsafe.Pointer(u); if p != nil { println(*(*int)(p)) }", "pointer-escape"),
    ("", "_ = unsafe.Add(nil, 1)", "pointer-nil"),
    ("func f(p unsafe.Pointer) uint8 { return *(*uint8)(p) }", "", "pointer-nil"),
    ("func f() unsafe.Pointer { return nil }", "", "pointer-signatures"),
    # Strings and pointers inside reinterpreted storage would hide references.
    ("", 's := "abc"; _ = unsafe.Pointer(&s)', "unsafe-operations"),
    ("", "var x [2]uintptr; _ = (*string)(unsafe.Pointer(&x))", "unsafe-operations"),
    ("type T struct{ n int; s string }", "var t T; _ = unsafe.Pointer(&t)", "unsafe-operations"),
    # Go pads a record that ends in a zero-sized field.
    ("type Z struct{ X uint64; Z [0]byte }", "_ = unsafe.Offsetof(Z{}.X)", "unsafe-operations"),
    ("var p unsafe.Pointer", "", "pointer-storage"),
    ("type S struct{ p unsafe.Pointer }", "var s S; _ = s", "pointer-storage"),
    ("var a [2]unsafe.Pointer", "", "pointer-storage"),
    ("", "var p *unsafe.Pointer; _ = p", "pointer-storage"),
    # A borrowed view is not an allocated slice value.
    ("func f() []int { x := 1; return unsafe.Slice(&x, 1) }", "", "slice-storage"),
    ("func f(x []int) {}", "", "slice-storage"),
    ("", "x := 1; s := unsafe.Slice(&x, 1); _ = s[0:1:1]", "slice-storage"),
    ("", "x := 1; s := unsafe.Slice(&x, 1); _ = &s", "slice-storage"),
    ("", "x := byte(1); _ = string(unsafe.Slice(&x, 1))", "dynamic-string-conversion"),
    ("var g = unsafe.Slice(&h, 1)\nvar h int", "", "package-initialization"),
    ("type E struct{ R }\ntype R struct{ X int }", "_ = unsafe.Offsetof(E{}.X)", "embedded-fields"),
)


# The storage of a string follows it through every path to its use.
VIEW = "unsafe.String(&b[0], 4)"
STRING_PATHS = {
    "branch": 'func f(c bool) string { var b [4]byte; s := "a"; if c { s = VIEW }; return s }',
    "bare-result": "func f(c bool) (r string) { var b [4]byte; if c { r = VIEW }; return }",
    "parameter": "func f(s string, c bool) string { var b [4]byte; if c { s = VIEW }; return s }",
    "back-edge": 'func f() string { var b [4]byte; s, t := "a", "b"; for i := 0; i < 3; i++ { t = s; s = VIEW }; return t }',
    "swap": 'func f() string { var b [4]byte; s, t := "a", VIEW; s, t = t, s; return s }',
    "fallthrough": 'func f(n int) string { var b [4]byte; s := ""; switch n { case 1: s = VIEW; fallthrough; case 2: return s }; return "" }',
    "min": 'func f() string { var b [4]byte; return min("a", VIEW) }',
    "conversion": "type S string\nfunc f() S { var b [4]byte; return S(VIEW) }",
    "receiver": "type S string\nfunc (s S) M() {}\nfunc f() { var b [4]byte; S(VIEW).M() }",
    "string-data": "func f() string { var b [4]byte; s := VIEW; return unsafe.String(unsafe.StringData(s), 2) }",
    "slice-data": "func f() string { var b [4]byte; s := unsafe.Slice(&b[0], 4); return unsafe.String(unsafe.SliceData(s[1:]), 2) }",
    "generic-argument": "func g[T any](x T) T { return x }\nfunc f() string { var b [4]byte; return g(VIEW) }",
}


@pytest.mark.parametrize("path", sorted(STRING_PATHS))
def test_a_string_over_frame_storage_cannot_leave_by_any_path(path, monkeypatch):
    error = refused(HEADER + STRING_PATHS[path].replace("VIEW", VIEW) + "\nfunc main() {}\n", monkeypatch)
    assert isinstance(error, UnsupportedGo) and error.code == "go.unsupported.pointer-escape", str(error)


@pytest.mark.parametrize("declarations,body,code", ESCAPES)
def test_unproven_lifetimes_and_missing_storage_stay_explicit(declarations, body, code, monkeypatch):
    source = HEADER + declarations + "\nfunc main() { " + body + " }\n"
    error = refused(source, monkeypatch)
    assert isinstance(error, UnsupportedGo) and error.code == "go.unsupported." + code, str(error)
    assert error.line >= 3 and error.column >= 1


def test_dot_import_and_predeclared_alias_are_explicit(monkeypatch):
    dot = refused('package main\nimport . "unsafe"\nfunc main() { _ = Sizeof(0) }\n', monkeypatch)
    assert (dot.code, dot.line) == ("go.unsupported.unsafe-operations", 2)
    alias = refused('package main\nimport len "unsafe"\nfunc main() { _ = len.Sizeof(0) }\n', monkeypatch)
    assert (alias.code, alias.line) == ("go.unsupported.predeclared-shadowing", 2)


# The source supply is opened relative to a directory descriptor, which Windows lacks.
@pytest.mark.pcc_gate(platforms=("linux", "darwin"))
def test_unsafe_needs_no_supplied_package_and_no_link_owner(tmp_path):
    # A pinned plan that names unsafe has no other owner to wait for; the
    # runtime packages keep theirs.
    from tests.go.test_locked_source_plan import load, tiny
    plan = load(tmp_path, tiny(tmp_path, name="unsafe"))
    assert plan.unresolved({"unsafe"}) == ()
    units = {"main": (("m.go", 'package main;import "lib";func main(){println(lib.Size)}'),),
             "lib": (("l.go", 'package lib;import "unsafe";const Size=unsafe.Sizeof(uint32(0))'),)}
    assert str(compile_go_packages(units))
