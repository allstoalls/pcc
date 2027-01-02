// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#include <iterator>
#include "../detail/thrust.h"
namespace thrust {
struct incrementable_traversal_tag {};
struct single_pass_traversal_tag : incrementable_traversal_tag {};
struct forward_traversal_tag : single_pass_traversal_tag {};
struct bidirectional_traversal_tag : forward_traversal_tag {};
struct random_access_traversal_tag : bidirectional_traversal_tag {};
using input_device_iterator_tag = std::input_iterator_tag;
using output_device_iterator_tag = std::output_iterator_tag;
using forward_device_iterator_tag = std::forward_iterator_tag;
using bidirectional_device_iterator_tag = std::bidirectional_iterator_tag;
using random_access_device_iterator_tag = std::random_access_iterator_tag;
using input_host_iterator_tag = std::input_iterator_tag;
using output_host_iterator_tag = std::output_iterator_tag;
using forward_host_iterator_tag = std::forward_iterator_tag;
using bidirectional_host_iterator_tag = std::bidirectional_iterator_tag;
using random_access_host_iterator_tag = std::random_access_iterator_tag;
using input_universal_iterator_tag = std::input_iterator_tag;
using output_universal_iterator_tag = std::output_iterator_tag;
using forward_universal_iterator_tag = std::forward_iterator_tag;
using bidirectional_universal_iterator_tag = std::bidirectional_iterator_tag;
using random_access_universal_iterator_tag = std::random_access_iterator_tag;
}
