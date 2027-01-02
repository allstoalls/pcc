"""Routines of the runtime: new arrays, and the values of whatever can be iterated.

    ITERATOR  kind, source, position, current value, record

The kinds are 0 to 2 for the values, places and entries of an array, 3 to 5 for
the keys, values and entries of a map or set, 6 for an object of the program,
7 for the names of properties and 8 for a generator. The source of a generator
is the function that goes on with it, or undefined at its end, and its position
is 0 before the start, 2 while it runs and otherwise 1.
"""

SOURCE = r'''
function array_of(elements) {
  return $make(ARRAY, elements, elements.length, undefined, 0)
}

function new_list() {
  return $make(ARRAY, $new_array(4, HOLE), 0, undefined, 0)
}

function array_like(value) {
  // The elements of an array, or those that a method of Array.prototype sees in another value.
  if ($is(value, ARRAY)) return value
  if (value === undefined || value === null) type_error("Cannot convert undefined or null to object")
  const found = new_list()
  const length = to_integer(get(value, $key("length")))
  const count = $is_integer(length) ? length : 0
  for (let i = 0; i < count; i++) append(found, own_property(value, i) === MISSING && get(value, i) === undefined
    ? HOLE : get(value, i))
  return found
}

function need_array(value) {
  if (value === undefined || value === null) type_error("Cannot convert undefined or null to object")
  if (!$is(value, ARRAY)) unsupported("builtin-receiver: a method of Array.prototype on a value that is no array")
  return undefined
}

function element(array, index) {
  return $below(index, array[1]) ? present(array[0][index]) : undefined
}

function has_element(array, index) {
  if (!$below(index, array[1])) return 0
  return array[0][index] !== HOLE
}

function array_rest(array, start) {
  const found = new_list()
  for (let i = start; i < array[1]; i++) append(found, element(array, i))
  return found
}

function rest_of(values, start) {
  const found = new_list()
  for (let i = start; i < values.length; i++) append(found, values[i])
  return found
}

function exact_elements(array) {
  const count = array[1]
  const found = $new_array(count, undefined)
  for (let i = 0; i < count; i++) found[i] = element(array, i)
  return found
}

function append_all(array, source, name) {
  const items = iterate(source, name)
  let i = 0
  while (has_more(items, i)) {
    append(array, next_item(items, i))
    i = i + 1
  }
  return undefined
}

function spread_all(array, source, name) {
  // The spread among the arguments of a call.
  if (is_nothing(source)) type_error(concat(name, " is not iterable (cannot read property undefined)"))
  if ($is(source, OBJECT) ? is_nothing(get(source, $symbol(0))) : $tag_of(source) === 0 || $is(source, FUNCTION))
    type_error("Spread syntax requires ...iterable[Symbol.iterator] to be a function")
  return append_all(array, source, name)
}

function is_nothing(value) {
  return value === undefined || value === null
}

function to_array(source, name) {
  // An array as it is, or a new one with the elements of another source.
  if ($is(source, ARRAY)) return source
  const found = new_list()
  append_all(found, source, name)
  return found
}

function iterate(source, name) {
  // The name is that of the source in a message, or undefined.
  if ($is(source, ARRAY) || $is(source, ITERATOR)) return source
  if ($is_text(source)) return code_points(source)
  if ($is(source, MAP)) return map_iterator(source, source[1] === undefined ? 3 : 5)
  if ($is(source, OBJECT) || $proxies() && $is(source, PROXY)) {
    const method = get(source, $symbol(0))
    if ($is(method, FUNCTION)) {
      const iterator = call0(method, source)
      if ($is(iterator, ITERATOR) || $is(iterator, ARRAY)) return iterator
      if (!$is(iterator, OBJECT)) type_error("Result of the Symbol.iterator method is not an object")
      if (!$closes()) if (get(iterator, $key("return")) !== undefined)
        unsupported("iterator-return: an iterator with a method 'return'")
      return $make(ITERATOR, 6, iterator, get(iterator, $key("next")), undefined, undefined)
    }
  }
  if (name !== undefined) type_error(concat(name, " is not iterable"))
  type_error(concat(brief(source), " is not iterable (cannot read property Symbol(Symbol.iterator))"))
}

function has_more(source, index) {
  if ($is(source, ARRAY)) return index < source[1]
  return advance(source)
}

function next_item(source, index) {
  return $is(source, ARRAY) ? present(source[0][index]) : source[3]
}

function code_points(text) {
  const found = new_list()
  const count = text.length / 2
  let i = 0
  while (i < count) {
    let size = 1
    if (is_high(unit_at(text, i)) && i + 1 < count) if (is_low(unit_at(text, i + 1))) size = 2
    append(found, slice_text(text, i, i + size))
    i = i + size
  }
  return found
}

function advance(iterator) {
  // Move to the next value and give 0 at the end.
  const kind = iterator[0]
  const source = iterator[1]
  if (kind < 3) {
    if (source === undefined) return 0
    const at = iterator[2]
    const indexed = $is(source, ARRAY)
    const length = indexed ? source[1] : to_integer(get(source, $key("length")))
    if (at >= length) {
      iterator[1] = undefined
      return 0
    }
    iterator[2] = at + 1
    iterator[3] = indexed ? (kind === 1 ? at : kind === 0 ? element(source, at) : array_of([at, element(source, at)]))
                          : get(source, at)
    return 1
  }
  if (kind === 8) return generator_resume(iterator, undefined)
  if (kind === 6) {
    if (source === undefined) return 0
    // An iterator that fails is at its end, and a loop does not close it.
    iterator[1] = undefined
    const found = call0(iterator[2], source)
    if (!is_object(found)) type_error(join4("Iterator result ", to_text(found), " is not an object", ""))
    if (truthy(get(found, $key("done")))) return 0
    iterator[3] = get(found, $key("value"))
    iterator[1] = source
    return 1
  }
  if (source === undefined) return 0
  if (kind === 7) return advance_names(iterator, source)
  return advance_map(iterator, source, kind)
}

function advance_map(iterator, source, kind) {
  follow_records(iterator)
  let at = iterator[2]
  while (at < source[2]) {
    if (source[0][at] !== HOLE) break
    at = at + 1
  }
  if (at >= source[2]) {
    iterator[1] = undefined
    iterator[3] = undefined
    return 0
  }
  iterator[2] = at + 1
  const key = source[0][at]
  if (kind === 3) iterator[3] = key
  else {
    const value = source[1] === undefined ? key : source[1][at]
    iterator[3] = kind === 4 ? value : array_of([key, value])
  }
  return 1
}

function follow_records(iterator) {
  while (iterator[4][1] !== undefined) {
    const removed = iterator[4][0]
    const at = iterator[2]
    let before = 0
    for (let i = 0; i < removed.length; i++) if (removed[i] < at) before = before + 1
    iterator[2] = at - before
    iterator[4] = iterator[4][1]
  }
}

function map_iterator(map, kind) {
  return $make(ITERATOR, kind, map, 0, undefined, map[6])
}

function iterator_next(self) {
  if (!$is(self, ITERATOR)) type_error("next method called on incompatible receiver")
  const more = advance(self)
  const found = new_object(OBJECT_PROTOTYPE)
  define(found, $key("value"), more ? self[3] : undefined)
  define(found, $key("done"), more ? false : true)
  return found
}

function first_items(source, name, count) {
  // What a pattern with this many elements takes from a source, which it closes then.
  if ($is(source, ARRAY)) return source
  const items = iterate(source, name)
  if ($is(items, ARRAY)) return items
  const found = new_list()
  let i = 0
  while (i < count) {
    if (!advance(items)) return found
    append(found, items[3])
    i = i + 1
  }
  close_iterator(items)
  return found
}

function close_iterator(source) {
  // Nobody asks for the rest of the values.
  if (!$is(source, ITERATOR)) return undefined
  const iterator = source[1]
  if (iterator === undefined) return undefined
  if (source[0] === 8) {
    generator_resume(source, $make(RETURNED, undefined))
    source[3] = undefined
    return undefined
  }
  if (source[0] !== 6) return undefined
  source[1] = undefined
  const method = get(iterator, $key("return"))
  if (is_nothing(method)) return undefined
  const found = call0(method, iterator)
  if (!is_object(found)) type_error(concat(to_text(found), " is not an object"))
  return undefined
}

function new_generator(code) {
  return $make(ITERATOR, 8, code, 0, undefined, undefined)
}

function generator_resume(generator, sent) {
  // Go on to the next `yield` and give 1, or to the end and give 0.
  if (generator[2] === 2) type_error("Generator is already running")
  const code = generator[1]
  const begins = generator[2] === 0
  generator[1] = undefined
  generator[3] = undefined
  generator[2] = 1
  if (code === undefined || begins && ($is(sent, THROWN) || $is(sent, RETURNED))) {
    if ($is(sent, THROWN)) throw_value(sent[0])
    if ($is(sent, RETURNED)) generator[3] = sent[0]
    return 0
  }
  generator[2] = 2
  const step = $step(generator, code, sent)
  generator[2] = 1
  generator[3] = step[0]
  if ($is(step, FINISHED)) return 0
  generator[1] = step[1]
  return 1
}

function throw_value(value) {
  throw value
}

function generator_next(self, value) {
  return generator_result(self, value, "next")
}

function generator_return(self, value) {
  return generator_result(self, $make(RETURNED, value), "return")
}

function generator_throw(self, value) {
  return generator_result(self, $make(THROWN, value), "throw")
}

function generator_result(self, sent, name) {
  if (!$is(self, ITERATOR) || self[0] !== 8)
    type_error(join4(name, " method called on incompatible receiver ", brief(self), ""))
  const more = generator_resume(self, sent)
  const found = new_object(OBJECT_PROTOTYPE)
  define(found, $key("value"), self[3])
  define(found, $key("done"), more ? false : true)
  self[3] = undefined
  return found
}

function delegate(source, name) {
  // The iterator of a `yield*`.
  const found = iterate(source, name)
  return $is(found, ARRAY) ? array_values(found) : found
}

function delegated(source, sent) {
  // One step of a `yield*`: TUPLE with a value to pass on, CELL with the value of the whole expression, or
  // RETURNED with the value that ends the generator around it.
  const kind = source[0]
  const returns = $is(sent, RETURNED)
  if (kind === 8) {
    const more = generator_resume(source, sent)
    const value = source[3]
    source[3] = undefined
    return more ? $make(TUPLE, value) : returns ? $make(RETURNED, value) : $make(CELL, value)
  }
  if (returns || $is(sent, THROWN)) {
    const method = kind === 6 ? get(source[1], returns ? $key("return") : $key("throw")) : undefined
    if (is_nothing(method)) {
      if (returns) return sent
      close_iterator(source)
      type_error("The iterator does not provide a 'throw' method.")
    }
    return delegated_result(source, call1(method, source[1], sent[0]), returns)
  }
  if (kind === 6) return delegated_result(source, call1(source[2], source[1], sent), 0)
  return advance(source) ? $make(TUPLE, source[3]) : $make(CELL, undefined)
}

function delegated_result(source, found, returns) {
  if (!is_object(found)) type_error(join4("Iterator result ", to_text(found), " is not an object", ""))
  const done = truthy(get(found, $key("done")))
  const value = get(found, $key("value"))
  if (!done) return $make(TUPLE, value)
  return returns ? $make(RETURNED, value) : $make(CELL, value)
}

function iterator_self(self) {
  return self
}

function iterate_keys(source) {
  // The names that `for...in` visits, as strings. A prototype can add some.
  const found = new_list()
  if (!is_object(source)) return $is_text(source) ? object_keys(undefined, source) : found
  const own = object_keys(undefined, source)
  for (let i = 0; i < own[1]; i++) append(found, own[0][i])
  if ($is(source, OBJECT)) {
    let holder = source[0]
    while ($is(holder, OBJECT)) {
      for (let i = 0; i < holder[2]; i++) {
        const key = holder[1][i * 2]
        if (is_name(key) && enumerable(holder, holder[1][i * 2 + 1])) {
          const name = key_name(key)
          if (own_entry(source, key) === MISSING && !includes_text(found, name)) append(found, name)
        }
      }
      holder = holder[0]
    }
  }
  return $make(ITERATOR, 7, source, 0, undefined, found)
}

function advance_names(iterator, source) {
  // The next name that is still a property.
  const names = iterator[4]
  while (iterator[2] < names[1]) {
    const name = names[0][iterator[2]]
    iterator[2] = iterator[2] + 1
    if (has_property(source, key_of_text(name))) {
      iterator[3] = name
      return 1
    }
  }
  return 0
}

function includes_text(array, text) {
  for (let i = 0; i < array[1]; i++) if (text_equal(array[0][i], text)) return 1
  return 0
}

function is_array_object(value) {
  if ($proxies()) if ($is(value, PROXY)) return proxy_inherits(value, $prototype("Array"))
  return $is(value, ARRAY)
}

function is_function_object(value) {
  const tag = $tag_of(value)
  return tag === FUNCTION || tag === CLASS
}

function has_object_prototype(value) {
  // Whether a value is an instance of Object.
  if ($proxies()) if ($is(value, PROXY)) return proxy_inherits(value, $prototype("Object"))
  if (!is_object(value)) return 0
  let holder = value
  while ($is(holder, OBJECT)) holder = holder[0]
  return holder !== null
}

function is_map(value) {
  if ($proxies()) if ($is(value, PROXY)) return proxy_inherits(value, $prototype("Map"))
  if (!$is(value, MAP)) return 0
  return value[1] !== undefined
}

function is_set(value) {
  if ($proxies()) if ($is(value, PROXY)) return proxy_inherits(value, $prototype("Set"))
  if (!$is(value, MAP)) return 0
  return value[1] === undefined
}
'''
