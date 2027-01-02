// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

#pragma once
#pragma GCC system_header
#include "reduce.h"

namespace cooperative_groups { namespace __v1 {

template <class T, class Op> __ftl_d T __ftl_scan_lanes(__ftl_lanes g, T v, Op op) {
  const int n = (int)g.size(), rank = (int)g.thread_rank();
  for (int d = 1; d < n; d *= 2) {
    T before = g.shfl_up(v, d);
    if (rank >= d) v = op(v, before);
  }
  return v;
}
template <class G, class T, class Op>
__ftl_d T inclusive_scan(const G& g, T v, Op op) { return __ftl_scan_lanes(__ftl_members(g), v, op); }
template <class G, class T> __ftl_d T inclusive_scan(const G& g, T v) { return inclusive_scan(g, v, plus<T>()); }
template <class G, class T, class Op> __ftl_d T exclusive_scan(const G& g, T v, Op op) {
  const __ftl_lanes lanes = __ftl_members(g);
  T before = lanes.shfl_up(__ftl_scan_lanes(lanes, v, op), 1);
  return lanes.thread_rank() == 0 ? T() : before;
}
template <class G, class T> __ftl_d T exclusive_scan(const G& g, T v) { return exclusive_scan(g, v, plus<T>()); }

template <class A, class T, class Op> __ftl_d T __ftl_update_by_last(const __ftl_lanes& lanes, A& dst, T scan, Op op) {
  const int last = (int)lanes.size() - 1;
  return lanes.shfl((int)lanes.thread_rank() == last ? __ftl_update(dst, scan, op) : scan, last);
}
template <class G, class A, class T, class Op> __ftl_d T inclusive_scan_update(const G& g, A&& dst, T v, Op op) {
  const __ftl_lanes lanes = __ftl_members(g);
  v = __ftl_scan_lanes(lanes, v, op);
  return op(__ftl_update_by_last(lanes, dst, v, op), v);
}
template <class G, class A, class T>
__ftl_d T inclusive_scan_update(const G& g, A&& dst, T v) { return inclusive_scan_update(g, dst, v, plus<T>()); }
template <class G, class A, class T, class Op> __ftl_d T exclusive_scan_update(const G& g, A&& dst, T v, Op op) {
  const __ftl_lanes lanes = __ftl_members(g);
  v = __ftl_scan_lanes(lanes, v, op);
  const T old = __ftl_update_by_last(lanes, dst, v, op), before = lanes.shfl_up(v, 1);
  return op(old, lanes.thread_rank() == 0 ? T() : before);
}
template <class G, class A, class T>
__ftl_d T exclusive_scan_update(const G& g, A&& dst, T v) { return exclusive_scan_update(g, dst, v, plus<T>()); }

} using namespace __v1; }
