"""Exercise mutable windows, borrowed slices and containers through real callers."""
import subprocess

import pytest

from pcc.driver.cli_program_link import PROGRAM_TARGETS
from tests.java.object_execution import DARWIN, HOST, UNAVAILABLE
from .library_programs import run_program, run_reference


GO = r"""package main
import "strings"

func main() {
    a := [6]byte{1, 2, 3, 4, 5, 6}
    n := copy(a[1:5], a[:])
    println(n, a[0], a[1], a[2], a[3], a[4], a[5])
    println(copy(a[:], a[2:5]))
    clear(a[3:5])
    println(a[0], a[1], a[2], a[3], a[4], a[5])
    println(copy(a[1:3], "ABC"), copy(a[6:], "x"))
    println(a[1], a[2])
    i := 2
    n = copy(a[i:5], []byte("xy"))
    println(n, a[i], a[i+1], copy(a[:0], []byte{8}))
    a[i], a[i+1] = a[i+1], a[i]
    println(a[2], a[3])
    x, y, ok := strings.Cut("a😀b😀c", "😀")
    println(x, y, ok)
    k, found := strings.CutPrefix(y, "b")
    s, tail := strings.CutSuffix(k, "d")
    println(s, found, tail, strings.TrimSuffix(strings.TrimPrefix(s, "😀"), "c") == "")
    before, after, yes := strings.Cut("abc", "z")
    println(before, len(after), yes)
    first, last, empty := strings.Cut("abc", "")
    println(len(first), last, empty)
}
"""

RUST = r"""fn width(s: &str, from: usize, to: usize) -> usize {
    match s.get(from..to) { Some(x) => x.len(), None => 99 }
}
fn middle<'a>(s: &'a str) -> Option<&'a str> {
    s.get(1..5)
}
fn main() {
    let s = "a😀bc";
    println!("{} {} {} {} {}", width(s, 1, 5), width(s, 2, 5), width(s, 1, 3), width(s, 6, 5), width(s, 7, 7));
    println!("{} {}", width(s, 0, 8), width(s, 7, 8));
    if let Some(x) = middle(s) { println!("{}", x.len()); }
    if let Some(x) = s.get(..=4) { println!("{}", x); }
    if let Some(x) = s.get(5..) { println!("{}", x); }
    if let Some(x) = s.get(..) { println!("{}", x); }
    if let Some(x) = s.get(0..=18446744073709551615usize) { println!("bad {}", x); }
    if let Some(x) = s.strip_prefix("a😀") { println!("{}", x); }
    if let Some(x) = s.strip_suffix("bc") { println!("{}", x); }
    match s.strip_prefix("z") { Some(_) => println!("bad"), None => println!("none") }
}
"""

PYTHON = r"""from io import BytesIO
from array import array

def check():
    stream = BytesIO(b"abcdef")
    view = stream.getbuffer()
    alias = view[1:5]
    view.release()
    for action in range(6):
        try:
            if action == 0:
                stream.write(b"z")
            elif action == 1:
                stream.write(b"")
            elif action == 2:
                stream.truncate(8)
            elif action == 3:
                stream.close()
            elif action == 4:
                stream.__init__(b"new")
            else:
                stream.__setstate__((b"new", 1, None))
        except BufferError:
            assert stream.tell() == 0 and stream.getvalue() == b"abcdef"
        else:
            raise AssertionError(action)
    print(stream.readinto(alias), stream.getvalue())
    alias[:] = alias[::-1]
    alias.release()
    print(stream.readinto1(bytearray(4)), stream.getvalue())
    stream.seek(1)
    try:
        stream.readinto(memoryview(bytearray(8))[::2])
    except TypeError:
        print(stream.tell())
    print(stream.write(b"z"), stream.getvalue())
    stream.close()
    a = array("H", [1, 2, 3, 4])
    with memoryview(a) as v:
        a.reverse()
        print(v[0], v[3])
        a.byteswap()
        print(v[0], v[3])
        v[::2] = v[::-2]
        print(a.tolist())
        a[::-1] = a
        print(a[::-2].tolist(), a[-99::-1].tolist())
        try:
            a.fromlist([1])
        except BufferError:
            print(len(a))
    a.fromlist([9])
    print(a[-1])
check()
"""

PROGRAMS = {
    "go": ("main.go", GO, "4 1 1 2 3 4 6\n3\n2 3 4 0 0 6\n2 0\n65 66\n2 120 121 0\n121 120\n"
                          "a b😀c true\n😀c true false true\nabc 0 false\n0 abc true\n"),
    "rust": ("main.rs", RUST, "4 99 99 99 0\n99 99\n4\na😀\nbc\na😀bc\nbc\na😀\nnone\n"),
    "python": ("main.py", PYTHON, "4 b'aabcdf'\n2 b'adcbaf'\n1\n1 b'azcbaf'\n4 1\n1024 256\n"
                                 "[256, 768, 768, 256]\n[256, 768] []\n4\n9\n"),
    "c": ("main.c", r"""#define _XOPEN_SOURCE 700
#include <string.h>
int main(void) {
    char b[] = "abcdef";
    memmove(b + 1, b, 4);
    memset(b + 3, 'x', 2);
    if (memcmp(b, "aabxxf", 6)) return 1;
    if (memccpy(b, "hi\0more", 256, 6) != b + 3) return 2;
    if (memccpy(b + 3, "ok", 'z', 2) != 0) return 3;
    return memcmp(b, "hi\0okf", 6) != 0;
}
""", ""),
    "cpp": ("main.cpp", r"""#include <string_view>
#include <cstring>
int main() {
    char b[] = "abcdef";
    std::string_view s(b, 6);
    std::char_traits<char>::move(b, s.substr(1, 4).data(), 4);
    if (std::memcmp(b, "bcdeef", 6)) return 1;
    std::char_traits<char>::assign(b + 1, 2, 'x');
    char16_t wide[2] = {0, 0};
    std::char_traits<char16_t>::assign(wide, 2, 0x1234);
    return std::memcmp(b, "bxxeef", 6) != 0 || wide[1] != 0x1234;
}
""", ""),
    "java": ("Main.java", r"""public class Main {
    public static void main(String[] args) {
        char[] a = "abcdef".toCharArray();
        "a😀b".getChars(1, 3, a, 1);
        System.arraycopy(a, 0, a, 1, 4);
        System.out.println(new String(a));
        StringBuilder b = new StringBuilder("a😀b");
        b.reverse().getChars(0, 4, a, 1);
        System.out.println(new String(a));
        try { "no".getChars(0, 3, a, 0); }
        catch (IndexOutOfBoundsException ex) { System.out.println(new String(a)); }
    }
}
""", "aa😀df\nab😀af\nab😀af\n"),
    "scala": ("Main.scala", r"""object Main {
    def main(args: Array[String]): Unit = {
        println("a😀b".substring(1, 3))
        println("a😀b".substring(3))
    }
}
""", "😀\nb\n"),
    "typescript": ("main.ts", r"""const a = [1, , 3, 4, 5]
a.copyWithin(1, 0, 4)
console.log(a.join(":"), 2 in a)
a.copyWithin(0, -3).fill(9, -2)
console.log(a.join(":"), 0 in a)
const b = new Uint16Array([0, 257, 514, 771, 1028, 5])
b.subarray(1, 5).reverse().copyWithin(1, 0, 3)
console.log(b.join(":"))
const words = new Uint32Array([2143289351, 1065353216])
new Float32Array(words.buffer).reverse()
console.log(words[0], words[1])
const obj = { n: 2 }
const values = [obj, null, null]
const sub = values.copyWithin(1, 0, 2).slice(1)
values.fill(null)
obj.n = 42
console.log(sub[0].n, sub[1] === null)
""", "1:1::3:4 false\n:3:4:9:9 false\n0:1028:1028:771:514:5\n1065353216 2143289351\n42 true\n"),
    "ocaml": ("main.ml", r"""let () =
  let data = Bytes.of_string "abcdef" in
  Bytes.blit data 0 data 1 4;
  let slice = Bytes.sub data 1 4 in
  Bytes.fill data 2 2 'x';
  String.blit "abZ" 2 data 4 1;
  print_endline (Bytes.to_string slice);
  (try Bytes.blit data 0 data 5 2 with Invalid_argument _ -> ());
  print_endline (Bytes.to_string data);
  let a = [| ref 1; ref 2; ref 3 |] in
  Array.blit a 0 a 1 2;
  Array.fill a 2 1 a.(0);
  a.(0) := 21;
  print_int (!(a.(1)) + !(a.(2))); print_newline ()
""", "abcd\naaxxZf\n42\n"),
    "scheme": ("main.scm", r"""(define s (string-copy "abcdef"))
(string-copy! s 0 s 1 4)
(display s) (newline)
(define v (vector s 2 3 4))
(vector-copy! v 0 v 1 3)
(string-fill! s #\x)
(display (vector-ref v 1)) (display (vector-ref v 3)) (newline)
(vector-fill! v (vector-ref v 1))
(display (eq? (vector-ref v 0) (vector-ref v 3))) (newline)
""", "aabcdf\nxxxxxx3\n#t\n"),
    "prolog": ("main.pl", r""":- initialization((atom_length('a😀é😀', 4), sub_atom('a😀é😀', 1, 2, 1, X),
  write(X), nl, findall(I, sub_atom('a😀é😀', I, 1, _, '😀'), L), write(L), nl)).
""", "😀é\n[1,3]\n"),
    "haskell": ("Main.hs", r"""{-# LANGUAGE MagicHash, UnboxedTuples #-}
import GHC.Exts
import GHC.ST
import GHC.Word
import Data.Array
bytes :: [Word8]
bytes = runST (ST $ \s0 -> case newByteArray# 6# s0 of
  (# s1, m #) -> case setByteArray# m 0# 6# 7# s1 of
    s2 -> case setByteArray# m 1# 2# 42# s2 of
      s3 -> case copyMutableByteArray# m 0# m 1# 4# s3 of
        s4 -> case unsafeFreezeByteArray# m s4 of
          (# s5, a #) -> (# s5, [W8# (indexWord8Array# a i) | I# i <- [0 .. 5]] #))
main :: IO ()
main = do
  print bytes
  let a = listArray (0, 2) [21, error "forced", 1] :: Array Int Int
  let b = a // [(1,21)]
  print (b ! 1 + a ! 0)
""", "[7,7,42,42,7,7]\n42\n"),
}


@pytest.mark.parametrize("target", PROGRAM_TARGETS)
def test_buffer_objects(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go import compile_go
    from pcc.frontends.rust import compile_rust

    go = compile_go(GO, target_triple=target)
    assert {"pcc_buffer_move", "pcc_buffer_fill", "pcc_byte_find"} <= set(go.globals)
    rust = compile_rust(RUST, target_triple=target).module
    assert {"pcc_utf8_boundary", "pcc_byte_prefix", "pcc_byte_suffix"} <= set(rust.globals)
    for module in (go, rust):
        assert module.requires_stdlib_runtime
        assert emit_owned_object(str(module), target)


@pytest.mark.parametrize("statement", ['copy("abc", a[:])', 'copy(a[:], 7)', 'copy(a[2:1], a[:])',
                                       'copy(a[:4], "x")', 'copy(a[:], []uint16{1})'])
def test_invalid_copy(statement):
    from pcc.frontends.go import GoDiagnostic, compile_go
    with pytest.raises(GoDiagnostic):
        compile_go("package main; func main() { a := [3]byte{}; " + statement + " }")


@pytest.mark.parametrize("case", ['fn bad(s: &str) -> Option<&\'static str> { s.get(..) }',
                                  "fn bad<'a,'b>(s: &'a str, p: &'b str) -> Option<&'b str> { s.strip_prefix(p) }",
                                  'fn bad(s: &str) { let x = s.get(1i32..); }',
                                  'fn bad(s: &str) { let x = s.get(1); }'])
def test_invalid_borrow_or_index(case):
    from pcc.frontends.rust import RustError, compile_rust
    with pytest.raises(RustError):
        compile_rust(case + " fn main() {}")


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("language", ("typescript", "ocaml", "scheme", "prolog", "haskell"))
def test_functional_buffers(language, tmp_path):
    """Use the allocation observer to catch a lost owner as well as wrong output."""
    from pcc.ir.functional import compile_program
    from tests.functional.execution import execute

    name, text, expected = PROGRAMS[language]
    if language in ("typescript", "prolog"):
        if language == "typescript":
            from pcc.frontends.typescript.lowering import compile_source
        else:
            from pcc.frontends.prolog.lowering import compile_source
        module = compile_source(text, name, HOST)
    else:
        if language == "ocaml":
            from pcc.frontends.ocaml.structures import elaborate
        elif language == "haskell":
            from pcc.frontends.haskell.programs import elaborate
        else:
            from pcc.frontends.scheme.programs import elaborate
        module = compile_program(elaborate(text, name), HOST)
    result = execute(module, tmp_path, rounds=2)
    assert (result.status, result.output, result.errors, result.growth) == (0, expected * 2, "", (0, 0))


@pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
@pytest.mark.parametrize("language", ("java", "scala"))
def test_managed_buffers(language, tmp_path):
    from tests.java.object_execution import PROGRAM, compile_for_host, link_program, run_call

    name, text, expected = PROGRAMS[language]
    if language == "java":
        source = text.replace("main(String[] args)", "run(int selector)")
        compilation = compile_for_host({name: source}, "Main")
    else:
        from pcc.frontends.scala import compile_source
        source = text.replace("main(args: Array[String])", "run(selector: Int)")
        compilation = compile_source(source, entry="run", descriptor="(I)V", target=HOST)
    exe = tmp_path / PROGRAM
    exe.write_bytes(link_program(compilation))
    exe.chmod(0o755)
    result = run_call(exe, 0)
    assert (result.status, result.output, result.errors) == (0, expected, "")


@pytest.mark.pcc_gate(unavailable=None if HOST == DARWIN else "uses the Mach-O standalone link")
@pytest.mark.parametrize("language", ("go", "rust", "c", "cpp"))
def test_freestanding_buffers(language, tmp_path, monkeypatch):
    """Link the actual PCC leaves. C++ also needs its exception and allocation support."""
    from pcc.backend.macho_exec import link_executable
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.driver.cli_program_link import main_object
    from tests.java.object_execution import _provider_object, c_object, provider_objects

    name, text, output = PROGRAMS[language]
    if language in ("c", "cpp"):
        obj = c_object(name, tmp_path / name, text)
        objects = [obj, _provider_object("freestanding_mem_str", HOST, None)]
        if language == "cpp":
            from pcc.frontends.cpp.exception_runtime import support_units
            from tests.darwin_system_library import lend_system_library
            objects.extend(emit_owned_object(str(unit[1]), HOST) for unit in support_units(HOST))
            lend_system_library(monkeypatch)
    else:
        if language == "go":
            from pcc.frontends.go import GO_MAIN_SYMBOL, compile_go
            module, symbol = compile_go(text, target_triple=HOST), GO_MAIN_SYMBOL
        else:
            from pcc.frontends.rust import compile_rust
            compiled = compile_rust(text, target_triple=HOST)
            module, symbol = compiled.module, compiled.symbols["main"]
        objects = [main_object(symbol, HOST), emit_owned_object(str(module), HOST), *provider_objects(module)]
    exe = tmp_path / "program"
    exe.write_bytes(link_executable(objects, entry="_main"))
    exe.chmod(0o755)
    result = subprocess.run([exe], timeout=15, capture_output=True, text=True)
    expected = ("", output) if language == "go" else (output, "")
    assert (result.returncode, result.stdout, result.stderr) == (0, *expected)


@pytest.mark.integration
@pytest.mark.parametrize("language", PROGRAMS)
def test_buffer_program(language, tmp_path, pcc_runtime_archive, monkeypatch):
    run_program(language, PROGRAMS[language], tmp_path, pcc_runtime_archive, monkeypatch)


@pytest.mark.integration
@pytest.mark.parametrize("language", ("python", "go", "rust", "typescript", "c", "cpp", "ocaml", "haskell", "java"))
def test_buffer_reference(language, tmp_path):
    run_reference(language, PROGRAMS[language], tmp_path)
