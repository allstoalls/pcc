"""Growth, concatenation, splitting and replacement through the twelve program entries."""
import pytest

from pcc.driver.cli_program_link import PROGRAM_TARGETS
from tests.functional.execution import HOST, UNAVAILABLE, execute
from .library_programs import run_program, run_reference


PYTHON = r'''import gc
import weakref
from io import BytesIO

def views():
    stream = BytesIO(b"abcdef")
    ref = weakref.ref(stream)
    parent = stream.getbuffer()
    last = parent[1:].toreadonly()
    other = stream.getbuffer().cast("H")
    print(parent.obj is last.obj, parent.obj is other.obj)
    parent.release()
    del stream
    gc.collect()
    print(ref() is not None, last.tobytes())
    other.release()
    print(ref() is not None)
    last.release()
    gc.collect()
    print(ref() is None)

def resize():
    stream = BytesIO(b"abc")
    with stream.getbuffer() as v:
        exporter = v.obj
        tail = v[-2:]
    stream.seek(0, 2)
    try:
        stream.write(b"def")
    except BufferError:
        print(stream.getvalue(), stream.tell())
    tail.release()
    stream.write(b"def")
    with memoryview(exporter) as fresh:
        fresh[1] = 120
        print(fresh.tobytes())
    stream.close()

def buffers():
    a = bytearray(b"a")
    for i in range(7):
        a.extend(a[:])
    a[1:127] = b"::a::a"
    print(a, a.split(b"::", 1), a.rsplit(b"::", 1))
    print((a + b"!").replace(b"::", b"XYZ"))
    print(bytes(a).replace(b"", b"-", 3), a.replace(a, b""))
    print(b"aaaaa".replace(b"aa", b"x"), b"a\0b".replace(b"\0", b"::"))
    print(b"".replace(b"", b"abc"), b"ab".replace(b"", b"-"))
    x = bytes(bytearray(b"abc"))
    print(x.replace(b"z", b"xx") is x, x.replace(b"a", b"a") is x, x.replace(b"", b"") is x)
    print(x.split(b"d")[0] is x, x.rsplit(b"a", 0)[0] is x, x.split(None, 0)[0] is x)
    print(b"-".join([x]) is x, x * 1 is x, x + b"" is x, b"" + x is x)
    print(b":".join([b"ab"] * 65).count(b":"), bytearray(b":").join((x, memoryview(x), a)))

class Change:
    def __init__(self, data, sep):
        self.data = data
        self.sep = sep

    def __index__(self):
        self.data[:] = b"new::abc"
        self.sep[:] = b":"
        return 1

def changed_input():
    data, sep = bytearray(b"old"), bytearray(b"::")
    print(data.split(sep, Change(data, sep)))
    data, sep = bytearray(b"old"), bytearray(b"::")
    print(data.rsplit(sep, Change(data, sep)))

views()
resize()
buffers()
changed_input()
'''

GO = r'''package main
import "bytes"
import "strings"
func main() {
    raw := [8]byte{'a', ':', ':', 'b', ':', ':', 'c', '!'}
    head, tail, ok := bytes.Cut(raw[:7], []byte("::"))
    println(len(head), cap(head), len(tail), cap(tail), ok)
    tail[0] = 'x'
    head[0] = 'y'
    println(raw[0], raw[3])
    part, yes := bytes.CutPrefix(tail, []byte("x"))
    end, no := bytes.CutSuffix(part, []byte("!!"))
    println(len(part), cap(end), yes, no)
    t := bytes.TrimSuffix(bytes.TrimPrefix(end, []byte("::")), []byte("c"))
    println(len(t), cap(t))
    a, b, missing := bytes.Cut(raw[:], []byte("z"))
    println(len(a), cap(a), len(b), cap(b), missing)
    x, y, present := bytes.Cut(raw[1:5], []byte(""))
    println(len(x), len(y), present)
    text := strings.Join([]string{"a", "😀", "b"}, "::")
    println(text, strings.Index(text, "b"))
    println(strings.ReplaceAll(text, "::", "-"), strings.Replace("aaa", "a", "x", 2))
    println(strings.ReplaceAll("a😀", "", "/"), strings.Repeat("xy", 3))
    println(strings.Join([]string{strings.Clone(text), text[:1]}, "|"))
    println(len(strings.Repeat("a", 0)), strings.Replace("aba", "a", "x", -1))
    println(strings.Join([]string{2: "b", 0: "a"}, ":"), len(strings.Join([]string{}, ",")))
    first, rest, found := strings.Cut(text, strings.Repeat(":", 2))
    println(first, strings.TrimSuffix(rest, "::b"), found)
}
'''

RUST = r'''fn lengths(s: &str, sep: &str) -> usize {
    match s.split_once(sep) {
        Some((a, b)) => a.len() * 10 + b.len(),
        None => 99
    }
}
fn pair<'a>(s: &'a str, sep: &str) -> Option<(&'a str, &'a str)> {
    s.split_once(sep)
}
fn main() {
    let text = "a😀b😀c";
    println!("{} {} {}", lengths(text, "😀"), lengths(text, ""), lengths(text, "z"));
    if let Some((a, b)) = pair(text, "😀") { println!("{} {}", a.len(), b.len()); }
    if let Some((a, b)) = text.rsplit_once("😀") { println!("{} {}", a, b); }
    if let Some((a, b)) = text.split_at_checked(5) { println!("{} {}", a, b); }
    match text.split_at_checked(2) { Some(_) => println!("wrong"), None => println!("boundary") }
    let mut out = "a😀".replace("", "/");
    out.push_str("!");
    println!("{} {}", out, out.len());
    println!("{} {}", "aaa".replacen("a", "xx", 2), "xy".repeat(3));
    let mut s = "first".to_owned();
    s.reserve(32);
    s.clear();
    println!("{} {}", s.is_empty(), s.capacity() >= 37);
    for _i in 0..5 { s.push_str("ab"); }
    let moved = s;
    println!("{} {}", moved, "".to_string().len());
}
'''

PROGRAMS = {
    "python": ("main.py", PYTHON, """True False
True b'bcdef'
True
True
b'abc' 3
b'axcdef'
bytearray(b'a::a::aa') [bytearray(b'a'), bytearray(b'a::aa')] [bytearray(b'a::a'), bytearray(b'aa')]
bytearray(b'aXYZaXYZaa!')
b'-a-:-:a::aa' bytearray(b'')
b'xxa' b'a::b'
b'abc' b'-a-b-'
True False True
True True False
True True True True
64 bytearray(b'abc:abc:a::a::aa')
[bytearray(b'new'), bytearray(b':abc')]
[bytearray(b'new:'), bytearray(b'abc')]
"""),
    "go": ("main.go", GO, "1 8 4 5 true\n121 120\n3 4 true false\n0 2\n8 8 0 0 false\n0 4 true\n"
           "a::😀::b 9\na-😀-b xxa\n/a/😀/ xyxyxy\na::😀::b|a\n0 xbx\na::b 0\na 😀 true\n"),
    "rust": ("main.rs", RUST, "16 11 99\n1 6\na😀b c\na😀 b😀c\nboundary\n"
             "/a/😀/! 9\nxxxxa xyxyxy\ntrue true\nababababab 0\n"),
    "c": ("main.c", r'''#define _XOPEN_SOURCE 700
#include <string.h>
#include <stdlib.h>
int main(void) {
    char *p = malloc(3);
    if (!p) return 1;
    memcpy(p, "ab", 3);
    char *q = realloc(p, 16);
    if (!q) { free(p); return 2; }
    strncat(q, "::cd:ef!", 7);
    char *tail = 0;
    char *s = strtok_r(q, ":", &tail);
    if (!s || strcmp(s, "ab")) return 3;
    s = strtok_r(0, ":", &tail);
    if (!s || strcmp(s, "cd")) return 4;
    memcpy(s, "XY", 2);
    if (strcmp(q + 4, "XY") || strcmp(strtok_r(0, ":", &tail), "ef")) return 5;
    free(q);
    return 0;
}
''', ""),
    "cpp": ("main.cpp", r'''#include <string>
#include <cstring>
int main() {
    std::string s("abcdefghijklmno");
    s.append(s.data() + 2, 5);
    if (s.size() != 20 || s.capacity() < s.size()) return 1;
    s.replace(1, 3, s.data() + 15, 5);
    if (s.size() != 22) return 2;
    std::string part = s.substr(1, 5);
    return std::memcmp(part.data(), "cdefg", 5) != 0;
}
''', ""),
    "java": ("Main.java", r'''public class Main {
    public static void main(String[] args) {
        StringBuilder b = new StringBuilder(1);
        b.append("a").insert(1, "😀b").insert(0, 'x');
        System.out.println(b.capacity());
        System.out.println(b.replace(1, 4, "long").toString());
        System.out.println(b.replace(1, 99, "").toString());
        System.out.println("ab".concat("c").replace("", "-"));
        System.out.println("a😀😀b".replace("😀", "qq"));
        System.out.println("aaaaa".replace("aa", "x"));
        System.out.println("ab".replace("b", ""));
        try { b.replace(-1, 0, "z"); }
        catch (IndexOutOfBoundsException ex) { System.out.println(b.toString()); }
    }
}
''', "10\nxlongb\nx\n-a-b-c-\naqqqqb\nxxa\na\nx\n"),
    "scala": ("Main.scala", r'''object Main {
    def main(args: Array[String]): Unit = {
        println("ab".concat("😀").replace("ab", "xyz"))
        println("a::b::c".replace("::", "/"))
    }
}
''', "xyz😀\na/b/c\n"),
    "typescript": ("main.ts", r'''const a = [1,,3,4]
console.log(a.splice(1, 2, 8, 9, 10, 11).join(":"), a.join(":"))
console.log(a.splice(-4, 3, 5).join(":"), a.join(":"))
const s = "a😀".concat("::b::")
console.log(s.split("::").join("|"), s.replaceAll("::", "/"))
console.log("aaaaa".replaceAll("aa", "x"), "ab".replaceAll("", "-"), "é".replace("é", ""))
console.log("ab".replace("a", "$&X"), "xyz".replace("y", s => s + s))
console.log("\u1200\u4100".replace("A", "x").length)
const units = "😀xy".split("", 3)
console.log(units.length, units.join(""), "ab:cd:ef".split(":", 2).join(":"))
const copy = a.concat([, 6])
copy.unshift(-1, 0)
copy.push(7, 8)
console.log(copy.shift(), copy.join("/"), 5 in copy)
const changing = ["abc", "def", "ghi"]
console.log(changing.join({ toString() { changing.length = 1; return ":" } }))
console.log("😃".repeat(3).concat("|", 123, "ab".repeat(0)))
''', ":3 1:8:9:10:11:4\n9:10:11 1:8:5:4\na😀|b| a😀/b/\nxxa -a-b- \naXb xyyz\n2\n"
     "3 😀x ab:cd\n-1 0/1/8/5/4//6/7/8 false\nabc::\n😃😃😃|123\n"),
    "ocaml": ("main.ml", r'''let () =
  let b = Buffer.create 1 in
  Buffer.add_bytes b (Bytes.cat (Bytes.of_string "a:") (Bytes.of_string ":b"));
  Buffer.add_buffer b b;
  Buffer.add_substring b "xyz" 1 2;
  print_endline (Buffer.contents b);
  Buffer.truncate b 5;
  print_endline (String.concat "|" (String.split_on_char ':' (Buffer.sub b 0 5)));
  let parts = Bytes.split_on_char ':' (Bytes.of_string ":xx:") in
  List.iter (fun x -> print_int (Bytes.length x)) parts;
  print_newline ();
  Buffer.reset b;
  Buffer.add_subbytes b (Bytes.of_string "0123") 1 2;
  print_endline (Buffer.contents b ^ "!")
''', "a::ba::byz\na||ba\n020\n12!\n"),
    "scheme": ("main.scm", r'''(define s (string-append "alpha:" "beta"))
(define tail (substring s 6 (string-length s)))
(string-copy! "GAMMA" 0 s 0 5)
(display (string-join (list s tail) "|")) (newline)
(define out (open-output-string))
(do ((i 0 (+ i 1))) ((= i 40)) (display tail out))
(display (string-length (get-output-string out))) (newline)
''', "GAMMA:beta|beta\n160\n"),
    "prolog": ("main.pl", r'''grow(0, A) :- atom_length(A, N), write(N), nl.
grow(N, A) :- N > 0, atom_concat(A, z, B), M is N - 1, grow(M, B).
:- initialization((atom_concat('a😀', '::b', A), atom_concat('a😀', Tail, A),
    sub_atom(Tail, 2, 1, 0, B), atom_concat('a😀/', B, C), write(C), nl, grow(150, x))).
''', "a😀/b\n151\n"),
    "haskell": ("Main.hs", r'''import Data.Array.Byte
import GHC.Exts (fromList, toList)
main :: IO ()
main = do
  let a = fromList [1,2,3] :: ByteArray
  let b = fromList [4,5] :: ByteArray
  let (l, r) = splitAt 3 (toList (a <> b))
  print (l ++ [9] ++ tail r)
  print (length (toList (mconcat (replicate 40 a))))
''', "[1,2,3,9,5]\n120\n"),
}


@pytest.mark.integration
@pytest.mark.parametrize("language", PROGRAMS)
def test_growth_program(language, tmp_path, pcc_runtime_archive, monkeypatch):
    run_program(language, PROGRAMS[language], tmp_path, pcc_runtime_archive, monkeypatch)


@pytest.mark.integration
@pytest.mark.parametrize("language", ("python", "go", "rust", "typescript", "c", "cpp", "ocaml", "haskell", "java"))
def test_growth_reference(language, tmp_path):
    run_reference(language, PROGRAMS[language], tmp_path)


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
def test_typescript_growth_releases_temporaries(tmp_path):
    from pcc.frontends.typescript.lowering import compile_source

    name, text, expected = PROGRAMS["typescript"]
    module = compile_source(text, name, HOST)
    for symbol in ("pcc_buffer_capacity", "pcc_buffer_concat", "pcc_buffer_join",
                   "pcc_buffer_repeat", "pcc_buffer_replace", "pcc_units_find"):
        assert symbol in module.globals
    result = execute(module, tmp_path, rounds=2)
    assert (result.status, result.output, result.errors, result.growth) == (0, expected * 2, "", (0, 0))


@pytest.mark.parametrize("target", PROGRAM_TARGETS)
def test_split_objects(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go import compile_go
    from pcc.frontends.rust import compile_rust
    for module in (compile_go(GO, target_triple=target), compile_rust(RUST, target_triple=target).module):
        assert "pcc_byte_find" in module.globals
        assert emit_owned_object(str(module), target)


def test_split_borrows_the_receiver():
    from pcc.frontends.go import GoDiagnostic, compile_go
    from pcc.frontends.rust import RustError, compile_rust
    with pytest.raises(GoDiagnostic, match="writable cut results"):
        compile_go('package main; import "bytes"; func main(){ a,_,_:=bytes.Cut([]byte("ab"),[]byte("a")); a[0]=1 }')
    with pytest.raises(RustError):
        compile_rust("fn f<'a, 'b>(s:&'a str, p:&'b str) -> Option<(&'b str, &'b str)> { s.split_once(p) }")
    with pytest.raises(RustError):
        compile_rust("fn f<'a, 'b>(s:&'a str, p:&'b str) -> &'b str { "
                     "match s.split_once(p) { Some((a, _)) => a, None => p } }")


def test_local_string_ownership():
    from pcc.frontends.go import GoDiagnostic, compile_go
    from pcc.frontends.rust import RustError, compile_rust

    for body in ('return strings.Clone(s)', 'v := strings.Clone(s); return v[:1]',
                 '_, tail, _ := strings.Cut(strings.Repeat(s, 2), ":"); return tail',
                 'return strings.TrimPrefix(strings.Clone(s), "abc")'):
        with pytest.raises(GoDiagnostic, match="local variable"):
            compile_go('package main; import "strings"; func f(s string) string { ' + body + ' }; func main(){}')
    with pytest.raises(GoDiagnostic, match="single evaluation"):
        compile_go('package main; import "strings"; func main(){ for len(strings.Clone("a")) > 0 {} }')
    with pytest.raises(RustError, match="moved"):
        compile_rust('fn main(){ let s = "x".to_owned(); let _t = s; println!("{}", s); }')
    with pytest.raises(RustError, match="immutable"):
        compile_rust('fn main(){ let s = "x".to_string(); s.push_str("x"); }')
