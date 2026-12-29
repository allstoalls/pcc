# C++, Go, Rust and Java examples

The same command compiles a single source file in each of the newer
frontends. Each frontend is pcc's own; no other compiler, assembler or linker
runs. Only a small subset of each language works so far (listed below each
example), and these examples have been run on macOS arm64.

`hello.cpp`:

```cpp
#include <cstdio>

int add(int a, int b) { return a + b; }

int main() {
    std::printf("%d\n", add(20, 22));
    return 0;
}
```

`hello.go`:

```go
package main

func add(a, b int) int { return a + b }

func main() {
	println(add(20, 22))
}
```

`hello.rs`:

```rust
fn add(a: i64, b: i64) -> i64 {
    a + b
}

fn main() {
    let sum = add(20, 22);
    println!("{sum}");
}
```

`Hello.java`:

```java
public class Hello {
    static int add(int a, int b) { return a + b; }

    public static void main(String[] args) {
        System.out.println(add(20, 22));
    }
}
```

```bash
uv run pcc hello.cpp -o hello_cpp && ./hello_cpp      # 42
uv run pcc hello.go -o hello_go && ./hello_go         # 42, on standard error as Go's println
uv run pcc hello.rs -o hello_rs && ./hello_rs         # 42
uv run pcc Hello.java -o hello_java && ./hello_java   # 42
```

What each program may use today:

- **Go:** one `package main` file; `print`/`println` of integers, booleans and
  strings; run-time panics exit with status 2.
- **Rust:** one crate root with `fn main()`; `println!`/`eprintln!` with
  positional, named and captured integers, `bool` and `&str`; no format
  specifications.
- **Java:** `public static void main(String[] args)` that does not use `args`;
  `System.out.print`/`println` of integers, `boolean`, `char` and string literals.
- **C++:** the C++17 subset in [multi-language status](multilanguage-status.md).

The native `pcc1` does not contain the Go, Rust and Java frontends yet and
reports that for such a file. Progress is tracked in
[multi-language status](multilanguage-status.md) and the
[command-line entry plan](multilanguage-roadmap.md#command-line-entry-plan-the-user-2026-11-30-plan-cli-support-first).
