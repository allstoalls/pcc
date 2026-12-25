// C++17 [func.search]: the searchers of std::search.
//
// Both Boyer-Moore classes keep the distance from the last occurrence of each
// pattern element to the end of the pattern (Horspool's table). That bounds the
// applications of the predicate as the standard asks of both.
#ifndef _PCC_CXX_SEARCHERS
#define _PCC_CXX_SEARCHERS

#pragma GCC system_header

#include <__pcc_constexpr20.h>
#include <__pcc_iterator.h>
#include <unordered_map>

namespace std {

template<class It, class Predicate = equal_to<> > class default_searcher {
public:
    _PCC_CONSTEXPR20 default_searcher(It __first, It __last, Predicate __equal = Predicate())
        : __first_(__first), __last_(__last), __equal_(__equal) {}
    template<class Text> _PCC_CONSTEXPR20 pair<Text, Text> operator()(Text __begin, Text __end) const {
        for (;; ++__begin) {
            Text __at = __begin;
            for (It __i = __first_;; ++__at, (void)++__i) {
                if (__i == __last_) return pair<Text, Text>(__begin, __at);
                if (__at == __end) return pair<Text, Text>(__end, __end);
                if (!__equal_(*__at, *__i)) break;
            }
        }
    }

private:
    It __first_, __last_;
    Predicate __equal_;
};

template<class It, class Hash, class Predicate> class __pcc_skip_searcher {
    typedef typename iterator_traits<It>::difference_type __distance;

public:
    __pcc_skip_searcher(It __first, It __last, Hash __hash, Predicate __equal)
        : __first_(__first), __size_(__last - __first), __equal_(__equal), __skip_(0, __hash, __equal) {
        for (__distance __i = 0; __i + 1 < __size_; ++__i) __skip_[__first[__i]] = __size_ - 1 - __i;
    }
    template<class Text> pair<Text, Text> operator()(Text __begin, Text __end) const {
        if (__size_ == 0) return pair<Text, Text>(__begin, __begin);
        while (__end - __begin >= __size_) {
            __distance __i = __size_ - 1;
            while (__equal_(__begin[__i], __first_[__i])) {
                if (__i == 0) return pair<Text, Text>(__begin, __begin + __size_);
                --__i;
            }
            const auto __found = __skip_.find(__begin[__size_ - 1]);
            __begin += __found == __skip_.end() ? __size_ : __found->second;
        }
        return pair<Text, Text>(__end, __end);
    }

private:
    It __first_;
    __distance __size_;
    Predicate __equal_;
    unordered_map<typename iterator_traits<It>::value_type, __distance, Hash, Predicate> __skip_;
};

template<class It, class Hash = hash<typename iterator_traits<It>::value_type>, class Predicate = equal_to<> >
class boyer_moore_searcher : public __pcc_skip_searcher<It, Hash, Predicate> {
public:
    boyer_moore_searcher(It __first, It __last, Hash __hash = Hash(), Predicate __equal = Predicate())
        : __pcc_skip_searcher<It, Hash, Predicate>(__first, __last, __hash, __equal) {}
};

template<class It, class Hash = hash<typename iterator_traits<It>::value_type>, class Predicate = equal_to<> >
class boyer_moore_horspool_searcher : public __pcc_skip_searcher<It, Hash, Predicate> {
public:
    boyer_moore_horspool_searcher(It __first, It __last, Hash __hash = Hash(), Predicate __equal = Predicate())
        : __pcc_skip_searcher<It, Hash, Predicate>(__first, __last, __hash, __equal) {}
};

}

#endif
