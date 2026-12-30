/* The lock classes that <mutex> and <shared_mutex> share ([thread.lock]).
 *
 * An operation that the standard reports as a system_error exception, such as
 * unlock() of a lock that owns nothing, ends the program. The timed functions
 * are not provided.
 */
#ifndef PCC_OWNED_CPP_LOCKS
#define PCC_OWNED_CPP_LOCKS

#pragma GCC system_header

#include <cstdlib>

namespace std {

// The constructors take these by reference: arm64 Linux has no class arguments by value yet.
struct defer_lock_t { explicit defer_lock_t() = default; };
struct try_to_lock_t { explicit try_to_lock_t() = default; };
struct adopt_lock_t { explicit adopt_lock_t() = default; };
inline constexpr defer_lock_t defer_lock{};
inline constexpr try_to_lock_t try_to_lock{};
inline constexpr adopt_lock_t adopt_lock{};

template<class _Mutex>
class unique_lock {
 public:
  typedef _Mutex mutex_type;

  unique_lock() noexcept : __held(nullptr), __owns(false) {}
  explicit unique_lock(mutex_type &__m) : __held(&__m), __owns(false) { __m.lock(); __owns = true; }
  unique_lock(mutex_type &__m, const defer_lock_t &) noexcept : __held(&__m), __owns(false) {}
  unique_lock(mutex_type &__m, const try_to_lock_t &) : __held(&__m), __owns(__m.try_lock()) {}
  unique_lock(mutex_type &__m, const adopt_lock_t &) : __held(&__m), __owns(true) {}
  ~unique_lock() { if (__owns) __held->unlock(); }
  unique_lock(const unique_lock &) = delete;
  unique_lock &operator=(const unique_lock &) = delete;
  unique_lock(unique_lock &&__other) noexcept : __held(__other.__held), __owns(__other.__owns) {
    __other.__held = nullptr;
    __other.__owns = false;
  }
  unique_lock &operator=(unique_lock &&__other) {
    if (__owns)
      __held->unlock();
    mutex_type *__taken = __other.__held;
    bool __owned = __other.__owns;
    __other.__held = nullptr;
    __other.__owns = false;
    __held = __taken;
    __owns = __owned;
    return *this;
  }

  void lock() { __require(!__owns); __held->lock(); __owns = true; }
  bool try_lock() { __require(!__owns); __owns = __held->try_lock(); return __owns; }
  void unlock() { __require(__owns); __held->unlock(); __owns = false; }
  void swap(unique_lock &__other) noexcept {
    mutex_type *__m = __held;
    bool __o = __owns;
    __held = __other.__held;
    __owns = __other.__owns;
    __other.__held = __m;
    __other.__owns = __o;
  }
  mutex_type *release() noexcept {
    mutex_type *__m = __held;
    __held = nullptr;
    __owns = false;
    return __m;
  }
  bool owns_lock() const noexcept { return __owns; }
  explicit operator bool() const noexcept { return __owns; }
  mutex_type *mutex() const noexcept { return __held; }

 private:
  void __require(bool __possible) const {
    if (!__held || !__possible)
      ::abort();
  }
  mutex_type *__held;
  bool __owns;
};

template<class _Mutex>
inline void swap(unique_lock<_Mutex> &__a, unique_lock<_Mutex> &__b) noexcept { __a.swap(__b); }

}

#endif
