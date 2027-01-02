"""Routines of the runtime: the text that `console.log` prints, exactly as Node.js forms it.

The first argument `c` of the routines is the state of one inspection: columns
of indentation, depth of the object at hand, the objects around it, the ones
that contain themselves, and the depth below which objects are only named.

An object goes on one line if it has at most three levels inside and fits into
72 columns, and an array of more than six elements becomes a table.
"""

SOURCE = r'''
function log_text(values) {
  const count = values.length
  let found = ""
  let i = 0
  if (count > 1) if ($is_text(values[0])) {
    const state = [0, ""]  // How many values the format took, and its text.
    fill_format(state, values)
    if (state[0] > 0) {
      i = state[0]
      found = state[1]
    }
  }
  while (i < count) {
    const value = values[i]
    const text = $is_text(value) ? value : inspect(value, 2)
    found = i === 0 ? text : join4(found, " ", text, "")
    i = i + 1
  }
  return found
}

function fill_format(state, values) {
  const format = values[0]
  const last = format.length / 2 - 1
  let used = 0
  let start = 0
  for (let i = 0; i < last; i++) if (unit_at(format, i) === 37) {
    i = i + 1
    const unit = unit_at(format, i)
    if (unit === 37) {
      state[1] = concat(state[1], slice_text(format, start, i))
      start = i + 1
    } else if (used + 1 < values.length) if (is_format(unit)) {
      used = used + 1
      state[1] = join4(state[1], slice_text(format, start, i - 1), formatted(unit, values[used]), "")
      start = i + 1
    }
  }
  if (start > 0) {
    state[0] = used + 1
    state[1] = concat(state[1], slice_text(format, start, last + 1))
  }
  return undefined
}

function is_format(unit) {
  return unit === 115 || unit === 100 || unit === 105 || unit === 102 || unit === 106 || unit === 111 || unit === 79 ||
    unit === 99
}

function formatted(unit, value) {
  if (unit === 99) return ""
  if (unit === 79 || unit === 111 && !is_object(value)) return inspect(value, 2)
  if ($bigints()) if (unit === 100 || unit === 105) if ($is(value, BIGINT)) return number_shown(value)
  if (unit === 100) return number_shown(is_symbol(value) ? NAN : to_number(value))
  if (unit === 105) return number_shown(is_symbol(value) ? NAN : global_parse_int(undefined, value, undefined))
  if (unit === 102) return number_shown(is_symbol(value) ? NAN : global_parse_float(undefined, value))
  if (unit === 106) return to_text(json_stringify(undefined, value, undefined, undefined))
  if (unit !== 115) unsupported("console-format: the format %o of an object in console.log")
  if ($is_text(value)) return value
  if ($is(value, OBJECT)) if (own_text(value)) return to_text(value)
  return is_function_object(value) ? to_text(value) : inspect(value, 0)
}

function own_text(value) {
  // Whether the program itself says what the text of an object is.
  let holder = value
  while ($is(holder, OBJECT)) {
    if (own_entry(holder, $key("toString")) !== MISSING) return !(holder[4] & 1024)
    holder = holder[0]
  }
  return 0
}

function number_shown(value) {
  if ($bigints()) if ($is(value, BIGINT)) return concat(bigint_text(value, 10), "n")
  return zero(value) && $is_float(value) ? "-0" : to_text(value)
}

function inspect(value, depth) {
  return shown([0, 0, new_list(), new_list(), depth], value, 0)
}

function inspect_with(self, value, options) {
  // `inspect` of `node:util`, without the options that change the form of the text.
  let depth = 2
  if (is_object(options)) {
    const wanted = get(options, $key("depth"))
    if (wanted !== undefined) depth = wanted === null || wanted === INFINITY ? UNLIMITED : to_integer(wanted)
    const names = ["colors", "showHidden", "sorted", "getters", "numericSeparator", "showProxy"]
    for (let i = 0; i < names.length; i++) if (truthy(get(options, names[i])))
      unsupported(join4("inspect-option: the option '", names[i], "' of inspect", ""))
  }
  return inspect(value, depth)
}

function format_text(self, values) {
  return log_text(values)
}

function plain_style(self, text) {
  return to_text(text)
}

function shown(c, value, level) {
  if ($is_text(value)) return text_shown(c, value)
  if (is_symbol(value)) return symbol_name(value)
  if (!is_object(value)) return number_shown(value)
  if ($proxies()) if ($is(value, PROXY)) return value[1] === undefined ? "<Revoked Proxy>" : shown_of(c, value[0], level, value)
  return shown_of(c, value, level, value)
}

function shown_of(c, value, level, self) {
  // The text of an object that the program knows as `self`, which can be a Proxy of it.
  if ($proxies()) if ($is(value, PROXY)) return value[1] === undefined ? "<Revoked Proxy>" : shown_of(c, value[0], level, self)
  const custom = registered_symbol("nodejs.util.inspect.custom")
  if (custom !== MISSING) {
    const own = get(value, custom)
    if ($is(own, FUNCTION)) {
      const options = new_object(OBJECT_PROTOTYPE)
      insert(options, $key("depth"), c[4] === UNLIMITED ? INFINITY : c[4])
      insert(options, $key("stylize"), $library("pcc:system.stylize"))
      const found = call3(own, self, c[4] === UNLIMITED ? INFINITY : c[4] - level, options, $library("pcc:system.inspect"))
      if (found !== value) {
        if (found !== null) if (!is_object(found) || is_symbol(found) || $is(found, FUNCTION) || $is(found, CLASS))
          return text_replace_all(to_text(found), "\n", concat("\n", text_repeat(" ", c[0])))
        return shown(c, found, level)
      }
    }
  }
  if ($is(value, OBJECT)) if (value[4] & 32)
    unsupported("console-object: console.log of an object of the standard library")
  if (place_in(c[2], value) >= 0) {
    if (place_in(c[3], value) < 0) append(c[3], value)
    return join4("[Circular *", integer_text(place_in(c[3], value) + 1), "]", "")
  }
  return object_shown(c, value, level)
}

function place_in(list, value) {
  for (let i = 0; i < list[1]; i++) if ($identical(list[0][i], value)) return i
  return -1
}

function object_shown(c, value, level) {
  const tag = $tag_of(value)
  const list = tag === ARRAY
  const callable = tag === FUNCTION || tag === CLASS
  const properties = tag === OBJECT ? value : list ? value[2] : callable ? value[3] : undefined
  const places = shown_places(properties)
  let name = "Function"
  let base = ""
  let open = "{"
  let array = list ? value : undefined
  const views = tag === OBJECT ? value[4] & 63488 : 0
  if (views === 2048) {
    open = "Object [AsyncGenerator] {"
    if (places[1] === 0) return concat(open, "}")
  } else if (views) {
    name = constructor_name(value)
    const view = value[1][1]
    if (views === 4096) {
      array = new_list()
      for (let i = 0; i < view[2]; i++) append(array, view_get(view, i))
      open = join4(name, "(", integer_text(view[2]), join4(")", shown_tag(value, name), " [", ""))
      if (view[2] === 0 && places[1] === 0) return concat(open, "]")
    } else open = join4(name, shown_tag(value, name), " {", "")
  } else if (list) {
    name = "Array"
    open = "["
    if (value[1] === 0 && places[1] === 0) return "[]"
  } else if (tag === MAP) {
    name = value[1] === undefined ? "Set" : "Map"
    open = join4(name, "(", integer_text(value[3]), ") {")
    if (value[3] === 0) return concat(open, "}")
  } else if (callable) {
    base = function_shown(value)
    if (places[1] === 0) return base
  } else if (tag === OBJECT && value[4] & 16) {
    name = constructor_name(value)
    base = to_text(call0(get(value, $key("toString")), value))
    if (!text_equal(name, "RegExp")) base = join4(name, " ", base, "")
    if (places[1] === 0) return base
  } else if (tag === OBJECT && value[4] & 128) {
    name = constructor_name(value)
    const wrong = same_value(call0(get(value, $key("getTime")), value), NAN)
    base = to_text(call0(get(value, wrong ? $key("toString") : $key("toISOString")), value))
    if (!text_equal(name, "Date")) base = join4(name, " ", base, "")
    if (places[1] === 0) return base
  } else if (tag === OBJECT && is_error(value)) {
    name = constructor_name(value)
    base = error_shown(c, value, concat(name, shown_tag(value, name)), places)
    if (places[1] === 0) return base
  } else if (tag === OBJECT) {
    name = constructor_name(value)
    const tagged = shown_tag(value, name)
    if (!text_equal(name, "Object") || tagged.length > 0) open = join4(name, tagged, " {", "")
    if (places[1] === 0) return concat(open, "}")
  } else if (tag === PROMISE) {
    name = "Promise"
    open = "Promise {"
  } else if (value[0] === 8) {
    name = "Object [Generator]"
    open = "Object [Generator] {"
    if (places[1] === 0) return "Object [Generator] {}"
  } else unsupported("console-object: console.log of an iterator")
  if (level > c[4]) return unit_at(name, 0) === 91 ? name : join4("[", name, "]", "")
  append(c[2], value)
  c[1] = level + 1
  const parts = new_list()
  if (array !== undefined) show_elements(c, array, level + 1, parts)
  if (views === 32768) append(parts, "<items unknown>")
  if (views === 8192) {
    append(parts, concat("[Uint8Contents]: ", view_shown(value[1][1], 0, value[1][1].length)))
    append(parts, concat("[byteLength]: ", integer_text(value[1][1].length)))
  }
  if (views === 16384) {
    append(parts, concat("[byteLength]: ", integer_text(value[1][1][2])))
    append(parts, concat("[byteOffset]: ", integer_text(value[1][1][1])))
    append(parts, concat("[buffer]: ", value_shown(c, value[1][1][4], level + 1)))
  }
  if (tag === MAP) show_entries(c, value, level + 1, parts)
  if (tag === PROMISE) append(parts, value[0] === 0 ? "<pending>"
    : value[0] === 1 ? shown(c, value[1], level + 1) : concat("<rejected> ", shown(c, value[1], level + 1)))
  for (let i = 0; i < places[1]; i++) {
    const at = places[0][i]
    append(parts, property_shown(c, properties[1][at], properties[1][at + 1], level + 1))
  }
  const place = place_in(c[3], value)
  if (place >= 0) {
    const mark = join4("<ref *", integer_text(place + 1), ">", "")
    base = base.length === 0 ? mark : join4(mark, " ", base, "")
  }
  c[2][1] = c[2][1] - 1
  c[2][0][c[2][1]] = HOLE
  if (base.length > 0) open = join4(base, " ", open, "")
  return joined_parts(c, parts, base, open, array, level + 1)
}

function error_shown(c, value, name, places) {
  // An error without its properties. Those that its text contains are taken out of the list.
  const stack = get(value, $key("stack"))
  if (!$is_text(stack) && truthy(stack)) unsupported("console-object: console.log of an error whose stack is no string")
  const header = $is_text(stack) && stack.length > 0 ? stack : error_text(value)
  const message = get(value, $key("message"))
  const given = get(value, $key("name"))
  const all = places[1]
  places[1] = 0
  for (let i = 0; i < all; i++) {
    const at = places[0][i]
    const key = value[1][at]
    if (i >= places[1]) places[0][i] = HOLE
    if (key === $key("stack") || key === $key("message") && is_inside(header, message) ||
      key === $key("name") && is_inside(header, given)) continue
    places[0][places[1]] = at
    places[1] = places[1] + 1
  }
  show_hidden(value, $key("cause"), places)
  const errors = own_entry(value, $key("errors"))
  if ($is(errors, PROPERTY)) if ($is(errors[0], ARRAY)) show_hidden(value, $key("errors"), places)
  const kind = is_nothing(given) ? "Error" : given
  if (!$is_text(kind)) unsupported("console-object: console.log of an error whose name is no string")
  let text = header
  const size = kind.length
  if (is_error_name(kind) && text_equal_at(header, 0, kind, size))
    if (header.length === size || unit_at(header, size / 2) === 58 || unit_at(header, size / 2) === 10) {
      const rest = slice_text(header, size / 2, header.length / 2)
      if (text_find(name, kind, 0) >= 0) text = concat(name, rest)
      else text = join4(name, " [", kind, concat("]", rest))
    }
  const found = $is_text(message) && message.length > 0 ? text_find(text, message, 0) : -1
  if (text_find(text, "\n    at", found > 0 ? found + message.length / 2 : 0) < 0) text = join4("[", text, "]", "")
  return c[0] === 0 ? text : text_replace_all(text, "\n", concat("\n", text_repeat(" ", c[0])))
}

function is_inside(text, part) {
  return $is_text(part) ? text_find(text, part, 0) >= 0 : 1
}

function is_error_name(name) {
  return name.length < 10 ? 0 : text_equal_at(name, name.length - 10, "Error", 10)
}

function show_hidden(value, key, places) {
  const at = find(value[1], value[2] * 2, key) - 1
  if (at < 0) return undefined
  for (let i = 0; i < places[1]; i++) if (places[0][i] === at) return undefined
  append(places, at)
  return undefined
}

function shown_places(object) {
  // Where the slots have the properties to show, the names before the symbols.
  const found = new_list()
  if (object === undefined) return found
  for (let kind = 0; kind < 2; kind++) for (let i = 0; i < object[2]; i++) {
    const key = object[1][i * 2]
    if (kind === 0 ? is_name(key) : is_symbol(key)) if (enumerable(object, object[1][i * 2 + 1])) append(found, i * 2)
  }
  return found
}

function shown_tag(value, name) {
  // What `Symbol.toStringTag` adds to the name of the constructor.
  if (!$mentions(4)) return ""
  const text = get(value, $symbol(4))
  if (!$is_text(text) || $is(value, OBJECT) && value[4] & 65536) return ""
  if (text.length === 0 || text_equal(text, name) || shows(value, $symbol(4))) return ""
  return join4(" [", text, "]", "")
}

function constructor_name(value) {
  let holder = value
  let found = undefined
  while ($is(holder, OBJECT)) {
    if (constructor_key !== MISSING) {
      const made = own_constructor(holder)
      if (made !== undefined) {
        if (found === undefined && name_shown(made).length > 0) found = name_shown(made)
        holder = holder[0]
        continue
      }
    }
    const info = own_entry(holder, NAME)
    if (found === undefined && !$identical(holder, value) && info !== MISSING)
      if (name_of_class(info).length > 0) found = name_of_class(info)
    holder = holder[0]
  }
  if (found !== undefined) return found
  if (holder === OBJECT_PROTOTYPE) return "Object"
  if (value[0] !== null) unsupported("console-object: console.log of an object whose prototype has no constructor")
  return value[4] & 65536 ? "[Module: null prototype]" : "[Object: null prototype]"
}

function own_constructor(holder) {
  // The function that an object names as its constructor, unless it is the class that made it.
  const entry = own_entry(holder, constructor_key)
  if (entry === MISSING) return undefined
  if ($is(entry, PROPERTY)) if ($is(entry[0], CLASS)) if ($identical(entry[0][4], holder)) return undefined
  const value = $is(entry, PROPERTY) ? entry[0] : entry
  if ($is(value, FUNCTION) && !($is(entry, PROPERTY) && entry[2] & 2)) return value
  unsupported("console-object: console.log of an object with its own property 'constructor'")
}

function function_shown(value) {
  const name = name_shown(value)
  if ($is(value, FUNCTION)) {
    const kind = $is_integer(value[2]) ? function_kind(name_index(value[2])) : "Function"
    return name.length === 0 ? join4("[", kind, " (anonymous)]", "") : join4("[", kind, ": ", concat(name, "]"))
  }
  const own = name.length === 0 ? "(anonymous)" : name
  if (value[3] !== undefined) if (value[3][4] & 2560) unsupported("console-object: console.log of a class of errors")
  const above = value[5] === undefined ? "" : name_shown(value[5])
  return join4("[class ", own, above.length === 0 ? "" : concat(" extends ", above), "]")
}

function name_shown(value) {
  const name = function_get(value, $key("name"), value)
  if (!$is_text(name)) unsupported("console-object: console.log of a function whose name is no string")
  return name
}

function show_elements(c, array, level, parts) {
  const count = array[1]
  let i = 0
  while (i < count && parts[1] < 100) {
    if (array[0][i] === HOLE) {
      const start = i
      while (has_hole(array, i)) i = i + 1
      append(parts, join4("<", integer_text(i - start), " empty item", i - start > 1 ? "s>" : ">"))
    } else {
      append(parts, value_shown(c, array[0][i], level))
      i = i + 1
    }
  }
  show_more(parts, count - i)
  return undefined
}

function has_hole(array, i) {
  if (!$below(i, array[1])) return 0
  return array[0][i] === HOLE
}

function show_more(parts, count) {
  if (count > 0) append(parts, join4("... ", integer_text(count), " more item", count > 1 ? "s" : ""))
  return undefined
}

function show_entries(c, map, level, parts) {
  for (let i = 0; i < map[2] && parts[1] < 100; i++) if (map[0][i] !== HOLE) {
    const key = value_shown(c, map[0][i], level)
    append(parts, map[1] === undefined ? key : join4(key, " => ", value_shown(c, map[1][i], level), ""))
  }
  show_more(parts, map[3] - parts[1])
  return undefined
}

function value_shown(c, value, level) {
  c[0] = c[0] + 2
  const text = shown(c, value, level)
  c[0] = c[0] - 2
  return text
}

function property_shown(c, key, entry, level) {
  let name = property_name(key)
  let value = entry
  if ($is(entry, PROPERTY)) {
    if (entry[2] & 1 && !is_symbol(key)) name = join4("[", name, "]", "")
    value = entry[2] & 16 ? property_get(entry, undefined) : entry[0]
    if ((entry[2] & 18) === 2)
      return concat(name, value === undefined ? ": [Setter]" : entry[1] === undefined ? ": [Getter]" :
        ": [Getter/Setter]")
  }
  const text = value_shown(c, value, level)
  return join4(name, ": ", text, "")
}

function property_name(key) {
  if (is_symbol(key)) return join4("[", symbol_name(key), "]", "")
  const name = key_name(key)
  if (text_equal(name, "__proto__")) return "['__proto__']"
  return is_plain_name(name) ? name : quoted(name)
}

function is_plain_name(text) {
  const count = text.length / 2
  for (let i = 0; i < count; i++) {
    const unit = unit_at(text, i)
    const letter = unit >= 97 && unit <= 122 || unit >= 65 && unit <= 90 || unit === 95
    if (!letter && (i === 0 || unit < 48 || unit > 57)) return 0
  }
  return count > 0
}

function text_shown(c, value) {
  let text = value
  let rest = ""
  const count = value.length / 2
  if (count > 10000) {
    text = slice_text(value, 0, 10000)
    rest = join4("... ", integer_text(count - 10000), " more character", count > 10001 ? "s" : "")
  }
  const size = text.length / 2
  if (size <= 16 || size <= 76 - c[0]) return concat(quoted(text), rest)
  // Each line of a long string stands on a line of its own.
  const lines = new_list()
  let start = 0
  for (let i = 0; i < size; i++) if (unit_at(text, i) === 10 && i + 1 < size) {
    append(lines, quoted(slice_text(text, start, i + 1)))
    start = i + 1
  }
  append(lines, quoted(slice_text(text, start, size)))
  return concat(array_join(lines, concat(" +\n", text_repeat(" ", c[0] + 2))), rest)
}

function quoted(text) {
  const count = text.length / 2
  let quote = 39
  if (text_find(text, "'", 0) >= 0) {
    if (text_find(text, '"', 0) < 0) quote = 34
    else if (text_find(text, "`", 0) < 0 && text_find(text, "${", 0) < 0) quote = 96
  }
  const parts = new_list()
  append(parts, unit_text(quote))
  let start = 0
  for (let i = 0; i < count; i++) {
    const unit = unit_at(text, i)
    if (is_high(unit) && i + 1 < count && is_low(unit_at(text, i + 1 < count ? i + 1 : i))) i = i + 1
    else if (unit < 32 || unit === 92 || unit === quote || unit > 126 && unit < 160 || is_high(unit) || is_low(unit)) {
      append(parts, slice_text(text, start, i))
      append(parts, escaped(unit))
      start = i + 1
    }
  }
  append(parts, slice_text(text, start, count))
  append(parts, unit_text(quote))
  return array_join(parts, "")
}

function escaped(unit) {
  if (unit === 8) return "\\b"
  if (unit === 9) return "\\t"
  if (unit === 10) return "\\n"
  if (unit === 12) return "\\f"
  if (unit === 13) return "\\r"
  if (unit === 92 || unit === 34 || unit === 39 || unit === 96) return concat("\\", unit_text(unit))
  if (unit < 256) return join4("\\x", hexadecimal(unit / 16, 65), hexadecimal(unit % 16, 65), "")
  return four_digits(unit)
}

function four_digits(unit) {
  const first = concat(hexadecimal(unit / 4096, 97), hexadecimal(unit / 256 % 16, 97))
  return join4("\\u", first, hexadecimal(unit / 16 % 16, 97), hexadecimal(unit % 16, 97))
}

function hexadecimal(digit, letter) {
  return unit_text(digit < 10 ? digit + 48 : digit - 10 + letter)
}

function width(text) {
  // The columns that the text takes in a terminal.
  return $units_columns(text)
}

function joined_parts(c, parts, base, open, array, level) {
  const count = parts[1]
  const list = array !== undefined && count > 6 ? table_of(c, parts, array) : parts
  if (c[1] - level < 3 && list[1] === count) {
    // `base` counts with the space behind it, as one column less than Node.js adds.
    let size = count + count + c[0] + open.length / 2 + 10 - (base.length > 0)
    for (let i = 0; i < count; i++) size = size + list[0][i].length / 2
    if (size <= 80 && text_find(base, "\n", 0) < 0) {
      const line = array_join(list, ", ")
      if (text_find(line, "\n", 0) < 0) return concat(join4(open, " ", line, " "), array === undefined ? "}" : "]")
    }
  }
  const between = concat("\n", text_repeat(" ", c[0]))
  const inner = concat(between, "  ")
  return concat(join4(open, inner, array_join(list, concat(",", inner)), between), array === undefined ? "}" : "]")
}

function table_of(c, parts, array) {
  // Node.js counts the last part as the mark for further elements if there are more than 100.
  const count = parts[1] > 100 ? parts[1] - 1 : parts[1]
  const widths = $new_array(count, 0)
  let total = 0
  let longest = 0
  for (let i = 0; i < count; i++) {
    const size = width(parts[0][i])
    widths[i] = size
    total = total + size + 2
    if (size > longest) longest = size
  }
  const most = longest + 2
  if (most * 3 + c[0] >= 80 || total <= 5 * most && longest > 6) return parts
  const columns = table_columns(c[0], count, most, divide(total, parts[1]))
  if (columns <= 1) return parts
  const sizes = $new_array(columns, 0)
  for (let i = 0; i < count; i++) if (widths[i] + 2 > sizes[i % columns]) sizes[i % columns] = widths[i] + 2
  let numbers = 1
  for (let i = 0; i < parts[1]; i++) {
    const value = element(array, i)
    if (!$is_integer(value) && !$is_float(value)) numbers = 0
  }
  const found = new_list()
  for (let start = 0; start < count; start = start + columns) {
    const end = start + columns < count ? start + columns : count
    let line = ""
    for (let i = start; i < end; i++) {
      const last = i === end - 1
      const text = last ? parts[0][i] : concat(parts[0][i], ", ")
      const gap = text_repeat(" ", sizes[i - start] - widths[i] - 2)
      line = numbers ? join4(line, gap, text, "") : join4(line, text, last ? "" : gap, "")
    }
    append(found, line)
  }
  if (count < parts[1]) append(found, parts[0][count])
  return found
}

function table_columns(indentation, count, most, average) {
  const bias = math_sqrt(undefined, subtract(most, average))
  let size = subtract(most - 3, bias)
  if (less(size, 1)) size = 1
  const ideal = math_round(undefined, divide(math_sqrt(undefined, multiply(multiply($float(2.5), size), count)), size))
  const room = (80 - indentation) / most
  const limit = room < 12 ? room : 12
  return less(ideal, limit) ? ideal : limit
}
'''
