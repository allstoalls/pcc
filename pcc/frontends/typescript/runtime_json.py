"""Routines of the runtime: `JSON.stringify` and `JSON.parse`, with the messages that V8 gives for wrong texts.

The state of a reader is its text, the place of the next code unit and the number of units.
"""

SOURCE = r'''
function json_stringify(self, value, replacer, space) {
  const parts = new_list()
  const change = is_function_object(replacer) ? replacer : undefined
  const names = change === undefined && $is(replacer, ARRAY) ? json_names(replacer) : undefined
  // What every part needs: the texts so far, the objects around with their keys, the gap, and what the program chose.
  const state = [parts, new_list(), json_gap(space), change, names]
  let holder = undefined
  if (change !== undefined) {
    holder = new_object(OBJECT_PROTOTYPE)
    define(holder, key_of_text(""), value)
  }
  if (!json_write(state, holder, value, "", "")) return undefined
  return array_join(parts, "")
}

function json_names(list) {
  // The names that a list allows, each once.
  const found = new_list()
  for (let i = 0; i < list[1]; i++) {
    const item = element(list, i)
    const name = $is_text(item) ? item : $is_integer(item) || $is_float(item) ? to_text(item) : undefined
    let known = name === undefined
    if (name !== undefined) for (let at = 0; at < found[1]; at++) if (text_equal(found[0][at], name)) known = true
    if (!known) append(found, name)
  }
  return found
}

function json_gap(space) {
  if ($is_text(space)) return space.length > 20 ? slice_text(space, 0, 10) : space
  if (!$is_integer(space) && !$is_float(space)) return ""
  return text_repeat(" ", relative_count(space, 10))
}

function json_write(state, holder, value, key, indentation) {
  // Whether JSON has the value. The texts get what it looks like.
  const parts = state[0]
  const around = state[1]
  const gap = state[2]
  let item = value
  if (is_object(value) || $bigints() && $is(value, BIGINT)) {
    const convert = get(value, $key("toJSON"))
    if (is_function_object(convert)) item = call1(convert, value, $is_text(key) ? key : key_name(key))
  }
  if (state[3] !== undefined) item = call2(state[3], holder, $is_text(key) ? key : key_name(key), item)
  if ($is_text(item)) return json_put(parts, json_quoted(item))
  if (item === null || item === true || item === false) return json_put(parts, to_text(item))
  if ($is_integer(item)) return json_put(parts, integer_text(item))
  if ($is_float(item)) return json_put(parts, is_finite_number(item) ? to_text(item) : "null")
  if ($bigints()) if ($is(item, BIGINT)) type_error("Do not know how to serialize a BigInt")
  if (!is_object(item) || is_function_object(item)) return 0
  const place = place_in(around, item)
  if (place >= 0) json_cycle(around, place, key)
  append(around, key)
  append(around, item)
  const inner = concat(indentation, gap)
  const start = gap.length === 0 ? "" : concat("\n", inner)
  const proxy = $proxies() && $is(item, PROXY)
  const list = proxy ? proxy_is_array(item) : $is(item, ARRAY)
  append(parts, list ? "[" : "{")
  let count = 0
  if (list) for (let i = 0; i < (proxy ? json_length(item) : item[1]); i++) {
    append(parts, i === 0 ? start : concat(",", start))
    if (!json_write(state, item, proxy ? get(item, i) : element(item, i), i, inner)) append(parts, "null")
    count = count + 1
  } else {
    const names = state[4] === undefined ? visit_own(item, 0) : state[4]
    for (let i = 0; i < names[1]; i++) {
      const name = names[0][i]
      const before = parts[1]
      append(parts, count === 0 ? start : concat(",", start))
      append(parts, concat(json_quoted(name), gap.length === 0 ? ":" : ": "))
      if (json_write(state, item, get(item, key_of_text(name)), name, inner)) count = count + 1
      else set_length(parts, before)
    }
  }
  if (count > 0 && gap.length > 0) append(parts, concat("\n", indentation))
  set_length(around, around[1] - 2)
  return json_put(parts, list ? "]" : "}")
}

function json_length(list) {
  const length = to_integer(get(list, $key("length")))
  return $is_integer(length) ? length : 0
}

function json_cycle(around, place, key) {
  // The way from the object to itself, as V8 tells it: at most the first two steps and the last one.
  const text = new_list()
  append(text, "Converting circular structure to JSON\n    --> starting at ")
  append(text, json_kind(around[0][place]))
  const count = around[1]
  for (let at = place + 2; at < count; at = at + 2) {
    if (at > place + 4 && at < count - 1) {
      if (at === place + 6 || at === place + 7) append(text, "\n    |     ...")
      if (at < count - 2) continue
    }
    append(text, "\n    |     ")
    append(text, json_step(around[0][at - 1]))
    append(text, " -> ")
    append(text, json_kind(around[0][at]))
  }
  append(text, "\n    --- ")
  append(text, json_step(key))
  append(text, " closes the circle")
  type_error(array_join(text, ""))
}

function json_kind(object) {
  const name = $is(object, ARRAY) ? "Array" : $is(object, OBJECT) && object[0] === null ? "Object" : constructor_name(object)
  return join4("object with constructor '", name, "'", "")
}

function json_step(key) {
  return $is_integer(key) ? concat("index ", integer_text(key)) : join4("property '", key, "'", "")
}

function json_put(parts, text) {
  append(parts, text)
  return 1
}

function json_quoted(text) {
  const count = text.length / 2
  const parts = new_list()
  append(parts, "\"")
  let start = 0
  for (let i = 0; i < count; i++) {
    const unit = unit_at(text, i)
    if (is_high(unit) && i + 1 < count) if (is_low(unit_at(text, i + 1))) {
      i = i + 1
      continue
    }
    if (unit < 32 || unit === 34 || unit === 92 || is_high(unit) || is_low(unit)) {
      append(parts, slice_text(text, start, i))
      append(parts, json_escaped(unit))
      start = i + 1
    }
  }
  append(parts, slice_text(text, start, count))
  append(parts, "\"")
  return array_join(parts, "")
}

function json_escaped(unit) {
  if (unit > 31 && unit < 128 || unit > 7 && unit < 14 && unit !== 11) return escaped(unit)
  return four_digits(unit)
}

function json_parse(self, text, reviver) {
  const source = to_text(text)
  const state = [source, 0, source.length / 2]
  const found = json_read(state)
  if (json_peek(state) >= 0) json_wrong(state, "Unexpected non-whitespace character after JSON")
  if (!is_function_object(reviver)) return found
  if (to_integer(get(reviver, $key("length"))) > 2)
    unsupported("json-reviver: JSON.parse with a function that takes the source text")
  const holder = new_object(OBJECT_PROTOTYPE)
  define(holder, key_of_text(""), found)
  return json_revive(holder, key_of_text(""), reviver)
}

function json_revive(holder, key, reviver) {
  // The function sees the values from the inside to the outside and can replace or remove each.
  const value = get(holder, key)
  if (is_object(value) && !is_function_object(value)) {
    const list = $is(value, ARRAY)
    const keys = list ? undefined : visit_own(value, 4)
    const count = list ? value[1] : keys[1]
    for (let i = 0; i < count; i++) {
      const inner = list ? i : keys[0][i]
      const made = json_revive(value, inner, reviver)
      if (made === undefined) delete_property(value, inner)
      else set(value, inner, made)
    }
  }
  return call2(reviver, holder, key_name(key), value)
}

function json_peek(state) {
  // The next code unit behind white space, or -1.
  while (state[1] < state[2]) {
    const unit = unit_at(state[0], state[1])
    if (unit !== 32 && unit !== 10 && unit !== 13 && unit !== 9) return unit
    state[1] = state[1] + 1
  }
  return -1
}

function json_unit(state) {
  return state[1] < state[2] ? unit_at(state[0], state[1]) : -1
}

function json_read(state) {
  const unit = json_peek(state)
  if (unit === 34) return json_text(state)
  if (unit === 123) return json_object(state)
  if (unit === 91) return json_array(state)
  if (unit === 45 || is_digit(unit)) return json_number(state)
  if (unit === 116) return json_word(state, "true", true)
  if (unit === 102) return json_word(state, "false", false)
  if (unit === 110) return json_word(state, "null", null)
  json_unexpected(state)
}

function json_word(state, word, value) {
  for (let i = 0; i < word.length / 2; i++) {
    if (json_unit(state) !== unit_at(word, i)) json_unexpected(state)
    state[1] = state[1] + 1
  }
  return value
}

function json_array(state) {
  const found = new_list()
  state[1] = state[1] + 1
  if (json_peek(state) === 93) {
    state[1] = state[1] + 1
    return found
  }
  while (1) {
    append(found, json_read(state))
    const unit = json_peek(state)
    if (unit !== 44 && unit !== 93) json_wrong(state, "Expected ',' or ']' after array element in JSON")
    state[1] = state[1] + 1
    if (unit === 93) return found
  }
}

function json_object(state) {
  const found = new_object(OBJECT_PROTOTYPE)
  state[1] = state[1] + 1
  let unit = json_peek(state)
  if (unit === 125) {
    state[1] = state[1] + 1
    return found
  }
  if (unit !== 34) json_wrong(state, "Expected property name or '}' in JSON")
  while (1) {
    const key = key_of_text(json_text(state))
    if (json_peek(state) !== 58) json_wrong(state, "Expected ':' after property name in JSON")
    state[1] = state[1] + 1
    define(found, key, json_read(state))
    unit = json_peek(state)
    if (unit !== 44 && unit !== 125) json_wrong(state, "Expected ',' or '}' after property value in JSON")
    state[1] = state[1] + 1
    if (unit === 125) return found
    if (json_peek(state) !== 34) json_wrong(state, "Expected double-quoted property name in JSON")
  }
}

function json_text(state) {
  const parts = new_list()
  state[1] = state[1] + 1
  let start = state[1]
  while (1) {
    const unit = json_unit(state)
    if (unit < 0) json_wrong(state, "Unterminated string in JSON")
    if (unit < 32) json_wrong(state, "Bad control character in string literal in JSON")
    if (unit === 34 || unit === 92) {
      append(parts, slice_text(state[0], start, state[1]))
      state[1] = state[1] + 1
      if (unit === 34) return array_join(parts, "")
      append(parts, unit_text(json_escape(state)))
      start = state[1]
    } else state[1] = state[1] + 1
  }
}

function json_escape(state) {
  const unit = json_unit(state)
  if (unit < 0) json_unexpected(state)
  const place = text_find("\"\\/bfnrt", unit_text(unit), 0)
  if (place < 0 && unit !== 117) json_wrong(state, "Bad escaped character in JSON")
  state[1] = state[1] + 1
  if (place >= 0) return unit_at("\"\\/\b\f\n\r\t", place)
  let value = 0
  for (let i = 0; i < 4; i++) {
    const digit = json_unit(state) < 0 ? -1 : digit_at(state[0], state[1], 16)
    if (digit < 0) json_wrong(state, "Bad Unicode escape in JSON")
    value = value * 16 + digit
    state[1] = state[1] + 1
  }
  return value
}

function is_digit(unit) {
  return unit >= 48 && unit <= 57
}

function json_digits(state) {
  while (is_digit(json_unit(state))) state[1] = state[1] + 1
  return undefined
}

function json_number(state) {
  const start = state[1]
  if (json_unit(state) === 45) {
    state[1] = state[1] + 1
    if (!is_digit(json_unit(state))) json_wrong(state, "No number after minus sign in JSON")
  }
  if (json_unit(state) === 48) {
    state[1] = state[1] + 1
    if (is_digit(json_unit(state))) json_unexpected(state)
  } else json_digits(state)
  if (json_unit(state) === 46) {
    state[1] = state[1] + 1
    if (!is_digit(json_unit(state))) json_wrong(state, "Unterminated fractional number in JSON")
    json_digits(state)
  }
  if (json_unit(state) === 101 || json_unit(state) === 69) {
    state[1] = state[1] + 1
    if (json_unit(state) === 43 || json_unit(state) === 45) state[1] = state[1] + 1
    if (!is_digit(json_unit(state))) json_wrong(state, "Exponent part is missing a number in JSON")
    json_digits(state)
  }
  return text_to_number(slice_text(state[0], start, state[1]))
}

function json_wrong(state, message) {
  const text = state[0]
  let line = 1
  let column = 1
  for (let i = 0; i < state[1]; i++) {
    const unit = unit_at(text, i)
    column = column + 1
    if (unit === 13 && i + 1 < state[1]) if (unit_at(text, i + 1) === 10) i = i + 1
    if (unit === 13 || unit === 10) {
      line = line + 1
      column = 1
    }
  }
  const place = join4(" (line ", integer_text(line), " column ", concat(integer_text(column), ")"))
  syntax_error(join4(message, " at position ", integer_text(state[1]), place))
}

function json_unexpected(state) {
  const text = state[0]
  const at = state[1]
  const count = state[2]
  const unit = json_unit(state)
  if (unit < 0) syntax_error("Unexpected end of JSON input")
  if (unit === 45 || is_digit(unit)) json_wrong(state, "Unexpected number in JSON")
  if (unit === 34) json_wrong(state, "Unexpected string in JSON")
  if (text_equal(text, "NaN") || text_equal(text, "Infinity") || text_equal(text, "undefined") ||
    text_equal(text, "[object Object]")) syntax_error(join4("\"", text, "\" is not valid JSON", ""))
  // A long text is shown only around the place.
  const cut = count > 20
  const start = cut && at >= 10 ? at - 10 : 0
  const end = cut && at < count - 10 ? at + 10 : count
  const part = join4(cut && at >= 10 ? "...\"" : "\"", slice_text(text, start, end),
    end < count ? "\"..." : "\"", " is not valid JSON")
  syntax_error(join4("Unexpected token '", unit_text(unit), "', ", part))
}
'''
