# Library additions

FTLC's C and C++ libraries are the standard ones. These are the extras; other compilers do not have them.

## Print any value: `<ftl/debug.h>`

`ftl::debug(x)` formats any value for `std::format`, `std::print` and `<<`: classes member by member (private
members too), containers, tuples, `optional`, `variant`, enums by name, strings quoted.

```cpp
std::map<std::string, Point> m{{"a", {1, 2}}};
std::println("{}", ftl::debug(m));                         // {"a": Point { x: 1, y: 2 }}
auto n = ftl::dump(m.size());                              // prints 1 to stderr and returns it
std::string s = ftl::debug_string(std::optional<int>(3));  // Some(3)
```

## Fast random engines: `ftl::pcg32`, `ftl::pcg64`

In `<random>`. Small, fast PCG generators (8 bytes of state) that work wherever a standard engine does.

```cpp
ftl::pcg32 rng(42);
std::uniform_int_distribution<int> die(1, 6);
int roll = die(rng);
```

`ftl::pcg32` returns 32-bit values, `ftl::pcg64` 64-bit ones.

## SHA-256: `<ftl/sha256.h>`

```cpp
std::array<unsigned char, 32> d = ftl::sha256("abc");
std::string hex = ftl::sha256_hex("abc");                  // "ba7816bf...f20015ad"
ftl::sha256_state h;                                       // for data that comes in pieces
std::array<unsigned char, 32> same = h.update("ab").update("c").finish();
```

Each takes a `std::string_view` of bytes. After `finish()` the state starts over.

## `std::string::remove_prefix`, `remove_suffix`

As on `std::string_view`: drop the first or last `n` characters.

```cpp
std::string line = "key=value\n";
line.remove_prefix(4);                                     // "value\n"
line.remove_suffix(1);                                     // "value"
```

Where the standard library itself differs from GCC's: [how FTLC differs](differences.md#libraries).
