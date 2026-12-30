// The compiled form of a regular expression of <regex>, its parser and the
// machine that runs it. N4659 [re.grammar], ECMA-262 15.10.
//
// A program is a list of steps with relative targets. The machine keeps its
// choices, and what a choice has to restore, on one explicit stack, so the
// call stack depends on the pattern and not on the length of the text.
#ifndef _PCC_CXX_REGEX_PROGRAM
#define _PCC_CXX_REGEX_PROGRAM

#pragma GCC system_header

#include <cctype>
#include <climits>
#include <cstddef>
#include <iterator>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace std {

namespace regex_constants {

enum syntax_option_type : unsigned {
    icase = 1, nosubs = 2, optimize = 4, collate = 8, ECMAScript = 16, multiline = 32
};
enum match_flag_type : unsigned {
    match_default = 0, match_not_bol = 1, match_not_eol = 2, match_not_bow = 4, match_not_eow = 8, match_any = 16,
    match_not_null = 32, match_continuous = 64, match_prev_avail = 128, format_default = 0, format_sed = 256,
    format_no_copy = 512, format_first_only = 1024
};
enum error_type {
    error_collate = 1, error_ctype, error_escape, error_backref, error_brack, error_paren, error_brace, error_badbrace,
    error_range, error_space, error_badrepeat, error_complexity, error_stack
};

#define _PCC_REGEX_BITMASK(_Mask)                                                                                     \
    inline constexpr _Mask operator&(_Mask __a, _Mask __b) { return _Mask(unsigned(__a) & unsigned(__b)); }           \
    inline constexpr _Mask operator|(_Mask __a, _Mask __b) { return _Mask(unsigned(__a) | unsigned(__b)); }           \
    inline constexpr _Mask operator^(_Mask __a, _Mask __b) { return _Mask(unsigned(__a) ^ unsigned(__b)); }           \
    inline constexpr _Mask operator~(_Mask __a) { return _Mask(~unsigned(__a) & 2047u); }                             \
    inline _Mask &operator&=(_Mask &__a, _Mask __b) { return __a = __a & __b; }                                       \
    inline _Mask &operator|=(_Mask &__a, _Mask __b) { return __a = __a | __b; }                                       \
    inline _Mask &operator^=(_Mask &__a, _Mask __b) { return __a = __a ^ __b; }
_PCC_REGEX_BITMASK(syntax_option_type)
_PCC_REGEX_BITMASK(match_flag_type)
#undef _PCC_REGEX_BITMASK

}  // namespace regex_constants

inline const char *__pcc_regex_message(regex_constants::error_type __code) {
    switch (__code) {
    case regex_constants::error_collate: return "regex: invalid collating element";
    case regex_constants::error_ctype: return "regex: invalid character class";
    case regex_constants::error_escape: return "regex: invalid escape";
    case regex_constants::error_backref: return "regex: invalid back reference";
    case regex_constants::error_brack: return "regex: mismatched [ and ]";
    case regex_constants::error_paren: return "regex: mismatched ( and )";
    case regex_constants::error_brace: return "regex: mismatched { and }";
    case regex_constants::error_badbrace: return "regex: invalid range in {}";
    case regex_constants::error_range: return "regex: invalid character range";
    case regex_constants::error_badrepeat: return "regex: a repetition without an expression";
    default: return "regex: error";
    }
}

class regex_error : public runtime_error {
public:
    explicit regex_error(regex_constants::error_type __code)
        : runtime_error(__pcc_regex_message(__code)), __code_(__code) {}
    regex_constants::error_type code() const { return __code_; }

private:
    regex_constants::error_type __code_;
};

// [re.traits] for the "C" locale.
template<class _Ch> struct regex_traits {
    typedef _Ch char_type;
    typedef basic_string<_Ch> string_type;
    typedef unsigned char_class_type;

    static size_t length(const _Ch *__text) { return char_traits<_Ch>::length(__text); }
    _Ch translate(_Ch __c) const { return __c; }
    _Ch translate_nocase(_Ch __c) const { return __basic(__c) ? _Ch(tolower(int(__c))) : __c; }
    template<class _It> string_type transform(_It __first, _It __last) const { return string_type(__first, __last); }
    // This locale has no primary sort keys, which an empty string says.
    template<class _It> string_type transform_primary(_It, _It) const { return string_type(); }
    template<class _It> string_type lookup_collatename(_It __first, _It __last) const {
        const string_type __name(__first, __last);
        if (__name.size() <= 1) return __name;
        // The names of the POSIX portable character set. Those from "space" on are in the order of ASCII.
        static const char *const __names[] = {
            "NUL", "SOH", "STX", "ETX", "EOT", "ENQ", "ACK", "alert", "backspace", "tab", "newline", "vertical-tab",
            "form-feed", "carriage-return", "SO", "SI", "DLE", "DC1", "DC2", "DC3", "DC4", "NAK", "SYN", "ETB", "CAN",
            "EM", "SUB", "ESC", "IS4", "IS3", "IS2", "IS1", "space", "exclamation-mark", "quotation-mark",
            "number-sign", "dollar-sign", "percent-sign", "ampersand", "apostrophe", "left-parenthesis",
            "right-parenthesis", "asterisk", "plus-sign", "comma", "hyphen", "period", "slash", "zero", "one", "two",
            "three", "four", "five", "six", "seven", "eight", "nine", "colon", "semicolon", "less-than-sign",
            "equals-sign", "greater-than-sign", "question-mark", "commercial-at"};
        static const char *const __others[] = {
            "[left-square-bracket", "\\backslash", "\\reverse-solidus", "]right-square-bracket", "^circumflex",
            "^circumflex-accent", "_underscore", "_low-line", "`grave-accent", "{left-brace", "{left-curly-bracket",
            "|vertical-line", "}right-brace", "}right-curly-bracket", "~tilde", "\x7f" "DEL", "-hyphen-minus",
            ".full-stop", "/solidus"};
        for (int __i = 0; __i < int(sizeof(__names) / sizeof(__names[0])); ++__i)
            if (__same(__name, __names[__i])) return string_type(1, _Ch(__i));
        for (int __i = 0; __i < int(sizeof(__others) / sizeof(__others[0])); ++__i)
            if (__same(__name, __others[__i] + 1)) return string_type(1, _Ch(__others[__i][0]));
        return string_type();
    }
    template<class _It> char_class_type lookup_classname(_It __first, _It __last, bool __icase = false) const {
        static const char *const __names[] = {"alnum", "alpha", "blank", "cntrl", "digit", "graph", "lower", "print",
                                              "punct", "space", "upper", "xdigit", "d", "s", "w"};
        string_type __name(__first, __last);
        for (size_t __i = 0; __i < __name.size(); ++__i) __name[__i] = translate_nocase(__name[__i]);
        for (int __i = 0; __i < 15; ++__i)
            if (__same(__name, __names[__i])) {
                const char_class_type __mask = 1u << (__i == 12 ? 4 : __i == 13 ? 9 : __i);
                return __icase && (__i == 6 || __i == 10) ? 1u << 1 : __mask;
            }
        return 0;
    }
    bool isctype(_Ch __c, char_class_type __mask) const {
        if (!__basic(__c)) return false;
        const int __v = int(__c);
        return (__mask & 1u && isalnum(__v)) || (__mask & 2u && isalpha(__v)) || (__mask & 4u && isblank(__v))
               || (__mask & 8u && iscntrl(__v)) || (__mask & 16u && isdigit(__v)) || (__mask & 32u && isgraph(__v))
               || (__mask & 64u && islower(__v)) || (__mask & 128u && isprint(__v)) || (__mask & 256u && ispunct(__v))
               || (__mask & 512u && isspace(__v)) || (__mask & 1024u && isupper(__v))
               || (__mask & 2048u && isxdigit(__v)) || (__mask & (1u << 14) && (isalnum(__v) || __v == '_'));
    }
    int value(_Ch __c, int __radix) const {
        const int __v = !__basic(__c) ? -1 : isdigit(int(__c)) ? int(__c) - '0'
                        : isxdigit(int(__c)) ? tolower(int(__c)) - 'a' + 10 : -1;
        return __v < __radix ? __v : -1;
    }

private:
    static bool __basic(_Ch __c) { return __c >= _Ch(0) && (unsigned long)(__c) < 128ul; }
    static bool __same(const string_type &__name, const char *__text) {
        size_t __i = 0;
        for (; __i < __name.size() && __text[__i]; ++__i)
            if (__name[__i] != _Ch(__text[__i])) return false;
        return __i == __name.size() && !__text[__i];
    }
};

enum __pcc_regex_op {
    __pcc_regex_char, __pcc_regex_any, __pcc_regex_set, __pcc_regex_split, __pcc_regex_jump, __pcc_regex_open,
    __pcc_regex_close, __pcc_regex_line_begin, __pcc_regex_line_end, __pcc_regex_word, __pcc_regex_again,
    __pcc_regex_look, __pcc_regex_look_end, __pcc_regex_loop_begin, __pcc_regex_loop, __pcc_regex_repeat,
    __pcc_regex_accept
};

template<class _Ch> struct __pcc_regex_step {
    __pcc_regex_op __op;
    _Ch __c = _Ch();
    int __target = 0;              // Relative to this step.
    int __index = 0;               // A set, a group or a loop.
    int __min = 0, __max = 0;      // A maximum of -1 is none.
    int __first = 0, __last = 0;   // The groups in a loop.
    bool __negated = false, __greedy = true;
    __pcc_regex_step(__pcc_regex_op __o, int __i = 0) : __op(__o), __index(__i) {}
};

template<class _Ch, class _Tr> struct __pcc_regex_chars {
    typedef typename _Tr::string_type __string;
    typedef typename _Tr::char_class_type __mask;

    vector<_Ch> __singles;
    vector<pair<__string, __string> > __ranges;
    vector<__string> __equal;
    vector<__mask> __others;  // Classes of which a character must not be, such as \D.
    __mask __classes = __mask();
    bool __negated = false;

    bool __contains(const _Tr &__traits, _Ch __c, bool __icase) const {
        return __negated != (__icase ? __has(__traits, __traits.translate_nocase(__c), __c)
                                     : __has(__traits, __traits.translate(__c), __c));
    }

private:
    bool __in_range(const _Tr &__traits, _Ch __c) const {
        if (__ranges.empty()) return false;
        const __string __key = __traits.transform(&__c, &__c + 1);
        for (size_t __i = 0; __i < __ranges.size(); ++__i)
            if (!(__key < __ranges[__i].first) && !(__ranges[__i].second < __key)) return true;
        return false;
    }
    bool __has(const _Tr &__traits, _Ch __key, _Ch __c) const {
        for (size_t __i = 0; __i < __singles.size(); ++__i)
            if (__singles[__i] == __key) return true;
        if (__in_range(__traits, __c)) return true;
        if (__key != __c && __in_range(__traits, __key)) return true;
        if (__classes != __mask() && __traits.isctype(__c, __classes)) return true;
        for (size_t __i = 0; __i < __others.size(); ++__i)
            if (!__traits.isctype(__c, __others[__i])) return true;
        if (!__equal.empty()) {
            const __string __primary = __traits.transform_primary(&__c, &__c + 1);
            for (size_t __i = 0; __i < __equal.size(); ++__i)
                if (__equal[__i] == __primary) return true;
        }
        return false;
    }
};

template<class _Ch, class _Tr> struct __pcc_regex_program {
    typedef typename _Tr::char_class_type __mask;
    typedef __pcc_regex_chars<_Ch, _Tr> __chars;

    _Tr __traits;
    bool __icase, __multiline, __nosubs;
    vector<__pcc_regex_step<_Ch> > __steps;
    vector<__chars> __sets;
    vector<vector<bool> > __tables;  // For each set of `char`, whether it has each character.
    int __groups = 0, __loops = 0;

    __pcc_regex_program(const _Tr &__t, const _Ch *__first, const _Ch *__last,
                        regex_constants::syntax_option_type __flags)
        : __traits(__t), __icase(unsigned(__flags & regex_constants::icase)),
          __multiline(unsigned(__flags & regex_constants::multiline)),
          __nosubs(unsigned(__flags & regex_constants::nosubs)), __at_(__first), __end_(__last),
          __word_class_(__class_named("w")) {
        __disjunction();
        if (__at_ != __end_) __fail(regex_constants::error_paren);
        if (__highest_ > __groups) __fail(regex_constants::error_backref);
        __emit(__pcc_regex_accept);
        if (sizeof(_Ch) == 1)
            for (size_t __i = 0; __i < __sets.size(); ++__i) {
                vector<bool> __table(256);
                for (int __c = 0; __c < 256; ++__c)
                    __table[__c] = __sets[__i].__contains(__traits, _Ch((unsigned char)(__c)), __icase);
                __tables.push_back(__table);
            }
        __at_ = __end_ = nullptr;
    }

    _Ch __key(_Ch __c) const { return __icase ? __traits.translate_nocase(__c) : __traits.translate(__c); }
    bool __word(_Ch __c) const { return __traits.isctype(__c, __word_class_); }
    static bool __ends_line(_Ch __c) {
        return __c == _Ch('\n') || __c == _Ch('\r')
               || (sizeof(_Ch) > 1 && ((unsigned long)(__c) == 0x2028ul || (unsigned long)(__c) == 0x2029ul));
    }
    // Whether this step for one character accepts `__c`.
    bool __accepts(const __pcc_regex_step<_Ch> &__step, _Ch __c) const {
        if (__step.__op == __pcc_regex_char) return __step.__c == __key(__c);
        if (__step.__op == __pcc_regex_any) return !__ends_line(__c);
        if (sizeof(_Ch) == 1) return __tables[__step.__index][(unsigned char)(__c)];
        return __sets[__step.__index].__contains(__traits, __c, __icase);
    }

private:
    typedef __pcc_regex_step<_Ch> __step;

    const _Ch *__at_, *__end_;
    __mask __word_class_;
    int __highest_ = 0;  // The highest group that a back reference names.

    static void __fail(regex_constants::error_type __code) { throw regex_error(__code); }
    int __size() const { return int(__steps.size()); }
    __step &__emit(__pcc_regex_op __op, int __index = 0) {
        __steps.push_back(__step(__op, __index));
        return __steps.back();
    }
    bool __ahead(char __c, int __distance = 0) const {
        return __end_ - __at_ > __distance && __at_[__distance] == _Ch(__c);
    }
    bool __take(char __c) {
        const bool __found = __ahead(__c);
        if (__found) ++__at_;
        return __found;
    }
    __mask __class_named(const char *__name) const {
        const _Ch __c = _Ch(__name[0]);
        return __traits.lookup_classname(&__c, &__c + 1);
    }

    void __disjunction() {
        vector<int> __jumps;
        int __start = __size();
        __alternative();
        while (__take('|')) {
            __steps.insert(__steps.begin() + __start, __step(__pcc_regex_split));
            __jumps.push_back(__size());
            __emit(__pcc_regex_jump);
            __steps[__start].__target = __size() - __start;
            __start = __size();
            __alternative();
        }
        for (size_t __i = 0; __i < __jumps.size(); ++__i) __steps[__jumps[__i]].__target = __size() - __jumps[__i];
    }

    void __alternative() {
        while (__at_ != __end_ && !__ahead('|') && !__ahead(')')) {
            const int __start = __size(), __group = __groups;
            if (!__assertion()) {
                __atom();
                __quantifier(__start, __group);
            }
        }
    }

    bool __assertion() {
        if (__take('^')) {
            __emit(__pcc_regex_line_begin);
        } else if (__take('$')) {
            __emit(__pcc_regex_line_end);
        } else if (__ahead('\\') && (__ahead('b', 1) || __ahead('B', 1))) {
            __emit(__pcc_regex_word).__negated = __ahead('B', 1);
            __at_ += 2;
        } else if (__ahead('(') && __ahead('?', 1) && (__ahead('=', 2) || __ahead('!', 2))) {
            const int __start = __size();
            __emit(__pcc_regex_look).__negated = __ahead('!', 2);
            __at_ += 3;
            __disjunction();
            if (!__take(')')) __fail(regex_constants::error_paren);
            __emit(__pcc_regex_look_end);
            __steps[__start].__target = __size() - __start;
        } else {
            return false;
        }
        return true;
    }

    void __atom() {
        const _Ch __c = *__at_;
        if (__take('.')) {
            __emit(__pcc_regex_any);
        } else if (__take('(')) {
            const bool __marked = !(__ahead('?') && __ahead(':', 1)) && !__nosubs;
            if (__ahead('?') && __ahead(':', 1)) __at_ += 2;
            const int __group = __marked ? ++__groups : 0;
            if (__marked) __emit(__pcc_regex_open, __group);
            __disjunction();
            if (!__take(')')) __fail(regex_constants::error_paren);
            if (__marked) __emit(__pcc_regex_close, __group);
        } else if (__take('[')) {
            __bracket();
        } else if (__take('\\')) {
            __escape();
        } else if (__c == _Ch('*') || __c == _Ch('+') || __c == _Ch('?') || __c == _Ch('{')) {
            __fail(regex_constants::error_badrepeat);
        } else if (__c == _Ch(']') || __c == _Ch('}')) {
            __fail(__c == _Ch(']') ? regex_constants::error_brack : regex_constants::error_brace);
        } else {
            ++__at_;
            __literal(__c);
        }
    }

    void __literal(_Ch __c) { __emit(__pcc_regex_char).__c = __key(__c); }

    void __escape() {
        if (__at_ == __end_) __fail(regex_constants::error_escape);
        const int __digit = __traits.value(*__at_, 10);
        if (__digit > 0) {
            int __group = 0;
            for (; __at_ != __end_ && __traits.value(*__at_, 10) >= 0; ++__at_)
                __group = __group > 100000 ? __group : __group * 10 + __traits.value(*__at_, 10);
            if (__group > __highest_) __highest_ = __group;
            __emit(__pcc_regex_again, __group);
            return;
        }
        __chars __set;
        if (__class_escape(__set)) {
            __add(__set);
            return;
        }
        __literal(__character_escape());
    }

    void __add(const __chars &__set) {
        __emit(__pcc_regex_set, int(__sets.size()));
        __sets.push_back(__set);
    }

    // \d, \s, \w and their complements.
    bool __class_escape(__chars &__set) {
        static const char __names[] = "dswDSW";
        for (int __i = 0; __i < 6; ++__i)
            if (__take(__names[__i])) {
                const __mask __found = __class_named(__names + __i % 3);
                if (__i < 3) __set.__classes = __set.__classes | __found;
                else __set.__others.push_back(__found);
                return true;
            }
        return false;
    }

    _Ch __character_escape() {
        static const char __names[] = "fnrtv", __values[] = "\f\n\r\t\v";
        for (int __i = 0; __i < 5; ++__i)
            if (__take(__names[__i])) return _Ch(__values[__i]);
        if (__take('0')) return _Ch(0);
        if (__take('x')) return __number(2);
        if (__take('u')) return __number(4);
        const _Ch __c = *__at_;
        if (__take('c')) {
            if (__at_ == __end_ || !((*__at_ >= _Ch('a') && *__at_ <= _Ch('z')) || (*__at_ >= _Ch('A') && *__at_ <= _Ch('Z'))))
                __fail(regex_constants::error_escape);
            return _Ch((unsigned long)(*__at_++) % 32);
        }
        if (__c != _Ch('_') && __word(__c)) __fail(regex_constants::error_escape);
        ++__at_;
        return __c;
    }

    _Ch __number(int __digits) {
        unsigned __value = 0;
        for (int __i = 0; __i < __digits; ++__i, ++__at_) {
            const int __digit = __at_ == __end_ ? -1 : __traits.value(*__at_, 16);
            if (__digit < 0) __fail(regex_constants::error_escape);
            __value = __value * 16 + unsigned(__digit);
        }
        return _Ch(__value);
    }

    void __quantifier(int __start, int __group) {
        int __min = 0, __max = -1;
        if (__take('+')) {
            __min = 1;
        } else if (__take('?')) {
            __max = 1;
        } else if (__take('{')) {
            __min = __count();
            __max = !__take(',') ? __min : __ahead('}') ? -1 : __count();
            if (__at_ == __end_) __fail(regex_constants::error_brace);
            if (!__take('}') || (__max >= 0 && __max < __min)) __fail(regex_constants::error_badbrace);
        } else if (!__take('*')) {
            return;
        }
        const bool __greedy = !__take('?');
        const bool __simple = __size() == __start + 1 && __steps[__start].__op <= __pcc_regex_set;
        __step __loop(__simple ? __pcc_regex_repeat : __pcc_regex_loop, __simple ? 0 : __loops++);
        __loop.__min = __min;
        __loop.__max = __max;
        __loop.__greedy = __greedy;
        __loop.__first = __group + 1;
        __loop.__last = __groups;
        __steps.insert(__steps.begin() + __start, __loop);
        if (__simple) return;
        __steps.insert(__steps.begin() + __start, __step(__pcc_regex_loop_begin, __loop.__index));
        const int __back = __size();
        __emit(__pcc_regex_jump).__target = __start + 1 - __back;
        __steps[__start + 1].__target = __size() - (__start + 1);
    }

    int __count() {
        if (__at_ == __end_) __fail(regex_constants::error_brace);
        if (__traits.value(*__at_, 10) < 0) __fail(regex_constants::error_badbrace);
        long __value = 0;
        for (; __at_ != __end_ && __traits.value(*__at_, 10) >= 0; ++__at_) {
            __value = __value * 10 + __traits.value(*__at_, 10);
            if (__value > INT_MAX) __fail(regex_constants::error_badbrace);
        }
        return int(__value);
    }

    void __bracket() {
        __chars __set;
        __set.__negated = __take('^');
        for (;;) {
            if (__at_ == __end_) __fail(regex_constants::error_brack);
            if (__take(']')) break;
            _Ch __low = _Ch(), __high = _Ch();
            const bool __one = __set_atom(__set, __low);
            if (__ahead('-') && __end_ - __at_ > 1 && !__ahead(']', 1)) {
                ++__at_;
                if (!__set_atom(__set, __high) || !__one) __fail(regex_constants::error_range);
                const typename __chars::__string __from = __traits.transform(&__low, &__low + 1),
                                                 __to = __traits.transform(&__high, &__high + 1);
                if (__to < __from) __fail(regex_constants::error_range);
                __set.__ranges.push_back(pair<typename __chars::__string, typename __chars::__string>(__from, __to));
                if (__icase) __other_case(__set, __low, __high);
            } else if (__one) {
                __set.__singles.push_back(__key(__low));
            }
        }
        __add(__set);
    }

    // Without case, a range also has the letters whose other case it contains.
    void __other_case(__chars &__set, _Ch __low, _Ch __high) {
        for (int __c = 'A'; __c <= 'Z'; ++__c)
            if (!(_Ch(__c) < __low) && !(__high < _Ch(__c))) __set.__singles.push_back(__key(_Ch(__c)));
    }

    // One character, which it gives, or a class of characters, which it adds to the set.
    bool __set_atom(__chars &__set, _Ch &__c) {
        if (__take('\\')) {
            if (__at_ == __end_) __fail(regex_constants::error_escape);
            if (__class_escape(__set)) return false;
            if (__take('b')) __c = _Ch('\b');
            else if (__traits.value(*__at_, 10) > 0) __fail(regex_constants::error_escape);
            else __c = __character_escape();
            return true;
        }
        if (__ahead('[') && (__ahead(':', 1) || __ahead('.', 1) || __ahead('=', 1))) {
            const char __kind = char(__at_[1]);
            const _Ch *__first = __at_ += 2;
            while (__at_ != __end_ && !(__ahead(__kind) && __ahead(']', 1))) ++__at_;
            if (__at_ == __end_) __fail(regex_constants::error_brack);
            const _Ch *__last = __at_;
            __at_ += 2;
            if (__kind == ':') {
                const __mask __found = __traits.lookup_classname(__first, __last, __icase);
                if (__found == __mask()) __fail(regex_constants::error_ctype);
                __set.__classes = __set.__classes | __found;
                return false;
            }
            const typename __chars::__string __name = __traits.lookup_collatename(__first, __last);
            if (__name.size() != 1) __fail(regex_constants::error_collate);
            if (__kind == '=') {
                const typename __chars::__string __primary = __traits.transform_primary(__name.begin(), __name.end());
                if (__primary.empty()) __set.__singles.push_back(__key(__name[0]));
                else __set.__equal.push_back(__primary);
                return false;
            }
            __c = __name[0];
            return true;
        }
        __c = *__at_++;
        return true;
    }
};

template<class _It> struct __pcc_regex_group {
    _It __first, __last;
    bool __matched;
};

// Runs a program at one position of the text [__begin, __end).
template<class _It, class _Ch, class _Tr> class __pcc_regex_machine {
    typedef __pcc_regex_program<_Ch, _Tr> __program;
    typedef __pcc_regex_step<_Ch> __step;
    enum __kind { __choice, __shorter, __longer, __group, __opened, __counter };
    struct __entry {
        __kind __what;
        int __index;     // The step where a choice goes on, or what is restored.
        int __count;
        _It __at, __limit;
        bool __matched;
    };
    struct __loop {
        int __count;
        _It __start;
    };

public:
    vector<__pcc_regex_group<_It> > __groups;  // The first is the whole match.

    __pcc_regex_machine(const __program &__p, _It __begin, _It __end, regex_constants::match_flag_type __flags, bool __whole)
        : __groups(__p.__groups + 1, __pcc_regex_group<_It>{__end, __end, false}), __program_(__p), __begin_(__begin),
          __end_(__end), __flags_(__flags), __whole_(__whole), __open_(__p.__groups + 1, __end),
          __loops_(__p.__loops, __loop{0, __end}) {}

    bool __match(_It __at) {
        __undo(0);
        __start_ = __at;
        _It __last = __at;
        if (!__run(0, __last)) return false;
        __groups[0] = __pcc_regex_group<_It>{__at, __last, true};
        return true;
    }

private:
    const __program &__program_;
    _It __begin_, __end_, __start_;
    regex_constants::match_flag_type __flags_;
    bool __whole_;
    vector<_It> __open_;
    vector<__loop> __loops_;
    vector<__entry> __stack_;

    bool __flag(regex_constants::match_flag_type __f) const { return unsigned(__flags_ & __f) != 0; }
    void __push(__kind __what, int __index, int __count, _It __at, _It __limit, bool __matched = false) {
        __stack_.push_back(__entry{__what, __index, __count, __at, __limit, __matched});
    }
    void __restore(const __entry &__e) {
        if (__e.__what == __group) __groups[__e.__index] = __pcc_regex_group<_It>{__e.__at, __e.__limit, __e.__matched};
        else if (__e.__what == __opened) __open_[__e.__index] = __e.__at;
        else if (__e.__what == __counter) __loops_[__e.__index] = __loop{__e.__count, __e.__at};
    }
    void __undo(size_t __base) {
        for (; __stack_.size() > __base; __stack_.pop_back()) __restore(__stack_.back());
    }
    void __set_group(int __index, _It __first, _It __last, bool __matched) {
        const __pcc_regex_group<_It> &__old = __groups[__index];
        __push(__group, __index, 0, __old.__first, __old.__last, __old.__matched);
        __groups[__index] = __pcc_regex_group<_It>{__first, __last, __matched};
    }

    // Goes back to the last choice above `__base`.
    bool __retry(size_t __base, int &__pc, _It &__at) {
        while (__stack_.size() > __base) {
            __entry &__e = __stack_.back();
            if (__e.__what == __choice) {
                __pc = __e.__index;
                __at = __e.__at;
                __stack_.pop_back();
                return true;
            }
            if (__e.__what == __shorter) {
                __pc = __e.__index;
                __at = --__e.__at;
                if (__at == __e.__limit) __stack_.pop_back();
                return true;
            }
            if (__e.__what == __longer) {
                if (__e.__count != 0 && __e.__at != __end_
                    && __program_.__accepts(__program_.__steps[__e.__index + 1], *__e.__at)) {
                    __pc = __e.__index + 2;
                    __at = ++__e.__at;
                    if (__e.__count > 0) --__e.__count;
                    return true;
                }
            } else {
                __restore(__e);
            }
            __stack_.pop_back();
        }
        return false;
    }

    bool __after_word(_It __at) const {
        if (__at == __begin_ && !__flag(regex_constants::match_prev_avail)) return false;
        return __program_.__word(*--__at);
    }
    bool __at_word_edge(_It __at) const {
        const bool __before = __after_word(__at), __behind = __at != __end_ && __program_.__word(*__at);
        if (__at == __begin_ && !__flag(regex_constants::match_prev_avail)
            && __flag(regex_constants::match_not_bow)) return false;
        if (__at == __end_ && __flag(regex_constants::match_not_eow)) return false;
        return __before != __behind;
    }
    bool __at_line_begin(_It __at) const {
        if (__at == __begin_ && !__flag(regex_constants::match_prev_avail))
            return !__flag(regex_constants::match_not_bol);
        return __program_.__multiline && __program::__ends_line(*--__at);
    }
    bool __at_line_end(_It __at) const {
        if (__at == __end_) return !__flag(regex_constants::match_not_eol);
        return __program_.__multiline && __program::__ends_line(*__at);
    }
    bool __repeats(int __index, _It &__at) const {
        const __pcc_regex_group<_It> &__g = __groups[__index];
        if (!__g.__matched) return true;
        _It __next = __at;
        for (_It __i = __g.__first; __i != __g.__last; ++__i, (void)++__next)
            if (__next == __end_ || __program_.__key(*__i) != __program_.__key(*__next)) return false;
        __at = __next;
        return true;
    }

    bool __repeat(const __step &__s, int __pc, _It &__at) {
        const __step &__one = __program_.__steps[__pc + 1];
        int __count = 0;
        for (; __count < __s.__min; ++__count, (void)++__at)
            if (__at == __end_ || !__program_.__accepts(__one, *__at)) return false;
        if (!__s.__greedy) {
            __push(__longer, __pc, __s.__max < 0 ? -1 : __s.__max - __count, __at, __at);
            return true;
        }
        const _It __least = __at;
        for (; __count != __s.__max && __at != __end_ && __program_.__accepts(__one, *__at); ++__at)
            if (__s.__max >= 0) ++__count;
        if (__at != __least) __push(__shorter, __pc + 2, 0, __at, __least);
        return true;
    }

    // One more turn of a loop.
    void __turn(const __step &__s, _It __at) {
        __loop &__l = __loops_[__s.__index];
        __push(__counter, __s.__index, __l.__count, __l.__start, __l.__start);
        // Only the comparisons with the limits need the count.
        if (__l.__count <= __s.__min || __s.__max >= 0) ++__l.__count;
        __l.__start = __at;
        for (int __i = __s.__first; __i <= __s.__last; ++__i)
            if (__groups[__i].__matched) __set_group(__i, __end_, __end_, false);
    }

    bool __run(int __pc, _It &__at) {
        const size_t __base = __stack_.size();
        for (;;) {
            const __step &__s = __program_.__steps[__pc];
            bool __good = true;
            int __next = __pc + 1;
            switch (__s.__op) {
            case __pcc_regex_char:
            case __pcc_regex_any:
            case __pcc_regex_set:
                __good = __at != __end_ && __program_.__accepts(__s, *__at);
                if (__good) ++__at;
                break;
            case __pcc_regex_split: __push(__choice, __pc + __s.__target, 0, __at, __at); break;
            case __pcc_regex_jump: __next = __pc + __s.__target; break;
            case __pcc_regex_open:
                __push(__opened, __s.__index, 0, __open_[__s.__index], __at);
                __open_[__s.__index] = __at;
                break;
            case __pcc_regex_close: __set_group(__s.__index, __open_[__s.__index], __at, true); break;
            case __pcc_regex_line_begin: __good = __at_line_begin(__at); break;
            case __pcc_regex_line_end: __good = __at_line_end(__at); break;
            case __pcc_regex_word: __good = __at_word_edge(__at) != __s.__negated; break;
            case __pcc_regex_again: __good = __repeats(__s.__index, __at); break;
            case __pcc_regex_look: {
                const size_t __mark = __stack_.size();
                _It __end = __at;
                const bool __found = __run(__pc + 1, __end);
                __good = __found != __s.__negated;
                if (__found && __s.__negated) __undo(__mark);
                if (__found && !__s.__negated) __commit(__mark);
                __next = __pc + __s.__target;
                break;
            }
            case __pcc_regex_loop_begin: {
                __loop &__l = __loops_[__s.__index];
                __push(__counter, __s.__index, __l.__count, __l.__start, __l.__start);
                __l = __loop{0, __end_};
                break;
            }
            case __pcc_regex_loop: {
                const __loop &__l = __loops_[__s.__index];
                // ECMA-262 15.10.2.5: an optional turn must not be empty.
                if (__l.__count > __s.__min && __l.__start == __at) {
                    __good = false;
                } else if (__l.__count < __s.__min) {
                    __turn(__s, __at);
                } else if (__l.__count == __s.__max) {
                    __next = __pc + __s.__target;
                } else if (__s.__greedy) {
                    __push(__choice, __pc + __s.__target, 0, __at, __at);
                    __turn(__s, __at);
                } else {
                    // A negative step is one that begins with another turn.
                    __push(__choice, -__pc, 0, __at, __at);
                    __next = __pc + __s.__target;
                }
                break;
            }
            case __pcc_regex_repeat:
                __good = __repeat(__s, __pc, __at);
                __next = __pc + 2;
                break;
            case __pcc_regex_look_end: return true;
            case __pcc_regex_accept:
                __good = !(__whole_ && __at != __end_)
                         && !(__flag(regex_constants::match_not_null) && __at == __start_);
                if (__good) return true;
                break;
            }
            __pc = __next;
            if (!__good) {
                if (!__retry(__base, __pc, __at)) return false;
                if (__pc < 0) {
                    __turn(__program_.__steps[-__pc], __at);
                    __pc = 1 - __pc;
                }
            }
        }
    }

    // Drops the choices above `__mark` and keeps what has to be restored.
    void __commit(size_t __mark) {
        size_t __to = __mark;
        for (size_t __i = __mark; __i < __stack_.size(); ++__i)
            if (__stack_[__i].__what >= __group) __stack_[__to++] = __stack_[__i];
        __stack_.erase(__stack_.begin() + __to, __stack_.end());
    }
};

}  // namespace std
#endif
