// The matchers of GoogleMock that the tests of c10 use, for gtest/gtest.h here.
#pragma once
#include <gtest/gtest.h>

namespace testing {

#define PCC_COMPARING_MATCHER(name, sign)                             \
  template <class U>                                                  \
  struct name##Matcher {                                              \
    U wanted;                                                         \
    template <class T>                                                \
    bool matches(const T& value) const { return value sign wanted; }  \
  };                                                                  \
  template <class U>                                                  \
  name##Matcher<U> name(U wanted) { return name##Matcher<U>{wanted}; }
PCC_COMPARING_MATCHER(Eq, ==)
PCC_COMPARING_MATCHER(Ne, !=)
PCC_COMPARING_MATCHER(Lt, <)
PCC_COMPARING_MATCHER(Le, <=)
PCC_COMPARING_MATCHER(Gt, >)
PCC_COMPARING_MATCHER(Ge, >=)

struct NullMatcher {
  bool null;
  template <class T>
  bool matches(const T& value) const { return (value == nullptr) == null; }
};
inline NullMatcher IsNull() { return NullMatcher{true}; }
inline NullMatcher NotNull() { return NullMatcher{false}; }

template <class M>
struct NotMatcher {
  M inner;
  template <class T>
  bool matches(const T& value) const { return !inner.matches(value); }
};
template <class M>
NotMatcher<M> Not(M inner) { return NotMatcher<M>{inner}; }

struct HasSubstrMatcher {
  std::string part;
  bool matches(const std::string& value) const { return value.find(part) != std::string::npos; }
};
inline HasSubstrMatcher HasSubstr(const std::string& part) { return HasSubstrMatcher{part}; }

template <class E, class M>
struct ThrowsMessageMatcher {
  M inner;
  template <class F>
  bool matches(const F& call) const {
    try { call(); }
    catch (const E& error) { return inner.matches(std::string(error.what())); }
    catch (...) { return false; }
    return false;
  }
};
template <class E, class M>
ThrowsMessageMatcher<E, M> ThrowsMessage(M inner) { return ThrowsMessageMatcher<E, M>{inner}; }

}  // namespace testing

#define MATCHER(name, description)                \
  struct name##Matcher {                          \
    template <class T>                            \
    bool matches(const T& arg) const;             \
  };                                              \
  inline name##Matcher name() { return name##Matcher(); } \
  template <class T>                              \
  bool name##Matcher::matches(const T& arg) const

#define EXPECT_THAT(value, matcher) PCC_EXPECT((matcher).matches(value), #value " is " #matcher)
#define ASSERT_THAT(value, matcher) PCC_ASSERT((matcher).matches(value), #value " is " #matcher)
