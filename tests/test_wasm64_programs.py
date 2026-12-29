"""`pcc --target wasm64-unknown-unknown` on source programs that need no runtime.

Each program runs in a JavaScript engine. The expected text and exit status are
those that the same source gives on the native targets, whose tests compare
them with the language's reference toolchain.
"""

import pytest

from pcc.driver.cli_core import cli_main
from tests.wasm64_host import UNAVAILABLE, run_script

TARGET = "wasm64-unknown-unknown"
needs_engine = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)

PROGRAMS = {
    "values.go": ("""package main
type point struct{ x, y int }
func (p *point) move(n int) {
	if p != nil { p.x += n; p.y -= n }
}
func sum(values [4]uint8) (total int) {
	for _, value := range values { total += int(value) }
	return
}
func main() {
	p := point{3, 4}
	p.move(10)
	println(p.x, p.y, sum([4]uint8{250, 5, 6, 7}), "text"[1:3])
}
""", 0, "", "13 -6 268 ex\n"),
    "panic.go": ("package main\n\nfunc main() {\n\ts := \"abc\"\n\ti := 5\n\tprintln(1 << (i - 2))\n\tprintln(s[i])\n}\n",
                 2, "", "8\npanic: runtime error: index out of range [5] with length 3\n"),
    "values.rs": ("""struct Pair { a: i32, b: u64 }
fn swap(p: Pair) -> (u64, i32) { (p.b, p.a) }
fn main() {
    let mut n = 0;
    while n < 3 { let ten = n * 10; println!("line {ten}"); n += 1; }
    let (b, a) = swap(Pair { a: -7, b: 18446744073709551615 });
    println!("{b} {a}");
    eprintln!("to stderr {n}");
}
""", 0, "line 0\nline 10\nline 20\n18446744073709551615 -7\n", "to stderr 3\n"),
    "Main.java": ("""public class Main {
    static long power(long base, int n) { long r = 1; for (int i = 0; i < n; i++) { r *= base; } return r; }
    public static void main(String[] args) {
        System.out.println(power(7, 22));
        System.out.print("caf\\u00e9 ");
        System.out.println(-2147483648 >>> 28);
    }
}
""", 0, "3909821048582988049\ncaf\u00e9 8\n", ""),
    "Main.scala": ("""object Main {
  def fib(n: Int): Int = { if (n < 2) n else fib(n - 1) + fib(n - 2) }
  def main(args: Array[String]): Unit = {
    var i = 0
    while (i < 3) { println(fib(i + 20)); i += 1 }
  }
}
""", 0, "6765\n10946\n17711\n", ""),
}


@needs_engine
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_program_runs_in_a_javascript_engine(name, tmp_path):
    text, status, output, errors = PROGRAMS[name]
    source = tmp_path / name
    source.write_text(text, encoding="utf-8")
    script = tmp_path / "program.mjs"
    assert cli_main(["--target", TARGET, str(source), "-o", str(script)]) == 0
    result = run_script(script)
    assert (result.returncode, result.stdout, result.stderr) == (status, output, errors)


@pytest.mark.parametrize("name", ["values.go", "values.rs", "Main.java", "Main.scala"])
def test_output_without_a_name_is_the_module(name, tmp_path):
    source = tmp_path / name
    source.write_text(PROGRAMS[name][0], encoding="utf-8")
    assert cli_main(["--target", TARGET, str(source)]) == 0
    assert source.with_suffix(".wasm").read_bytes()[:8] == b"\0asm\1\0\0\0"


@pytest.mark.parametrize("name", ["plain.c", "plain.cpp"])
def test_output_without_a_target_stays_native(name, tmp_path, monkeypatch):
    # `-o` alone once asked whether a missing target is wasm64.
    source = tmp_path / name
    source.write_text("int main(void) { return 0; }\n", encoding="utf-8")
    from pcc.backend import wasm64_program

    monkeypatch.setattr(wasm64_program, "link_wasm64_program", None)
    output = tmp_path / "program"
    cli_main([str(source), "-o", str(output)])
    assert not output.exists() or output.read_bytes()[:4] != b"\0asm"
