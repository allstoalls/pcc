// Stands in for {fmt}, a package that c10 links: format() with plain {} fields,
// which is all that c10's CPU sources use.
#pragma once
#include <sstream>
#include <string>

namespace fmt {

inline void put(std::ostringstream& out, const char* text) { out << text; }

template <class First, class... Rest>
void put(std::ostringstream& out, const char* text, const First& first, const Rest&... rest) {
  while (*text != 0 && !(text[0] == '{' && text[1] == '}')) out << *text++;
  if (*text == 0) return;
  out << first;
  put(out, text + 2, rest...);
}

template <class... Values>
std::string format(const char* text, const Values&... values) {
  std::ostringstream out;
  put(out, text, values...);
  return out.str();
}

}  // namespace fmt
