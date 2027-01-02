"""Routines of the runtime: the methods of arrays."""

SOURCE = r'''
function array_push(self, values) {
  need_array(self)
  if (self[3] & 6) not_extensible(self[1])
  for (let i = 0; i < values.length; i++) append(self, values[i])
  return self[1]
}

function array_pop(self) {
  need_array(self)
  const count = self[1]
  if (count === 0) return undefined
  if (self[3] & 6) not_deletable(count - 1, self)
  const found = present(self[0][count - 1])
  self[0][count - 1] = HOLE
  self[1] = count - 1
  return found
}

function array_shift(self) {
  need_array(self)
  const count = self[1]
  if (count === 0) return undefined
  if (self[3] & 6) not_deletable(count - 1, self)
  const elements = self[0]
  const found = present(elements[0])
  for (let i = 1; i < count; i++) elements[i - 1] = elements[i]
  elements[count - 1] = HOLE
  self[1] = count - 1
  return found
}

function array_unshift(self, values) {
  need_array(self)
  if (self[3] & 6) not_extensible(self[1])
  const more = values.length
  const count = self[1]
  for (let i = 0; i < more; i++) append(self, HOLE)
  const elements = self[0]
  for (let i = count - 1; i >= 0; i = i - 1) elements[i + more] = elements[i]
  for (let i = 0; i < more; i++) elements[i] = values[i]
  return self[1]
}

function relative(value, count, missing) {
  // An index counted from the end if it is negative, inside of 0 to count.
  if (value === undefined) return missing
  const found = to_integer(value)
  if ($is_float(found)) return $float_less(found, $float(0)) ? 0 : count
  if (found < 0) return found + count < 0 ? 0 : found + count
  return found > count ? count : found
}

function array_slice(self, start, end) {
  const list = array_like(self)
  const length = list[1]
  const first = relative(start, length, 0)
  const last = relative(end, length, length)
  const found = $new_array(last > first ? last - first : 0, HOLE)
  const limit = last < list[1] ? last : list[1]
  if (limit > first) $copy_fields(found, 0, list[0], first, limit - first)
  return array_of(found)
}

function array_splice(self, values) {
  need_array(self)
  if (self[3] & 6) type_error("Cannot add/remove sealed array elements")
  const count = self[1]
  const start = relative(argument(values, 0), count, 0)
  let removed = 0
  if (values.length === 1) removed = count - start
  if (values.length > 1) removed = relative_count(argument(values, 1), count - start)
  const found = new_list()
  for (let i = 0; i < removed; i++) append(found, self[0][start + i])
  const added = values.length > 2 ? values.length - 2 : 0
  if (added > removed) for (let i = removed; i < added; i++) append(self, HOLE)
  const elements = self[0]
  if (added > removed)
    for (let i = count - 1; i >= start + removed; i = i - 1) elements[i + added - removed] = elements[i]
  if (added < removed) {
    for (let i = start + removed; i < count; i++) elements[i + added - removed] = elements[i]
    set_length(self, count + added - removed)
  }
  for (let i = 0; i < added; i++) elements[start + i] = values[i + 2]
  return found
}

function relative_count(value, limit) {
  const found = to_integer(value)
  if ($is_float(found)) return $float_less(found, $float(0)) ? 0 : limit
  return found < 0 ? 0 : found > limit ? limit : found
}

function array_concat(self, values) {
  const list = array_like(self)
  const found = array_slice(list, 0, undefined)
  for (let i = 0; i < values.length; i++) {
    const value = values[i]
    if ($is(value, ARRAY)) for (let k = 0; k < value[1]; k++) append(found, value[0][k])
    else append(found, value)
  }
  return found
}

function array_join(self, separator) {
  const list = array_like(self)
  const between = separator === undefined ? "," : to_text(separator)
  const parts = $new_array(list[1], "")
  let size = 0
  for (let i = 0; i < parts.length; i++) {
    const value = element(list, i)
    if (value !== undefined && value !== null) {
      const text = to_text(value)
      parts[i] = text
      size = size + text.length
    }
  }
  if (parts.length === 0) return ""
  const found = $new_text(size + between.length * (parts.length - 1))
  let at = 0
  for (let i = 0; i < parts.length; i++) {
    if (i > 0) {
      $copy_text(found, at, between, 0, between.length)
      at = at + between.length
    }
    const part = parts[i]
    $copy_text(found, at, part, 0, part.length)
    at = at + part.length
  }
  return found
}

function array_to_text(self) {
  return array_join(self, undefined)
}

function array_reverse(self) {
  need_array(self)
  const elements = self[0]
  let low = 0
  let high = self[1] - 1
  while (low < high) {
    const saved = elements[low]
    elements[low] = elements[high]
    elements[high] = saved
    low = low + 1
    high = high - 1
  }
  return self
}

function array_index_of(self, value, start) {
  const list = array_like(self)
  for (let i = relative(start, list[1], 0); i < list[1]; i++)
    if (has_element(list, i)) if (strictly_equal(list[0][i], value)) return i
  return -1
}

function array_last_index_of(self, values) {
  const list = array_like(self)
  const count = list[1]
  let i = count - 1
  if (values.length > 1) {
    const start = to_integer(values[1])
    if ($is_float(start)) { if ($float_less(start, $float(0))) return -1 }
    else if (start < 0) i = count + start
    else if (start < i) i = start
  }
  while (i >= 0) {
    if (has_element(list, i)) if (strictly_equal(list[0][i], argument(values, 0))) return i
    i = i - 1
  }
  return -1
}

function array_includes(self, value, start) {
  const list = array_like(self)
  for (let i = relative(start, list[1], 0); i < list[1]; i++) if (same_value_zero(element(list, i), value)) return true
  return false
}

function array_for_each(self, f, receiver) {
  const list = array_like(self)
  need_function(f)
  const count = list[1]
  for (let i = 0; i < count; i++) if (has_element(list, i)) call3(f, receiver, list[0][i], i, self)
  return undefined
}

function array_map(self, f, receiver) {
  const list = array_like(self)
  need_function(f)
  const count = list[1]
  const found = $new_array(count, HOLE)
  for (let i = 0; i < count; i++) if (has_element(list, i)) found[i] = call3(f, receiver, list[0][i], i, self)
  return array_of(found)
}

function array_filter(self, f, receiver) {
  const list = array_like(self)
  need_function(f)
  const count = list[1]
  const found = new_list()
  for (let i = 0; i < count; i++) if (has_element(list, i)) {
    const value = list[0][i]
    if (truthy(call3(f, receiver, value, i, self))) append(found, value)
  }
  return found
}

function array_some(self, f, receiver) {
  const list = array_like(self)
  need_function(f)
  const count = list[1]
  for (let i = 0; i < count; i++) if (has_element(list, i))
    if (truthy(call3(f, receiver, list[0][i], i, self))) return true
  return false
}

function array_every(self, f, receiver) {
  const list = array_like(self)
  need_function(f)
  const count = list[1]
  for (let i = 0; i < count; i++) if (has_element(list, i))
    if (!truthy(call3(f, receiver, list[0][i], i, self))) return false
  return true
}

function find_first(self, f, receiver) {
  need_array(self)
  need_function(f)
  const count = self[1]
  for (let i = 0; i < count; i++) if (truthy(call3(f, receiver, element(self, i), i, self))) return i
  return -1
}

function find_last(self, f, receiver) {
  need_array(self)
  need_function(f)
  for (let i = self[1] - 1; i >= 0; i = i - 1) if (truthy(call3(f, receiver, element(self, i), i, self))) return i
  return -1
}

function array_find(self, f, receiver) {
  // The value is read before the call, which can change the array.
  need_array(self)
  need_function(f)
  const count = self[1]
  for (let i = 0; i < count; i++) {
    const value = element(self, i)
    if (truthy(call3(f, receiver, value, i, self))) return value
  }
  return undefined
}

function array_find_last(self, f, receiver) {
  need_array(self)
  need_function(f)
  for (let i = self[1] - 1; i >= 0; i = i - 1) {
    const value = element(self, i)
    if (truthy(call3(f, receiver, value, i, self))) return value
  }
  return undefined
}

function array_reduce(self, values) {
  const list = array_like(self)
  const f = argument(values, 0)
  need_function(f)
  const count = list[1]
  let i = 0
  let found = argument(values, 1)
  if (values.length < 2) {
    while (i < count) { if (has_element(list, i)) break; i = i + 1 }
    if (i === count) type_error("Reduce of empty array with no initial value")
    found = list[0][i]
    i = i + 1
  }
  while (i < count) {
    if (has_element(list, i)) found = call_packed(f, undefined, [found, list[0][i], i, self])
    i = i + 1
  }
  return found
}

function array_reduce_right(self, values) {
  const list = array_like(self)
  const f = argument(values, 0)
  need_function(f)
  let i = list[1] - 1
  let found = argument(values, 1)
  if (values.length < 2) {
    while (i >= 0) { if (has_element(list, i)) break; i = i - 1 }
    if (i < 0) type_error("Reduce of empty array with no initial value")
    found = list[0][i]
    i = i - 1
  }
  while (i >= 0) {
    if (has_element(list, i)) found = call_packed(f, undefined, [found, list[0][i], i, self])
    i = i - 1
  }
  return found
}

function array_copy_within(self, target, start, end) {
  need_array(self)
  const length = self[1]
  let to = relative(target, length, 0)
  let from = relative(start, length, 0)
  let count = relative(end, length, length) - from
  if (count > length - to) count = length - to
  // An argument's valueOf may have changed the receiver during conversion.
  if (self[3] === 0 && self[1] === length) {
    if (count > 0) $copy_fields(self[0], to, self[0], from, count)
    return self
  }
  let step = 1
  if (from < to && to < from + count) {
    step = -1
    from = from + count - 1
    to = to + count - 1
  }
  while (count > 0) {
    if (has_element(self, from)) array_set(self, to, self[0][from])
    else if (has_element(self, to)) delete_property(self, to)
    from = from + step
    to = to + step
    count = count - 1
  }
  return self
}

function array_fill(self, value, start, end) {
  need_array(self)
  const length = self[1]
  const first = relative(start, length, 0)
  const last = relative(end, length, length)
  if (self[3] === 0 && self[1] === length) {
    if (last > first) $fill_fields(self[0], first, last - first, value)
    return self
  }
  for (let i = first; i < last; i++) array_set(self, i, value)
  return self
}

function array_at(self, index) {
  const list = array_like(self)
  const found = to_integer(index)
  if ($is_float(found)) return undefined
  return element(list, found < 0 ? found + list[1] : found)
}

function array_flat(self, depth) {
  need_array(self)
  const found = new_list()
  flatten(found, self, depth === undefined ? 1 : relative_count(depth, 1000000))
  return found
}

function flatten(found, array, depth) {
  for (let i = 0; i < array[1]; i++) if (has_element(array, i)) {
    const value = array[0][i]
    if (depth > 0 && $is(value, ARRAY)) flatten(found, value, depth - 1)
    else append(found, value)
  }
}

function array_flat_map(self, f, receiver) {
  return array_flat(array_map(self, f, receiver), 1)
}

function array_values(self) {
  if (!$is(self, OBJECT)) need_array(self)
  return $make(ITERATOR, 0, self, 0, undefined, undefined)
}

function array_keys(self) {
  need_array(self)
  return $make(ITERATOR, 1, self, 0, undefined, undefined)
}

function array_entries(self) {
  need_array(self)
  return $make(ITERATOR, 2, self, 0, undefined, undefined)
}

function array_sort(self, f) {
  need_array(self)
  if (f !== undefined && !$is(f, FUNCTION))
    type_error(concat("The comparison function must be either a function or undefined: ", to_text(f)))
  if (self[3] & 4) read_only(0, self)
  // Undefined values go to the end, and holes behind them. The sort is stable.
  const values = new_list()
  let missing = 0
  const count = self[1]
  for (let i = 0; i < count; i++) if (has_element(self, i)) {
    const value = self[0][i]
    if (value === undefined) missing = missing + 1
    else append(values, value)
  }
  const size = values[1]
  const texts = $new_array(size, undefined)
  if (f === undefined) for (let i = 0; i < size; i++) texts[i] = to_text(values[0][i])
  const order = sorted_places(values[0], texts, size, f)
  const elements = self[0]
  for (let i = 0; i < size; i++) elements[i] = values[0][order[i]]
  for (let i = size; i < count; i++) elements[i] = i < size + missing ? undefined : HOLE
  return self
}

function sorted_places(values, texts, size, f) {
  // Insertion for less than 64 values, as V8 sorts them. So even a function that contradicts itself gives
  // the same order there. Longer arrays are sorted in parts, which are then merged.
  const input = [values, texts, size, f]
  const part = size < 64 ? 64 : 32
  let from = $new_array(size, 0)
  let to = $new_array(size, 0)
  for (let i = 0; i < size; i++) from[i] = i
  for (let low = 0; low < size; low = low + part) insert_places(input, from, low, low + part < size ? low + part : size)
  for (let width = part; width < size; width = width * 2) {
    for (let low = 0; low < size; low = low + width * 2) merge_places(input, from, to, low, width)
    const saved = from
    from = to
    to = saved
  }
  return from
}

function insert_places(input, places, low, high) {
  if (high - low < 2) return undefined
  // The part starts with a run in order, or in the opposite one.
  const falling = stands_before(input, places[low + 1], places[low])
  let end = low + 2
  while (end < high) {
    if (stands_before(input, places[end], places[end - 1]) !== falling) break
    end = end + 1
  }
  if (falling) for (let i = 0; i < (end - low) / 2; i++) {
    const place = places[low + i]
    places[low + i] = places[end - 1 - i]
    places[end - 1 - i] = place
  }
  for (let next = end; next < high; next++) {
    const place = places[next]
    let left = low
    let right = next
    while (left < right) {
      const middle = left + (right - left) / 2
      if (stands_before(input, place, places[middle])) right = middle
      else left = middle + 1
    }
    for (let i = next; i > left; i = i - 1) places[i] = places[i - 1]
    places[left] = place
  }
}

function merge_places(input, from, to, low, width) {
  const size = input[2]
  const middle = low + width < size ? low + width : size
  const high = middle + width < size ? middle + width : size
  let left = low
  let right = middle
  for (let at = low; at < high; at++) {
    let first = 0
    if (left < middle) first = right >= high ? 1 : !stands_before(input, from[right], from[left])
    if (first) { to[at] = from[left]; left = left + 1 }
    else { to[at] = from[right]; right = right + 1 }
  }
}

function stands_before(input, a, b) {
  // Whether the first value has to stand before the second.
  if (input[3] === undefined) return text_compare(input[1][a], input[1][b]) < 0
  const found = to_number(call2(input[3], undefined, input[0][a], input[0][b]))
  return $is_integer(found) ? found < 0 : $float_less(found, $float(0))
}

function array_to_sorted(self, f) {
  return array_sort(array_copy(self), f)
}

function array_to_reversed(self) {
  return array_reverse(array_copy(self))
}

function array_copy(self) {
  need_array(self)
  return array_of(exact_elements(self))
}

function array_with(self, index, value) {
  need_array(self)
  const place = to_integer(index)
  const at = $is_integer(place) ? place < 0 ? place + self[1] : place : -1
  if (!$below(at, self[1])) range_error(concat("Invalid index : ", to_text(index)))
  const found = array_copy(self)
  found[0][at] = value
  return found
}

function array_is_array(self, value) {
  return $is(value, ARRAY) ? true : false
}

function array_from(self, source, f, receiver) {
  if (f !== undefined) need_function(f)
  const found = new_list()
  if ($is(source, OBJECT) ? is_nothing(get(source, $symbol(0))) : $tag_of(source) === 0 && !is_nothing(source)) {
    const length = to_integer(get(source, $key("length")))
    const count = $is_integer(length) ? length : 0
    for (let i = 0; i < count; i++) {
      const value = get(source, i)
      append(found, f === undefined ? value : call2(f, receiver, value, i))
    }
    return found
  }
  const items = iterate(source, undefined)
  let i = 0
  while (has_more(items, i)) {
    const value = next_item(items, i)
    append(found, f === undefined ? value : call2(f, receiver, value, i))
    i = i + 1
  }
  return found
}

function array_from_values(self, values) {
  return array_of(values)
}

function new_array_object(values) {
  if (values.length !== 1 || !$is_integer(values[0]) && !$is_float(values[0])) return array_of(values)
  const count = values[0]
  if (!$is_integer(count) || count < 0 || count > 4294967295) range_error("Invalid array length")
  const found = new_list()
  set_length(found, count)
  return found
}
'''
