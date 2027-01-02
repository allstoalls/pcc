"""Routines of the runtime: the methods of strings. Each takes `this` first."""

SOURCE = r'''
function this_text(value) {
  if ($is_text(value)) return value
  if (value === undefined || value === null) type_error("String.prototype method called on null or undefined")
  return to_text(value)
}

function empty() {
  return ""
}

function text_char_at(self, index) {
  const text = this_text(self)
  const at = to_integer(index)
  return $is_integer(at) && $below(at, text.length / 2) ? slice_text(text, at, at + 1) : ""
}

function text_char_code_at(self, index) {
  const text = this_text(self)
  const at = to_integer(index)
  return $is_integer(at) && $below(at, text.length / 2) ? unit_at(text, at) : NAN
}

function text_code_point_at(self, index) {
  const text = this_text(self)
  const at = to_integer(index)
  if (!$is_integer(at) || !$below(at, text.length / 2)) return undefined
  const unit = unit_at(text, at)
  if (is_high(unit) && at + 1 < text.length / 2) {
    const low = unit_at(text, at + 1)
    if (is_low(low)) return (unit - 55296) * 1024 + low - 56320 + 65536
  }
  return unit
}

function text_at(self, index) {
  const text = this_text(self)
  const place = to_integer(index)
  if (!$is_integer(place)) return undefined
  const at = place < 0 ? place + text.length / 2 : place
  return $below(at, text.length / 2) ? slice_text(text, at, at + 1) : undefined
}

function match_at(text, at, part) {
  // Whether the part stands at this code unit. It fits into the text there.
  return text_equal_at(text, at * 2, part, part.length)
}

function text_find(text, part, start) {
  const last = (text.length - part.length) / 2
  if (part.length === 0) return start
  const first = $text_byte(part, 1)
  for (let at = start; at <= last; at++)
    if ($text_byte(text, at * 2 + 1) === first) if (match_at(text, at, part)) return at
  return -1
}

function text_index_of(self, part, start) {
  const text = this_text(self)
  const search = to_text(part)
  return text_find(text, search, relative_count(start, text.length / 2))
}

function text_last_index_of(self, part, start) {
  const text = this_text(self)
  const search = to_text(part)
  const limit = to_number(start)
  let at = (text.length - search.length) / 2
  if ($is_integer(limit)) if (limit < at) at = limit < 0 ? 0 : limit
  if (text.length < search.length) return -1
  while (at >= 0) {
    if (match_at(text, at, search)) return at
    at = at - 1
  }
  return -1
}

function text_includes(self, part, start) {
  return text_index_of(self, part, start) >= 0 ? true : false
}

function text_starts_with(self, part, start) {
  const text = this_text(self)
  const search = to_text(part)
  const at = relative_count(start, text.length / 2)
  return at * 2 + search.length <= text.length && match_at(text, at, search) ? true : false
}

function text_ends_with(self, part, end) {
  const text = this_text(self)
  const search = to_text(part)
  const last = end === undefined ? text.length / 2 : relative_count(end, text.length / 2)
  const at = last - search.length / 2
  return at >= 0 && match_at(text, at, search) ? true : false
}

function text_slice(self, start, end) {
  const text = this_text(self)
  const count = text.length / 2
  const first = relative(start, count, 0)
  const last = relative(end, count, count)
  return first < last ? slice_text(text, first, last) : ""
}

function text_substring(self, start, end) {
  const text = this_text(self)
  const count = text.length / 2
  const first = relative_count(start, count)
  const last = end === undefined ? count : relative_count(end, count)
  return first < last ? slice_text(text, first, last) : slice_text(text, last, first)
}

function text_substr(self, start, length) {
  const text = this_text(self)
  const count = text.length / 2
  const first = relative(start, count, 0)
  const size = length === undefined ? count - first : relative_count(length, count - first)
  return slice_text(text, first, first + size)
}

function change_case(value, low, high, change) {
  const text = this_text(value)
  const found = $new_text(text.length)
  for (let i = 0; i < text.length; i = i + 2) {
    const upper = $text_byte(text, i)
    const unit = $text_byte(text, i + 1)
    if (upper !== 0 || unit > 127) unsupported("letter-case: the case of a letter beyond ASCII")
    $set_text_byte(found, i + 1, unit >= low && unit <= high ? unit + change : unit)
  }
  return found
}

function text_to_upper(self) {
  return change_case(self, 97, 122, -32)
}

function text_to_lower(self) {
  return change_case(self, 65, 90, 32)
}

function text_trim(self) {
  const text = this_text(self)
  const start = skip_space(text, 0)
  return slice_text(text, start, space_end(text, start))
}

function text_trim_start(self) {
  const text = this_text(self)
  return slice_text(text, skip_space(text, 0), text.length / 2)
}

function text_trim_end(self) {
  const text = this_text(self)
  return slice_text(text, 0, space_end(text, 0))
}

function text_match(self, pattern) {
  return match_by($symbol(5), this_text(self), pattern, undefined)
}

function text_match_all(self, pattern) {
  if ($is(pattern, OBJECT)) if (is_pattern(pattern)) if (!truthy(get(pattern, $key("global"))))
    type_error("String.prototype.matchAll called with a non-global RegExp argument")
  return match_by($symbol(6), this_text(self), pattern, "g")
}

function text_search(self, pattern) {
  return match_by($symbol(8), this_text(self), pattern, undefined)
}

function match_by(symbol, text, pattern, flags) {
  if (is_object(pattern)) {
    const method = get(pattern, symbol)
    if (!is_nothing(method)) return call1(method, pattern, text)
  }
  const made = construct2($error("RegExp"), pattern, flags)
  return call1(get(made, symbol), made, text)
}

function is_pattern(value) {
  return !is_nothing(get(value, $symbol(5)))
}

function text_split(self, separator, limit) {
  if (is_object(separator)) {
    const method = get(separator, $symbol(9))
    if (!is_nothing(method)) return call2(method, separator, this_text(self), limit)
  }
  const text = this_text(self)
  const count = text.length / 2
  const most = limit === undefined ? 4294967295 : to_int32(limit) & 4294967295
  const found = new_list()
  if (separator === undefined) {
    if (most > 0) append(found, text)
    return found
  }
  const between = to_text(separator)
  if (most === 0) return found
  const size = between.length / 2
  if (size === 0) {
    for (let i = 0; i < count && i < most; i++) append(found, slice_text(text, i, i + 1))
    return found
  }
  let start = 0
  while (1) {
    const at = text_find(text, between, start)
    append(found, slice_text(text, start, at < 0 ? count : at))
    if (at < 0 || found[1] >= most) break
    start = at + size
  }
  return found
}

function text_concat(self, values) {
  let found = this_text(self)
  for (let i = 0; i < values.length; i++) found = concat(found, to_text(values[i]))
  return found
}

function text_repeat(self, times) {
  const text = this_text(self)
  const count = to_integer(times)
  if (!$is_integer(count) || count < 0) range_error(concat("Invalid count value: ", to_text(times)))
  if (text.length === 0) return ""
  if (count * text.length > 1073741776) range_error("Invalid string length")
  const found = $new_text(count * text.length)
  for (let i = 0; i < count; i++) $copy_text(found, i * text.length, text, 0, text.length)
  return found
}

function padding(size, length, filler) {
  // The text that makes a text of `size` units as long as `length`.
  const count = relative_count(length, SAFE) - size
  const fill = filler === undefined ? " " : to_text(filler)
  if (count <= 0 || fill.length === 0) return ""
  if (count + size > 536870888) range_error("Invalid string length")
  const units = fill.length / 2
  return slice_text(text_repeat(fill, (count + units - 1) / units), 0, count)
}

function text_pad_start(self, length, filler) {
  const text = this_text(self)
  return concat(padding(text.length / 2, length, filler), text)
}

function text_pad_end(self, length, filler) {
  const text = this_text(self)
  return concat(text, padding(text.length / 2, length, filler))
}

function replacement(text, at, part, by) {
  if ($is(by, FUNCTION)) return to_text(call3(by, undefined, part, at, text))
  const count = by.length / 2
  let found = ""
  let start = 0
  for (let i = 0; i < count - 1; i++) if (unit_at(by, i) === 36) {
    const sign = unit_at(by, i + 1)
    let piece = undefined
    if (sign === 36) piece = "$"
    if (sign === 38) piece = part
    if (sign === 96) piece = slice_text(text, 0, at)
    if (sign === 39) piece = slice_text(text, at + part.length / 2, text.length / 2)
    if (piece !== undefined) {
      found = concat(concat(found, slice_text(by, start, i)), piece)
      start = i + 2
      i = i + 1
    }
  }
  return concat(found, slice_text(by, start, count))
}

function replace_some(self, part, by, all) {
  if (is_object(part)) {
    const method = get(part, $symbol(7))
    if (!is_nothing(method)) {
      if (all) if (is_pattern(part)) if (!truthy(get(part, $key("global"))))
        type_error("String.prototype.replaceAll called with a non-global RegExp argument")
      return call2(method, part, this_text(self), by)
    }
  }
  const text = this_text(self)
  const search = to_text(part)
  const change = $is(by, FUNCTION) ? by : to_text(by)
  const count = text.length / 2
  const size = search.length / 2
  let found = ""
  let start = 0
  let from = 0
  while (from <= count) {
    const at = text_find(text, search, from)
    if (at < 0) break
    found = concat(concat(found, slice_text(text, start, at)), replacement(text, at, search, change))
    start = at + size
    from = size === 0 ? at + 1 : start
    if (!all) break
  }
  return concat(found, slice_text(text, start, count))
}

function text_replace(self, part, by) {
  return replace_some(self, part, by, 0)
}

function text_replace_all(self, part, by) {
  return replace_some(self, part, by, 1)
}

function text_value_of(self) {
  if (!$is_text(self)) type_error("String.prototype.valueOf requires that 'this' be a String")
  return self
}

function text_iterator(self) {
  return $make(ITERATOR, 0, code_points(this_text(self)), 0, undefined, undefined)
}

function text_from_char_codes(self, values) {
  const found = $new_text(values.length * 2)
  for (let i = 0; i < values.length; i++) {
    const unit = to_int32(values[i]) & 65535
    $set_text_byte(found, i * 2, unit >> 8)
    $set_text_byte(found, i * 2 + 1, unit & 255)
  }
  return found
}

function text_from_code_points(self, values) {
  let found = ""
  for (let i = 0; i < values.length; i++) {
    const point = to_number(values[i])
    if (!$is_integer(point) || point < 0 || point > 1114111)
      range_error(concat("Invalid code point ", to_text(values[i])))
    if (point < 65536) found = concat(found, unit_text(point))
    else {
      const high = unit_text(55296 + (point - 65536 >> 10))
      found = concat(concat(found, high), unit_text(56320 + (point - 65536 & 1023)))
    }
  }
  return found
}
'''
