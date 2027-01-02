# FTL libraries

Six small libraries come with FTLC, for programs that would otherwise build or link a large dependency. They are
part of the compiler: include the header, nothing to install.

**These libraries are experimental. They first shipped in 0.6.0.** We believe they are reliable, and we test them hard,
but nobody outside has reviewed them yet. Be careful where it matters, above all with the cryptography, and
[tell us](https://rysana.com/ftlc/issues) what breaks. Their interfaces may still change.

| Header | Namespace | What it is |
|---|---|---|
| `<ftl/crypto.h>` | `ftl::crypto` | SHA-2, HMAC, HKDF, AES-GCM, ChaCha20-Poly1305, X25519, P-256, ML-KEM-768, signature checks, random bytes |
| `<ftl/tls.h>` | `ftl::tls` | TLS 1.3 and certificates, without sockets, for any protocol |
| `<ftl/web.h>` | `ftl::web` | an HTTP/1.1 server and client, with HTTPS |
| `<ftl/compress.h>` | `ftl::compress` | gzip and Zstandard, both ways |
| `<ftl/json.h>` | `ftl::json` | JSON values, and structs to and from JSON |
| `<ftl/jit.h>` | `ftl::jit` | compile C++ source while the program runs, and call it (Linux) |

## A taste

```cpp
#include <ftl/crypto.h>
#include <ftl/json.h>
#include <ftl/compress.h>
#include <ftl/web.h>
#include <print>
using namespace ftl;

struct note { long id; std::string text; };

web::response show(const web::request& r) { return web::response::json({{"id", r.parameters.at("id")}}); }

int main() {
    std::println("{}", crypto::hex(crypto::sha256("abc")));

    auto n = json::read<note>(R"({"id": 7, "text": "hello"})");   // std::expected: the struct, or where it failed
    std::string packed = compress::zstd(json::write(*n));
    std::println("{} bytes", packed.size());

    web::server s;
    s.get("/notes/{id}", show);
    if (auto error = s.listen("127.0.0.1", 8080); !error.empty()) return std::println("{}", error), 1;
    s.run();
}
```

## Good to know

- **Cryptography.** A key with a nonce must never be used twice; nothing can notice if you do. HKDF is for secrets
  that are already random, not for passwords. A key or nonce of the wrong size stops the program.
- **Web.** HTTP/1.1 and TLS 1.3 only. The client checks certificates against the system's list of authorities, and
  that check cannot be switched off. The server has limits on sizes, connections and time; raise them on purpose.
  A request's head must arrive within `request_timeout`; after that a client that sends a body or reads an answer at
  less than 250 bytes a second runs out of time. `max_memory` counts client buffers across connections, including
  queued response bodies when the connection is their sole owner. When the total exceeds the limit, the server
  closes the connection being checked if it holds more than 32 KiB.
- **Compression.** A small file can stand for a huge one, so unpacking always has a limit (256 MB unless you say).
- **JSON.** Strict: no comments, no trailing commas, no duplicate keys, UTF-8 only. Errors name the line and column.
- **JIT.** It is not a sandbox: the source can do all that your program can. Never compile text that somebody else
  wrote. It runs the installed `ftlc`.
- **Targets.** Tested on x86-64 and arm64 Linux. They compile for macOS and Windows but have had little use there.
  WebAssembly has no sockets, so no `ftl::web`.

Left out on purpose: HTTP/2 and HTTP/3, WebSockets, TLS 1.2 and older, Brotli, zip and tar files.
