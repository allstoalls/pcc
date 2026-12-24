// The text of a number in a stream, C++17 [facet.num.put.virtuals], in the "C" locale.
#ifndef _PCC_CXX_NUMBER_TEXT
#define _PCC_CXX_NUMBER_TEXT

#pragma GCC system_header

#include <ios>
#include <new>
// <cstdio> needs the target's va_list, which some targets do not have yet.
extern "C" int snprintf(char *, size_t, const char *, ...);

namespace std {
class __pcc_number_text {
    char __local[72];
    char *__heap;

public:
    const char *__text;
    streamsize __size;
    streamsize __prefix;  // The sign, or else the 0x. The padding of ios_base::internal follows it.

    __pcc_number_text() : __heap(nullptr), __text(__local), __size(0), __prefix(0) {}
    __pcc_number_text(const __pcc_number_text &) = delete;
    __pcc_number_text &operator=(const __pcc_number_text &) = delete;
    ~__pcc_number_text() { ::operator delete(__heap); }

    // `__sign` is '-', '+' or 0.
    void __integer(unsigned long long __value, char __sign, ios_base::fmtflags __flags) {
        const ios_base::fmtflags __field = __flags & ios_base::basefield;
        const unsigned __base = __field == ios_base::hex ? 16 : __field == ios_base::oct ? 8 : 10;
        const bool __upper = (__flags & ios_base::uppercase) != 0;
        const char *__digits = __upper ? "0123456789ABCDEF" : "0123456789abcdef";
        const bool __marked = (__flags & ios_base::showbase) != 0 && __value != 0;
        char *__at = __local + sizeof(__local);
        do {
            *--__at = __digits[__value % __base];
            __value /= __base;
        } while (__value != 0);
        const char *const __number = __at;
        if (__marked && __base == 8) *--__at = '0';
        if (__marked && __base == 16) {
            *--__at = __upper ? 'X' : 'x';
            *--__at = '0';
        }
        if (__sign != 0) *--__at = __sign;
        __text = __at;
        __prefix = __base == 8 ? 0 : __number - __at;
        __size = __local + sizeof(__local) - __at;
    }

    // `__type` is the length modifier of the printf conversion.
    template<class T> void __floating(T __value, const char *__type, streamsize __precision, ios_base::fmtflags __flags) {
        const ios_base::fmtflags __field = __flags & ios_base::floatfield;
        const bool __upper = (__flags & ios_base::uppercase) != 0;
        const bool __hexadecimal = __field == ios_base::floatfield;
        char __format[10];
        char *__at = __format;
        *__at++ = '%';
        if ((__flags & ios_base::showpos) != 0) *__at++ = '+';
        if ((__flags & ios_base::showpoint) != 0) *__at++ = '#';
        if (!__hexadecimal) {
            *__at++ = '.';
            *__at++ = '*';
        }
        for (; *__type != 0; ++__type) *__at++ = *__type;
        const char __letter = __hexadecimal ? 'a' : __field == ios_base::fixed ? 'f'
            : __field == ios_base::scientific ? 'e' : 'g';
        *__at++ = static_cast<char>(__upper ? __letter - 'a' + 'A' : __letter);
        *__at = 0;
        int __length = __print(__local, sizeof(__local), __format, __hexadecimal, __precision, __value);
        if (__length >= static_cast<int>(sizeof(__local))) {
            __heap = static_cast<char *>(::operator new(__length + 1));
            __text = __heap;
            __print(__heap, __length + 1, __format, __hexadecimal, __precision, __value);
        }
        __size = __length;
        __prefix = __text[0] == '-' || __text[0] == '+' ? 1
            : __hexadecimal && __text[0] == '0' && (__text[1] | 32) == 'x' ? 2 : 0;
    }

private:
    template<class T> static int __print(char *__to, size_t __room, const char *__format, bool __hexadecimal,
                                         streamsize __precision, T __value) {
        return __hexadecimal ? ::snprintf(__to, __room, __format, __value)
                             : ::snprintf(__to, __room, __format, static_cast<int>(__precision), __value);
    }
};
}
#endif
