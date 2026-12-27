// The part of the GoogleTest interface that the tests of c10 use, written for
// pcc's own checks. A failed ASSERT_* leaves the function, a failed EXPECT_*
// does not. The runner prints one line for every test.
#pragma once
#include <cmath>
#include <cstring>
#include <functional>
#include <iostream>
#include <memory>
#include <sstream>
#include <string>
#include <tuple>
#include <type_traits>
#include <utility>
#include <vector>

namespace testing {

class Test {
 public:
  virtual ~Test() {}
  virtual void SetUp() {}
  virtual void TearDown() {}
  virtual void TestBody() = 0;
};

class Message {
 public:
  Message() {}
  Message(const Message& other) { text_ << other.str(); }
  template <class T>
  Message& operator<<(const T& value) {
    text_ << value;
    return *this;
  }
  Message& operator<<(bool value) {
    text_ << (value ? "true" : "false");
    return *this;
  }
  std::string str() const { return text_.str(); }

 private:
  std::ostringstream text_;
};

template <class T>
class WithParamInterface {
 public:
  typedef T ParamType;
  virtual ~WithParamInterface() {}
  static const T& GetParam() { return *slot(); }
  static const T*& slot() {
    static const T* current = nullptr;
    return current;
  }
};

template <class T>
class TestWithParam : public Test, public WithParamInterface<T> {};

template <class... T>
struct Types {};

namespace internal {

struct Case {
  std::string suite, name;
  std::function<Test*()> make;
};

struct State {
  std::vector<Case> cases;
  int failures = 0;  // of the test that runs
  bool skipped = false;
};

State& state();

inline bool add(const std::string& suite, const std::string& name, std::function<Test*()> make) {
  Case made;
  made.suite = suite;
  made.name = name;
  made.make = make;
  state().cases.push_back(made);
  return true;
}

enum class Kind { failure, skip };

class Reporter {
 public:
  Reporter(Kind kind, const char* file, int line, const char* text)
      : kind_(kind), file_(file), line_(line), text_(text) {}
  void operator=(const Message& message) const;

 private:
  Kind kind_;
  const char* file_;
  int line_;
  const char* text_;
};

// Whether the statement, run in a child process, dies and says ``text``.
bool dies(const std::function<void()>& statement, const char* text);

inline bool same_text(const char* a, const char* b) {
  if (a == nullptr || b == nullptr) return a == b;
  return std::strcmp(a, b) == 0;
}

template <class T>
bool almost_equal(T a, T b) {  // at most four units in the last place apart
  if (a == b) return true;
  T low = a, high = b;
  if (b < a) { low = b; high = a; }
  for (int step = 0; step < 4; ++step) {
    low = std::nextafter(low, high);
    if (low == high) return true;
  }
  return false;
}

template <template <class> class Body, class List>
struct Typed;
template <template <class> class Body, class... T>
struct Typed<Body, Types<T...>> {
  static bool add_all(const char* suite, const char* name) {
    int index = 0;
    (add_one<T>(suite, name, index++), ...);
    return true;
  }
  template <class U>
  static void add_one(const char* suite, const char* name, int index) {
    add(std::string(suite) + "/" + std::to_string(index), name, [] { return static_cast<Test*>(new Body<U>); });
  }
};

// A suite with parameters: its tests and its values can come in either order,
// so both are kept and the runner makes the cases.
template <class Suite>
struct Parameters {
  typedef typename Suite::ParamType Param;
  static std::vector<std::pair<std::string, std::function<Test*()>>>& tests() {
    static std::vector<std::pair<std::string, std::function<Test*()>>> all;
    return all;
  }
  static bool add_test(const char* name, std::function<Test*()> make) {
    tests().push_back(std::make_pair(std::string(name), make));
    return true;
  }
  template <class... V>
  static bool add_values(const char* prefix, const char* suite, const std::tuple<V...>& values) {
    std::vector<Param>& all = *new std::vector<Param>();
    std::apply([&all](const V&... value) { (all.push_back(Param(value)), ...); }, values);
    for (std::size_t test = 0; test < tests().size(); ++test)
      for (std::size_t i = 0; i < all.size(); ++i) {
        const Param* value = &all[i];
        std::function<Test*()> make = tests()[test].second;
        add(std::string(prefix) + "/" + suite, tests()[test].first + "/" + std::to_string(i), [value, make] {
          WithParamInterface<Param>::slot() = value;
          return make();
        });
      }
    return true;
  }
};

}  // namespace internal

template <class... V>
std::tuple<V...> Values(V... values) {
  return std::tuple<V...>(values...);
}

}  // namespace testing

#define PCC_TEST_CLASS(suite, name) suite##_##name##_Test
#define PCC_TEST(suite, name, parent)                                                              \
  class PCC_TEST_CLASS(suite, name) : public parent {                                              \
   public:                                                                                         \
    void TestBody() override;                                                                      \
  };                                                                                               \
  static bool suite##_##name##_added = ::testing::internal::add(                                   \
      #suite, #name, [] { return static_cast<::testing::Test*>(new PCC_TEST_CLASS(suite, name)); }); \
  void PCC_TEST_CLASS(suite, name)::TestBody()
#define TEST(suite, name) PCC_TEST(suite, name, ::testing::Test)
#define TEST_F(suite, name) PCC_TEST(suite, name, suite)

#define TYPED_TEST_SUITE(suite, types, ...) typedef types suite##_types
#define TYPED_TEST(suite, name)                                                                   \
  template <class Tested>                                                                         \
  class PCC_TEST_CLASS(suite, name) : public suite<Tested> {                                      \
   public:                                                                                        \
    typedef suite<Tested> TestFixture;                                                            \
    typedef Tested TypeParam;                                                                     \
    void TestBody() override;                                                                     \
  };                                                                                              \
  static bool suite##_##name##_added =                                                            \
      ::testing::internal::Typed<PCC_TEST_CLASS(suite, name), suite##_types>::add_all(#suite, #name); \
  template <class Tested>                                                                         \
  void PCC_TEST_CLASS(suite, name)<Tested>::TestBody()

#define TEST_P(suite, name)                                                                       \
  class PCC_TEST_CLASS(suite, name) : public suite {                                              \
   public:                                                                                        \
    void TestBody() override;                                                                     \
  };                                                                                              \
  static bool suite##_##name##_added = ::testing::internal::Parameters<suite>::add_test(          \
      #name, [] { return static_cast<::testing::Test*>(new PCC_TEST_CLASS(suite, name)); });       \
  void PCC_TEST_CLASS(suite, name)::TestBody()
#define INSTANTIATE_TEST_SUITE_P(prefix, suite, values)                                           \
  static bool suite##_##prefix##_values =                                                         \
      ::testing::internal::Parameters<suite>::add_values(#prefix, #suite, values)

#define PCC_REPORT(kind, text) \
  ::testing::internal::Reporter(::testing::internal::Kind::kind, __FILE__, __LINE__, text) = ::testing::Message()
#define PCC_EXPECT(condition, text) \
  if (condition) ; else PCC_REPORT(failure, text)
#define PCC_ASSERT(condition, text) \
  if (condition) ; else return PCC_REPORT(failure, text)

#define ADD_FAILURE() PCC_REPORT(failure, "failure")
#define FAIL() return PCC_REPORT(failure, "failure")
#define GTEST_FAIL() FAIL()
#define GTEST_SKIP() return PCC_REPORT(skip, "skipped")
#define SCOPED_TRACE(text) static_cast<void>(text)

#define EXPECT_TRUE(value) PCC_EXPECT(static_cast<bool>(value), #value)
#define ASSERT_TRUE(value) PCC_ASSERT(static_cast<bool>(value), #value)
#define EXPECT_FALSE(value) PCC_EXPECT(!static_cast<bool>(value), "not " #value)
#define ASSERT_FALSE(value) PCC_ASSERT(!static_cast<bool>(value), "not " #value)
#define EXPECT_EQ(a, b) PCC_EXPECT((a) == (b), #a " == " #b)
#define ASSERT_EQ(a, b) PCC_ASSERT((a) == (b), #a " == " #b)
#define EXPECT_NE(a, b) PCC_EXPECT((a) != (b), #a " != " #b)
#define ASSERT_NE(a, b) PCC_ASSERT((a) != (b), #a " != " #b)
#define EXPECT_LT(a, b) PCC_EXPECT((a) < (b), #a " < " #b)
#define ASSERT_LT(a, b) PCC_ASSERT((a) < (b), #a " < " #b)
#define EXPECT_LE(a, b) PCC_EXPECT((a) <= (b), #a " <= " #b)
#define EXPECT_GT(a, b) PCC_EXPECT((a) > (b), #a " > " #b)
#define EXPECT_GE(a, b) PCC_EXPECT((a) >= (b), #a " >= " #b)
#define EXPECT_STREQ(a, b) PCC_EXPECT(::testing::internal::same_text((a), (b)), #a " == " #b)
#define EXPECT_FLOAT_EQ(a, b) PCC_EXPECT(::testing::internal::almost_equal<float>((a), (b)), #a " == " #b)
#define EXPECT_DOUBLE_EQ(a, b) PCC_EXPECT(::testing::internal::almost_equal<double>((a), (b)), #a " == " #b)
#define ASSERT_NEAR(a, b, distance) PCC_ASSERT(std::fabs((a) - (b)) <= (distance), #a " near " #b)

#define PCC_THROWS(statement, type)     \
  [&]() -> bool {                       \
    try { statement; }                  \
    catch (const type&) { return true; } \
    catch (...) { return false; }       \
    return false;                       \
  }()
#define PCC_THROWS_ANY(statement)  \
  [&]() -> bool {                  \
    try { statement; }             \
    catch (...) { return true; }   \
    return false;                  \
  }()
#define EXPECT_THROW(statement, type) PCC_EXPECT(PCC_THROWS(statement, type), #statement " throws " #type)
#define ASSERT_THROW(statement, type) PCC_ASSERT(PCC_THROWS(statement, type), #statement " throws " #type)
#define EXPECT_ANY_THROW(statement) PCC_EXPECT(PCC_THROWS_ANY(statement), #statement " throws")
#define ASSERT_ANY_THROW(statement) PCC_ASSERT(PCC_THROWS_ANY(statement), #statement " throws")
#define EXPECT_NO_THROW(statement) PCC_EXPECT(!PCC_THROWS_ANY(statement), #statement " does not throw")
#define ASSERT_NO_THROW(statement) PCC_ASSERT(!PCC_THROWS_ANY(statement), #statement " does not throw")
#define EXPECT_DEATH(statement, text) \
  PCC_EXPECT(::testing::internal::dies([&] { statement; }, text), #statement " dies")
#define ASSERT_DEATH_IF_SUPPORTED(statement, text) \
  PCC_ASSERT(::testing::internal::dies([&] { statement; }, text), #statement " dies")
