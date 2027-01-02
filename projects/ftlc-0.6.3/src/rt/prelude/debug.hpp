// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

//@section ftl/debug.h
namespace ftl {
template <class T> struct debug_t {
  const T& __v;
};
}
template <class T> void __ftl_dbg(string& o, const T& v);
inline void __ftl_dbg_esc(string& o, unsigned char c, char q) {
  if (c == q || c == '\\') o += '\\', o += (char)c;
  else if (c == '\n') o += "\\n";
  else if (c == '\t') o += "\\t";
  else if (c == '\r') o += "\\r";
  else if (c == 0) o += "\\0";
  else if (c < 0x20 || c == 0x7f) {
    const char* h = "0123456789abcdef";
    o += "\\u{";
    if (c >> 4) o += h[c >> 4];
    o += h[c & 15];
    o += '}';
  } else o += (char)c;
}
inline void __ftl_dbg_str(string& o, string_view s) {
  o += '"';
  for (char c : s) __ftl_dbg_esc(o, (unsigned char)c, '"');
  o += '"';
}
template <class T> concept __ftl_dbg_range = requires(const T& v) { v.begin(); v.end(); } || is_array_v<T>;
template <class T, unsigned long... I> void __ftl_dbg_fields(string& o, const T& v, bool& first, index_sequence<I...>) {
  ((o += first ? " { " : ", ", first = false, o += __builtin_ftl_field_name<I>(v), o += ": ", __ftl_dbg(o, __builtin_ftl_field<I>(v))), ...);
}
template <class T, unsigned long... I> void __ftl_dbg_bases(string& o, const T& v, bool& first, index_sequence<I...>);
template <class T> void __ftl_dbg_members(string& o, const T& v, bool& first) {
  __ftl_dbg_bases(o, v, first, make_index_sequence<__builtin_ftl_bases(v)>());
  __ftl_dbg_fields(o, v, first, make_index_sequence<__builtin_ftl_fields(v)>());
}
template <class T, unsigned long... I> void __ftl_dbg_bases(string& o, const T& v, bool& first, index_sequence<I...>) {
  (__ftl_dbg_members(o, __builtin_ftl_base<I>(v), first), ...);
}
template <class T, unsigned long... I> void __ftl_dbg_tuple(string& o, const T& v, index_sequence<I...>) {
  o += '(';
  ((o += I ? ", " : "", __ftl_dbg(o, get<I>(v))), ...);
  if (sizeof...(I) == 1) o += ',';
  o += ')';
}
template <class T> void __ftl_dbg(string& o, const T& v) {
  if constexpr (is_same_v<T, char>) {
    o += '\'';
    __ftl_dbg_esc(o, (unsigned char)v, '\'');
    o += '\'';
  } else if constexpr (is_same_v<T, bool>) o += v ? "true" : "false";
  else if constexpr (is_arithmetic_v<T>) o += format("{}", v);
  else if constexpr (is_null_pointer_v<T>) o += "nullptr";
  else if constexpr (is_same_v<T, const char*> || is_same_v<T, char*>) {
    if (v) __ftl_dbg_str(o, v);
    else o += "nullptr";
  } else if constexpr (is_convertible_v<const T&, string_view> && !is_array_v<T>) __ftl_dbg_str(o, v);
  else if constexpr (is_array_v<T> && is_same_v<remove_cv_t<remove_extent_t<T>>, char>) __ftl_dbg_str(o, string_view(v, strnlen(v, extent_v<T>)));
  else if constexpr (is_pointer_v<T> || is_member_pointer_v<T>) {
    if constexpr (is_pointer_v<T>) o += format("{}", (const void*)v);
    else o += v ? "<member pointer>" : "nullptr";
  } else if constexpr (requires { typename T::element_type; v.get(); *v; }) {
    if (v.get()) __ftl_dbg(o, *v);
    else o += "nullptr";
  } else if constexpr (requires { typename T::value_type; v.has_value(); *v; } && !requires { v.error(); }) {
    if (v.has_value()) o += "Some(", __ftl_dbg(o, *v), o += ')';
    else o += "None";
  } else if constexpr (requires { v.has_value(); *v; v.error(); }) {
    if (v.has_value()) {
      if constexpr (is_void_v<typename T::value_type>) o += "Ok(())";
      else o += "Ok(", __ftl_dbg(o, *v), o += ')';
    } else o += "Err(", __ftl_dbg(o, v.error()), o += ')';
  } else if constexpr (requires { v.index(); v.valueless_by_exception(); }) {
    if (v.valueless_by_exception()) o += "<valueless>";
    else visit([&](const auto& a) { __ftl_dbg(o, a); }, v);
  } else if constexpr (formattable<T, char> && (__ftl_fmt_own<T> || !__ftl_fmt_cmpd<T>)) o += format("{}", v);
  else if constexpr (is_class_v<T> && requires(ostream& s) { s << v; }) {
    ostringstream s;
    s << v;
    o += s.str();
  } else if constexpr (__ftl_dbg_range<T>) {
    constexpr bool m = requires { typename T::key_type; typename T::mapped_type; };
    constexpr bool set = requires { typename T::key_type; } && !m;
    o += m || set ? '{' : '[';
    bool first = true;
    for (const auto& e : v) {
      if (!first) o += ", ";
      first = false;
      if constexpr (m) __ftl_dbg(o, e.first), o += ": ", __ftl_dbg(o, e.second);
      else __ftl_dbg(o, e);
    }
    o += m || set ? '}' : ']';
  } else if constexpr (requires { tuple_size<T>::value; }) __ftl_dbg_tuple(o, v, make_index_sequence<tuple_size<T>::value>());
  else if constexpr (is_enum_v<T>) {
    if (const char* n = __builtin_ftl_enum_name(v)) o += n;
    else o += __builtin_ftl_type_name(v), o += format("({})", (long long)v);
  } else if constexpr (is_union_v<T>) o += __builtin_ftl_type_name(v), o += " { .. }";
  else if constexpr (is_class_v<T>) {
    o += __builtin_ftl_type_name(v);
    bool first = true;
    __ftl_dbg_members(o, v, first);
    if (!first) o += " }";
  } else o += "<?>";
}
template <class T> struct formatter<ftl::debug_t<T>, char> {
  constexpr const char* parse(format_parse_context& pc) { return pc.begin(); }
  template <class FC> auto format(const ftl::debug_t<T>& d, FC& fc) const {
    string s;
    __ftl_dbg(s, d.__v);
    auto it = fc.out();
    for (char c : s) *it++ = c;
    return it;
  }
};
namespace ftl {
template <class T> debug_t<T> debug(const T& v) { return {v}; }
template <class T> std::string debug_string(const T& v) {
  std::string s;
  std::__ftl_dbg(s, v);
  return s;
}
template <class T> std::ostream& operator<<(std::ostream& os, debug_t<T> d) { return os << debug_string(d.__v); }
template <class T> const T& dump(const T& v) {
  std::string s = debug_string(v);
  s += '\n';
  fwrite(s.data(), 1, s.size(), stderr);
  return v;
}
}
