// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <optional>
#include "detail/thrust.h"

namespace thrust {
struct new_stream_t {};
inline constexpr new_stream_t new_stream{};
class device_event {
  bool valid_ = false;

 public:
  device_event() = default;
  explicit device_event(new_stream_t) : valid_(true) {}
  bool valid_stream() const { return valid_; }
  bool ready() const { return valid_; }
  void wait() const {}
};
template <class T> class device_future {
  std::optional<T> value_;

 public:
  using value_type = T;
  device_future() = default;
  explicit device_future(T v) : value_((T&&)v) {}
  bool valid_stream() const { return value_.has_value(); }
  bool valid_content() const { return value_.has_value(); }
  bool ready() const { return value_.has_value(); }
  void wait() const {}
  T get() const { return *value_; }
  T extract() { return (T&&)*value_; }
};
template <class... E> device_event when_all(E&&...) { return device_event(new_stream); }
}
