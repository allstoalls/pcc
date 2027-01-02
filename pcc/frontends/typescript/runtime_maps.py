"""Routines of the runtime: maps and sets.

    MAP  keys, values or undefined for a set, entries in use, size, index, flags, record

The entries stay in order of insertion. A deleted one becomes a HOLE until the
map grows and moves the others together. The removed places go into a record
that points to the next one, so an iterator that is under way finds where it
stands.
"""

SOURCE = r'''
function identity(value) {
  // A number for the place of an object in an index. Functions share one.
  const tag = $tag_of(value)
  const at = tag === OBJECT ? 4 : tag === ARRAY ? 3 : tag === MAP ? 5 : 0
  if (at === 0) return 1
  // The flags of the object are in the lowest 16 bits.
  if (value[at] < 65536) {
    const counter = identity_counter
    counter[0] = counter[0] + 1
    value[at] = value[at] + counter[0] * 65536
  }
  return value[at] >> 16
}

function hash_of(value) {
  if ($is_integer(value)) return value * 40503 & 1073741823
  if ($is_text(value)) return text_hash(value) * 40503 & 1073741823
  if ($is_float(value) || !is_object(value)) return 5
  return identity(value) * 40503 & 1073741823
}

function new_map(values) {
  const map = $make(MAP, $new_array(4, HOLE), $new_array(4, undefined), 0, 0, $new_array(8, 0), 0,
    [undefined, undefined])
  fill_map(map, argument(values, 0))
  return map
}

function fill_map(map, source) {
  if (source === undefined || source === null) return undefined
  const items = iterate(source, undefined)
  let i = 0
  while (has_more(items, i)) {
    const item = next_item(items, i)
    if (map[1] === undefined) map_put(map, item, item)
    else {
      if (!is_object(item)) type_error(join4("Iterator value ", to_text(item), " is not an entry object", ""))
      map_put(map, get(item, 0), get(item, 1))
    }
    i = i + 1
  }
  return undefined
}

function new_set(values) {
  const set = $make(MAP, $new_array(4, HOLE), undefined, 0, 0, $new_array(8, 0), 0, [undefined, undefined])
  fill_map(set, argument(values, 0))
  return set
}

function map_find(map, key) {
  // The place of a key, or -1. The index holds places counted from 1, and 0 at the end of a chain.
  const index = map[4]
  const mask = index.length - 1
  let at = hash_of(key) >> 4 & mask
  while (index[at] !== 0) {
    const place = index[at] - 1
    if (map[0][place] !== HOLE) if (same_value_zero(map[0][place], key)) return place
    at = at + 1 & mask
  }
  return -1
}

function map_note(index, key, place) {
  const mask = index.length - 1
  let at = hash_of(key) >> 4 & mask
  while (index[at] !== 0) at = at + 1 & mask
  index[at] = place + 1
}

function map_put(map, key, value) {
  const place = map_find(map, key)
  if (place >= 0) {
    if (map[1] !== undefined) map[1][place] = value
    return undefined
  }
  if (map[2] === map[0].length) map_rebuild(map)
  const at = map[2]
  // A map has no negative zero.
  map[0][at] = zero(key) ? 0 : key
  if (map[1] !== undefined) map[1][at] = value
  map[2] = at + 1
  map[3] = map[3] + 1
  map_note(map[4], key, at)
  return undefined
}

function map_rebuild(map) {
  // Move the entries together, and make room if few were deleted.
  const count = map[2]
  const kept = map[3]
  const capacity = kept * 2 > count ? count * 2 : count
  const keys = $new_array(capacity, HOLE)
  const values = map[1] === undefined ? undefined : $new_array(capacity, undefined)
  const index = $new_array(capacity * 2, 0)
  const removed = $new_array(count - kept, 0)
  let at = 0
  for (let i = 0; i < count; i++) {
    const key = map[0][i]
    if (key === HOLE) removed[i - at] = i
    else {
      keys[at] = key
      if (values !== undefined) values[at] = map[1][i]
      map_note(index, key, at)
      at = at + 1
    }
  }
  map[0] = keys
  map[1] = values
  map[2] = kept
  map[4] = index
  if (count > kept) map_record(map, removed)
}

function map_record(map, removed) {
  const next = [undefined, undefined]
  map[6][0] = removed
  map[6][1] = next
  map[6] = next
}

function need_map(value, is_set, method) {
  if ($is(value, MAP)) if ((value[1] === undefined) === is_set) return undefined
  type_error(concat(join4("Method ", is_set ? "Set" : "Map", ".prototype.", method),
    concat(" called on incompatible receiver ", is_object(value) ? outline(value) : to_text(value))))
}

function map_get(self, key) {
  need_map(self, 0, "get")
  const place = map_find(self, key)
  return place < 0 ? undefined : self[1][place]
}

function map_set(self, key, value) {
  need_map(self, 0, "set")
  map_put(self, key, value)
  return self
}

function set_add(self, key) {
  need_map(self, 1, "add")
  map_put(self, key, key)
  return self
}

function map_has(self, key) {
  if (!$is(self, MAP)) need_map(self, 0, "has")
  return map_find(self, key) < 0 ? false : true
}

function map_delete(self, key) {
  if (!$is(self, MAP)) need_map(self, 0, "delete")
  const place = map_find(self, key)
  if (place < 0) return false
  self[0][place] = HOLE
  if (self[1] !== undefined) self[1][place] = undefined
  self[3] = self[3] - 1
  return true
}

function map_clear(self) {
  if (!$is(self, MAP)) need_map(self, 0, "clear")
  const count = self[2]
  const removed = $new_array(count, 0)
  for (let i = 0; i < count; i++) removed[i] = i
  self[0] = $new_array(4, HOLE)
  if (self[1] !== undefined) self[1] = $new_array(4, undefined)
  self[2] = 0
  self[3] = 0
  self[4] = $new_array(8, 0)
  map_record(self, removed)
  return undefined
}

function map_for_each(self, f, receiver) {
  if (!$is(self, MAP)) need_map(self, 0, "forEach")
  need_function(f)
  const iterator = map_iterator(self, 5)
  while (advance(iterator)) call3(f, receiver, iterator[3][0][1], iterator[3][0][0], self)
  return undefined
}

function map_keys(self) {
  if (!$is(self, MAP)) need_map(self, 0, "keys")
  return map_iterator(self, 3)
}

function map_values(self) {
  if (!$is(self, MAP)) need_map(self, 0, "values")
  return map_iterator(self, 4)
}

function map_entries(self) {
  if (!$is(self, MAP)) need_map(self, 0, "entries")
  return map_iterator(self, 5)
}

function map_get_property(value, key) {
  if (key === $key("size")) return value[3]
  return value[1] === undefined ? set_member(key) : map_member(key)
}
'''
