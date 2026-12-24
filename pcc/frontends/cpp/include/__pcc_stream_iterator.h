// C++17 [stream.iterators]. Their streams are complete where a program uses them.
#ifndef _PCC_CXX_STREAM_ITERATOR
#define _PCC_CXX_STREAM_ITERATOR

#pragma GCC system_header

#include <__pcc_char_traits.h>
#include <__pcc_iterator.h>
#include <iosfwd>

namespace std {
template<class T, class CharT = char, class Traits = char_traits<CharT>, class Distance = ptrdiff_t>
class istream_iterator {
    basic_istream<CharT, Traits> *__stream;
    T __value;

    void __read() {
        if (__stream != nullptr && !(*__stream >> __value)) __stream = nullptr;
    }

public:
    typedef input_iterator_tag iterator_category;
    typedef T value_type;
    typedef Distance difference_type;
    typedef const T *pointer;
    typedef const T &reference;
    typedef CharT char_type;
    typedef Traits traits_type;
    typedef basic_istream<CharT, Traits> istream_type;

    istream_iterator() : __stream(nullptr), __value() {}
    istream_iterator(istream_type &__s) : __stream(std::addressof(__s)), __value() { __read(); }
    const T &operator*() const { return __value; }
    const T *operator->() const { return std::addressof(__value); }
    istream_iterator &operator++() {
        __read();
        return *this;
    }
    istream_iterator operator++(int) {
        istream_iterator __old = *this;
        __read();
        return __old;
    }
    bool __same(const istream_iterator &__other) const { return __stream == __other.__stream; }
};
template<class T, class CharT, class Traits, class Distance>
inline bool operator==(const istream_iterator<T, CharT, Traits, Distance> &__a,
                       const istream_iterator<T, CharT, Traits, Distance> &__b) { return __a.__same(__b); }
template<class T, class CharT, class Traits, class Distance>
inline bool operator!=(const istream_iterator<T, CharT, Traits, Distance> &__a,
                       const istream_iterator<T, CharT, Traits, Distance> &__b) { return !__a.__same(__b); }

template<class T, class CharT = char, class Traits = char_traits<CharT> >
class ostream_iterator {
    basic_ostream<CharT, Traits> *__stream;
    const CharT *__delim;

public:
    typedef output_iterator_tag iterator_category;
    typedef void value_type;
#if __cplusplus >= 202002L
    typedef ptrdiff_t difference_type;
#else
    typedef void difference_type;
#endif
    typedef void pointer;
    typedef void reference;
    typedef CharT char_type;
    typedef Traits traits_type;
    typedef basic_ostream<CharT, Traits> ostream_type;

    ostream_iterator(ostream_type &__s) : __stream(std::addressof(__s)), __delim(nullptr) {}
    ostream_iterator(ostream_type &__s, const CharT *__d) : __stream(std::addressof(__s)), __delim(__d) {}
    ostream_iterator &operator=(const T &__value) {
        *__stream << __value;
        if (__delim != nullptr) *__stream << __delim;
        return *this;
    }
    ostream_iterator &operator*() { return *this; }
    ostream_iterator &operator++() { return *this; }
    ostream_iterator &operator++(int) { return *this; }
};

template<class CharT, class Traits>
class istreambuf_iterator {
    mutable basic_streambuf<CharT, Traits> *__buffer;

    bool __at_end() const {
        if (__buffer != nullptr && Traits::eq_int_type(__buffer->sgetc(), Traits::eof())) __buffer = nullptr;
        return __buffer == nullptr;
    }

public:
    typedef input_iterator_tag iterator_category;
    typedef CharT value_type;
    typedef typename Traits::off_type difference_type;
    typedef const CharT *pointer;
    typedef CharT reference;
    typedef CharT char_type;
    typedef Traits traits_type;
    typedef typename Traits::int_type int_type;
    typedef basic_streambuf<CharT, Traits> streambuf_type;
    typedef basic_istream<CharT, Traits> istream_type;

    // What `it++` gives: the character before the increment.
    class proxy {
        CharT __kept;
        streambuf_type *__from;

    public:
        proxy(CharT __c, streambuf_type *__b) : __kept(__c), __from(__b) {}
        CharT operator*() const { return __kept; }
        streambuf_type *__source() const { return __from; }
    };

    istreambuf_iterator() noexcept : __buffer(nullptr) {}
    istreambuf_iterator(istream_type &__s) noexcept : __buffer(__s.rdbuf()) {}
    istreambuf_iterator(streambuf_type *__b) noexcept : __buffer(__b) {}
    istreambuf_iterator(const proxy &__p) noexcept : __buffer(__p.__source()) {}
    CharT operator*() const { return Traits::to_char_type(__buffer->sgetc()); }
    istreambuf_iterator &operator++() {
        __buffer->sbumpc();
        return *this;
    }
    proxy operator++(int) { return proxy(Traits::to_char_type(__buffer->sbumpc()), __buffer); }
    bool equal(const istreambuf_iterator &__other) const { return __at_end() == __other.__at_end(); }
};
template<class CharT, class Traits>
inline bool operator==(const istreambuf_iterator<CharT, Traits> &__a, const istreambuf_iterator<CharT, Traits> &__b) {
    return __a.equal(__b);
}
template<class CharT, class Traits>
inline bool operator!=(const istreambuf_iterator<CharT, Traits> &__a, const istreambuf_iterator<CharT, Traits> &__b) {
    return !__a.equal(__b);
}

template<class CharT, class Traits>
class ostreambuf_iterator {
    basic_streambuf<CharT, Traits> *__buffer;
    bool __failed;

public:
    typedef output_iterator_tag iterator_category;
    typedef void value_type;
#if __cplusplus >= 202002L
    typedef ptrdiff_t difference_type;
#else
    typedef void difference_type;
#endif
    typedef void pointer;
    typedef void reference;
    typedef CharT char_type;
    typedef Traits traits_type;
    typedef basic_streambuf<CharT, Traits> streambuf_type;
    typedef basic_ostream<CharT, Traits> ostream_type;

    ostreambuf_iterator(ostream_type &__s) noexcept : __buffer(__s.rdbuf()), __failed(__s.rdbuf() == nullptr) {}
    ostreambuf_iterator(streambuf_type *__b) noexcept : __buffer(__b), __failed(__b == nullptr) {}
    ostreambuf_iterator &operator=(CharT __c) {
        if (!__failed) __failed = Traits::eq_int_type(__buffer->sputc(__c), Traits::eof());
        return *this;
    }
    ostreambuf_iterator &operator*() { return *this; }
    ostreambuf_iterator &operator++() { return *this; }
    ostreambuf_iterator &operator++(int) { return *this; }
    bool failed() const noexcept { return __failed; }
};
}
#endif
