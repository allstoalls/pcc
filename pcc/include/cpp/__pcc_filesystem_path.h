// POSIX paths, C++17 [fs.class.path]. Keep the native spelling in one owned string.
#ifndef _PCC_CXX_FILESYSTEM_PATH
#define _PCC_CXX_FILESYSTEM_PATH
#pragma GCC system_header

#include <string>
#include <string_view>

namespace std {
namespace filesystem {
class path {
    std::string __text;

    // A run of separators delimits one component. A trailing run after a
    // filename contributes an empty component. The root is compared separately.
    size_t __skip(size_t __i) const noexcept {
        while (__i < __text.size() && __text[__i] == '/') ++__i;
        return __i;
    }
    size_t __first() const noexcept {
        const size_t __i = __skip(0);
        return __i == __text.size() ? std::string::npos : __i;
    }
    size_t __end(size_t __i) const noexcept {
        while (__i < __text.size() && __text[__i] != '/') ++__i;
        return __i;
    }
    size_t __next(size_t __i) const noexcept {
        const size_t __j = __end(__i);
        return __j == __text.size() ? std::string::npos : __skip(__j);
    }
    std::string_view __part(size_t __i) const noexcept {
        return std::string_view(__text.data() + __i, __end(__i) - __i);
    }

public:
    using value_type = char;
    using string_type = std::string;
    static constexpr char preferred_separator = '/';
    path() noexcept = default;
    path(const char *__s) : __text(__s) {}
    path(const string_type &__s) : __text(__s) {}
    path(string_type &&__s) noexcept : __text(std::move(__s)) {}
    path(std::string_view __s) : __text(__s.data(), __s.size()) {}
    const string_type &native() const noexcept { return __text; }
    const char *c_str() const noexcept { return __text.c_str(); }
    string_type string() const { return __text; }
    operator string_type() const { return __text; }
    bool empty() const noexcept { return __text.empty(); }
    bool is_absolute() const noexcept { return !empty() && __text[0] == '/'; }
    bool is_relative() const noexcept { return !is_absolute(); }
    bool has_filename() const noexcept { return !empty() && __text.back() != '/'; }
    void clear() noexcept { __text.clear(); }

    path filename() const {
        size_t __i = __text.size();
        while (__i && __text[__i - 1] != '/') --__i;
        return path(__text.substr(__i));
    }
    path parent_path() const {
        if (__first() == string_type::npos) return *this;
        size_t __i = __text.size();
        while (__i && __text[__i - 1] != '/') --__i;
        while (__i > 1 && __text[__i - 1] == '/') --__i;
        return path(__text.substr(0, __i));
    }
    path &operator/=(const path &__rhs) {
        if (__rhs.is_absolute()) {
            __text = __rhs.__text;
        } else {
            if (this == &__rhs) return *this /= path(__rhs);
            if (has_filename()) __text.push_back('/');
            __text.append(__rhs.__text);
        }
        return *this;
    }
    int compare(const path &__rhs) const noexcept {
        if (is_absolute() != __rhs.is_absolute()) return is_absolute() ? 1 : -1;
        size_t __i = __first(), __j = __rhs.__first();
        while (__i != string_type::npos && __j != string_type::npos) {
            const int __order = __part(__i).compare(__rhs.__part(__j));
            if (__order != 0) return __order;
            __i = __next(__i);
            __j = __rhs.__next(__j);
        }
        return __i == __j ? 0 : (__i == string_type::npos ? -1 : 1);
    }
    path lexically_relative(const path &__base) const {
        if (is_absolute() != __base.is_absolute()) return path();
        size_t __i = __first(), __j = __base.__first();
        while (__i != string_type::npos && __j != string_type::npos
               && __part(__i) == __base.__part(__j)) {
            __i = __next(__i);
            __j = __base.__next(__j);
        }
        ptrdiff_t __up = 0;
        for (; __j != string_type::npos; __j = __base.__next(__j)) {
            const std::string_view __component = __base.__part(__j);
            if (__component == "..") --__up;
            else if (!__component.empty() && __component != ".") ++__up;
        }
        if (__up < 0) return path();
        path __result;
        while (__up > 0) {
            __result /= "..";
            --__up;
        }
        for (; __i != string_type::npos; __i = __next(__i))
            __result /= path(__part(__i));
        if (__result.empty()) return path(".");
        return __result;
    }
};

inline path operator/(const path &__a, const path &__b) {
    path __result(__a);
    __result /= __b;
    return __result;
}
inline bool operator==(const path &__a, const path &__b) noexcept { return __a.compare(__b) == 0; }
inline bool operator!=(const path &__a, const path &__b) noexcept { return __a.compare(__b) != 0; }
inline bool operator<(const path &__a, const path &__b) noexcept { return __a.compare(__b) < 0; }
inline bool operator>(const path &__a, const path &__b) noexcept { return __a.compare(__b) > 0; }
inline bool operator<=(const path &__a, const path &__b) noexcept { return __a.compare(__b) <= 0; }
inline bool operator>=(const path &__a, const path &__b) noexcept { return __a.compare(__b) >= 0; }
}
}
#endif
