"""Shared byte operations through the twelve language commands.

Byte offsets in Rust and Go, UTF-16 offsets in Java, Scala and TypeScript,
code point offsets in Python. Compare the same inputs with independent tools.
"""
import os
import shutil
import subprocess
import sys

import pytest

from pcc.driver.cli_core import cli_main
from pcc.driver.cli_program_link import PROGRAM_TARGETS


@pytest.mark.parametrize("target", PROGRAM_TARGETS)
def test_cross_target_text_objects(target):
    from pcc.backend.owned_object_emit import emit_owned_object
    from pcc.frontends.go import compile_go
    from pcc.frontends.rust import compile_rust

    for module in (compile_go(GO, target_triple=target), compile_rust(RUST, target_triple=target).module):
        assert {"pcc_byte_find", "pcc_byte_rfind", "pcc_byte_prefix", "pcc_byte_suffix"} <= set(module.globals)
        assert emit_owned_object(str(module), target)


@pytest.mark.parametrize("expression", ['bytes.Index("hello", nil)', 'bytes.Equal([]byte("a"), []uint16{1})',
                                         'bytes.IndexByte([]byte(""), 256)', 'bytes.Count(nil)'])
def test_bytes_admission_requires_correct_types_and_arity(expression):
    from pcc.frontends.go import GoDiagnostic, compile_go

    with pytest.raises(GoDiagnostic):
        compile_go('package main; import "bytes"; func main(){ println(' + expression + ') }')


@pytest.mark.parametrize("expression", ['s.find(1)', 's.contains("a","b")', 's.ends_with()', 's.is_char_boundary(1i32)'])
def test_str_admission_requires_a_supported_pattern_or_index(expression):
    from pcc.frontends.rust import RustError, compile_rust

    with pytest.raises(RustError):
        compile_rust('fn main(){let s="abc"; let x=' + expression + ';}')


GO = r"""package main
import (
    "bytes"
    "strings"
    u "unicode/utf8"
)
func count(s string) int { return bytes.Count([]byte(s), []byte("")) }
func main() {
    text := "a😀ababa\x00ab"
    println(strings.Index(text, "aba"), strings.LastIndex(text, "aba"), strings.IndexByte(text, 0), strings.LastIndexByte(text, 'b'))
    println(strings.Contains(text,"ba"), strings.HasPrefix(text, "a😀"), strings.HasSuffix(text,"\x00ab"), strings.Compare("\xff", "a"))
    println(strings.Count("ababa","aba"), strings.Count(text,""), count("\xe2\x82"), strings.LastIndex(text, ""))
    a := [5]byte{0, 255, 0, 255, 1}
    println(bytes.Index(a[:], []byte{255, 0}), bytes.LastIndex(a[:], []byte{255}), bytes.IndexByte(a[:], 0), bytes.LastIndexByte(a[:],255))
    println(bytes.Contains(a[:], []byte{255,1}), bytes.Equal(nil, []byte("")), bytes.Compare(nil,a[:]), bytes.HasPrefix(a[:], []byte{0,255}), bytes.HasSuffix(a[:],nil))
    println(u.RuneCountInString(text), u.RuneCount([]byte{255,128}), u.ValidString(text), u.Valid([]byte{192,128}), u.ValidString("\xed\xa0\x80"))
    println(u.FullRuneInString("\xe2\x82"), u.FullRune([]byte{255}), u.RuneLen(-1), u.RuneLen(0x10000), u.ValidRune(0xd800), u.ValidRune(u.MaxRune))
}
"""

RUST = r"""fn index(text: &str, needle: &str) -> usize {
    match text.find(needle) { Some(i) => i, None => 999 }
}
fn main(){
    let s = "a😀ababa\0ab";
    println!("{} {} {} {}", index(s,"aba"), index(s,"xy"), index(s,""), index(s,"\0"));
    println!("{} {} {}", s.contains("😀"), s.starts_with("a😀"), s.ends_with("\0ab"));
    println!("{} {} {} {}", s.is_char_boundary(2), s.is_char_boundary(5), s.is_char_boundary(s.len()), s.is_char_boundary(14));
    println!("{} {}", match s.rfind("aba") { Some(i)=>i, None=>999 }, match s.rfind("") { Some(i)=>i, None=>999 });
}
"""

PROGRAMS = {
    "go": ("main.go", GO, "5 7 10 12\ntrue true true 1\n1 11 3 13\n1 3 0 3\ntrue true -1 true true\n"
                          "10 2 true false false\nfalse true -1 4 false true\n"),
    "rust": ("main.rs", RUST, "5 999 0 10\ntrue true true\nfalse true true false\n7 13\n"),
    "python": ("main.py", r"""def f(text):
    print(text.find("aba"), text.rfind("aba"), text.count("aba"), text.find("\0"))
    print(text.count("", len(text)+1), text.find("", 4, 2), text.rfind("", 2, 4))
    print(text.replace("aba", "X").split("\0"))
    data = text.encode()
    print(data.find(b"aba"), data.rfind(b"aba"), data.count(b"aba"), data.find(0))
f("a😀ababa\0ab")
""", "2 4 1 7\n0 -1 4\n['a😀Xba', 'ab']\n5 7 1 10\n"),
    "c": ("main.c", r"""#include <string.h>
#include <stdio.h>
int main(void) {
    const char *s = "ababa\0x";
    printf("%d %d %d\n", (int)(strstr(s+1, "aba")-s), strstr(s,"")==s, strstr(s,"x")==NULL);
    return 0;
}
""", "2 1 1\n"),
    "cpp": ("main.cpp", r"""#include <cstring>
#include <cstdio>
int main() {
    char s[] = "ababa";
    char *at = std::strstr(s+1,"aba");
    *at = 'x';
    std::printf("%s %d\n", s, std::strstr(s,"aba")==nullptr);
    return 0;
}
""", "abxba 1\n"),
    "java": ("Main.java", r"""public class Main {
    public static void main(String[] args) {
        String s = "a😀ababa\000ab";
        System.out.println(s.indexOf("aba"));
        System.out.println(s.lastIndexOf("aba"));
        System.out.println(s.indexOf("", 90));
        System.out.println(s.lastIndexOf("", -1));
        System.out.println(s.indexOf("\ude00"));
        System.out.println(Integer.reverseBytes(0x11223344));
        System.out.println(Long.numberOfLeadingZeros(1L));
        System.out.println(Integer.bitCount(-1));
    }
}
""", "3\n5\n11\n-1\n2\n1144201745\n63\n32\n"),
    "scala": ("Main.scala", r'''object Main {
    def main(args: Array[String]): Unit = {
        println("a😀ababa".indexOf("aba"))
        println("a😀ababa".lastIndexOf("aba"))
    }
}
''', "3\n5\n"),
    "typescript": ("main.ts", r"""const s = "a😀ababa\0ab"
console.log(s.indexOf("aba"), s.lastIndexOf("aba"), s.indexOf("\ude00"), s.indexOf("", Infinity))
console.log(s.lastIndexOf("aba", 4.8), s.lastIndexOf("aba", NaN), s.lastIndexOf("", -1))
console.log("\u1200\u4100".indexOf("A"), s.includes("😀"), s.endsWith("\0ab"), Math.clz32(7))
""", "3 5 2 11\n3 5 0\n-1 true true 29\n"),
    "ocaml": ("main.ml", r"""let () =
  print_int (String.compare "ab" "aba"); print_newline ();
  print_int (String.compare "a\000z" "a\000x"); print_newline ()
""", "-1\n1\n"),
    "scheme": ("main.scm", '(display (if (and (string<? "ab" "aba") (string>? "z" "a") (string=? "" "")) 42 0)) (newline)\n', "42\n"),
    "prolog": ("main.pl", ":- initialization((ab @< aba, 'é' @> z, atom_codes(A,[97,98]), A == ab, write(42), nl)).\n", "42\n"),
    "haskell": ("Main.hs", """import Data.Bits
main :: IO ()
main = print (popCount (-1 :: Int) + countTrailingZeros (0 :: Int) + countLeadingZeros (1 :: Int))
""", "191\n"),
}


@pytest.mark.integration
@pytest.mark.parametrize("language", PROGRAMS)
def test_text_and_word_program(language, tmp_path, pcc_runtime_archive, monkeypatch):
    name, text, output = PROGRAMS[language]
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    exe = tmp_path / ("program.exe" if os.name == "nt" else "program")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    if language in ("go", "rust"):
        monkeypatch.setenv("PATH", "")
        for key in ("GOROOT", "GOMODCACHE", "CARGO_HOME", "RUSTUP_HOME"):
            monkeypatch.setenv(key, str(tmp_path / "absent"))
    assert cli_main([str(source), "-o", str(exe)]) == 0
    result = subprocess.run([str(exe)], cwd=tmp_path, timeout=20, capture_output=True, text=True)
    expected = ("", output) if language == "go" else (output, "")
    assert (result.returncode, result.stdout, result.stderr) == (0, *expected)


@pytest.mark.integration
@pytest.mark.parametrize("language", ("python", "go", "rust", "typescript"))
def test_reference_text_and_words(language, tmp_path):
    name, text, output = PROGRAMS[language]
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    exe = tmp_path / ("reference.exe" if os.name == "nt" else "reference")
    tool = {"python": sys.executable, "go": "go", "rust": "rustc", "typescript": "node"}[language]
    compiler = shutil.which(tool)
    if not compiler:
        pytest.skip("reference unavailable " + tool)
    if language in ("go", "rust"):
        flags = ["build"] if language == "go" else ["--edition", "2021"]
        subprocess.run([compiler, *flags, "-o", str(exe), str(source)], cwd=tmp_path, check=True, timeout=75,
                       env=dict(os.environ, GOTOOLCHAIN="local", GOPROXY="off", CGO_ENABLED="0"))
        command = [str(exe)]
    else:
        # The TypeScript input uses ECMAScript syntax and needs no loader.
        command = [compiler, "-"] if language == "typescript" else [compiler, "-I", str(source)]
    result = subprocess.run(command, input=text, cwd=tmp_path, timeout=20, capture_output=True, text=True)
    expected = ("", output) if language == "go" else (output, "")
    assert (result.returncode, result.stdout, result.stderr) == (0, *expected)
