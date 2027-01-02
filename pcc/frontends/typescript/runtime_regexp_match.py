'''Matching a compiled regular expression against a text, one code unit at a time, without recursion.

`runtime_regexp.py` compiles a pattern to an array of integers. An instruction
is its number and then its operands:

 1 CHARACTER c           2 CHARACTER_BACK c
 3 SET table             4 SET_BACK table
 5 SET_LOOP table min max lazy
 6 SPLIT first second    7 JUMP target
 8 SAVE slot             9 BACK_REFERENCE slot, then 1 to read backwards, then 1 to ignore the case
10 START multiline      11 END multiline      12 WORD_EDGE table negated
13 LOOK negated next    14 MATCH
15 LOOP_START slot      16 LOOP slot min max lazy exit
17 LOOP_TURN slot first last                  18 LOOP_NEXT slot min loop

The slots hold where each group starts and ends, and after them, for each loop,
the number of its turns and where the last turn began. Every change of a slot
leaves the old value on the stack, so a failure takes all of them back.
A table is four masks for ASCII, whether the set is negated, whether it ignores
the case, the number of bounds that follow, and the bounds of its ranges.
'''

SOURCE = '''
function regexp_find(code, text, start, sticky, count, unicode) {
  // The slots of the first match from a place on as an array, or null.
  const program = code[0]
  const size = text.length / 2
  const slots = $new_array(count, -1)
  const stack = new_list()
  let at = start
  if (unicode) if (at > 0 && at < size) if (unit_at(text, at) >> 10 === 55 && unit_at(text, at - 1) >> 10 === 54)
    at = at - 1
  while (at <= size) {
    if (program[0] === 1 && !sticky) {
      const wanted = program[1]
      if (wanted < 65536) while (at < size) {
        if (unit_at(text, at) === wanted) break
        at = at + 1
      }
    }
    const end = regexp_run(program, text, size, at, 0, slots, stack, unicode)
    if (end >= 0) {
      slots[0] = at
      slots[1] = end
      return array_of(slots)
    }
    if (sticky || program[0] === 10 && !program[1]) return null
    at = at + 1
    if (unicode) if (at < size) if (unit_at(text, at) >> 10 === 55 && unit_at(text, at - 1) >> 10 === 54) at = at + 1
  }
  return null
}

function regexp_run(program, text, size, start, entry, slots, stack, unicode) {
  // Where the match that starts at a place ends, or -1.
  const base = stack[1]
  let pc = entry
  let i = start
  while (1) {
    const op = program[pc]
    if (op === 1) {
      if (i < size) {
        const c = unicode ? point_from(text, i, size) : unit_at(text, i)
        if (c === program[pc + 1]) {
          i = i + (c > 65535 ? 2 : 1)
          pc = pc + 2
          continue
        }
      }
    } else if (op === 3) {
      if (i < size) {
        const c = unicode ? point_from(text, i, size) : unit_at(text, i)
        if (in_table(program, program[pc + 1], c)) {
          i = i + (c > 65535 ? 2 : 1)
          pc = pc + 2
          continue
        }
      }
    } else if (op === 5) {
      const table = program[pc + 1]
      const least = program[pc + 2]
      const most = program[pc + 4] ? least : program[pc + 3]
      let turns = 0
      let low = i
      while (i < size && turns < most) {
        const c = unicode ? point_from(text, i, size) : unit_at(text, i)
        if (!in_table(program, table, c)) break
        i = i + (c > 65535 ? 2 : 1)
        turns = turns + 1
        if (turns === least) low = i
      }
      if (turns >= least) {
        if (program[pc + 4]) {
          if (program[pc + 3] > least) keep(stack, 3, pc, i, program[pc + 3] - least)
        } else if (i > low) keep(stack, 2, pc + 5, low, i)
        pc = pc + 5
        continue
      }
    } else if (op === 6) {
      keep(stack, 1, program[pc + 2], i, 0)
      pc = program[pc + 1]
      continue
    } else if (op === 7) {
      pc = program[pc + 1]
      continue
    } else if (op === 8) {
      change(stack, slots, program[pc + 1], i)
      pc = pc + 2
      continue
    } else if (op === 14) {
      return i
    } else if (op === 16) {
      const turns = slots[program[pc + 1]]
      if (turns < program[pc + 2]) pc = pc + 6
      else if (turns >= program[pc + 3]) pc = program[pc + 5]
      else if (program[pc + 4]) {
        keep(stack, 1, pc + 6, i, 0)
        pc = program[pc + 5]
      } else {
        keep(stack, 1, program[pc + 5], i, 0)
        pc = pc + 6
      }
      continue
    } else if (op === 17) {
      change(stack, slots, program[pc + 1] + 1, i)
      for (let k = program[pc + 2]; k < program[pc + 3]; k++) if (slots[k] >= 0) change(stack, slots, k, -1)
      pc = pc + 4
      continue
    } else if (op === 18) {
      const slot = program[pc + 1]
      const turns = slots[slot]
      if (!(slots[slot + 1] === i && turns >= program[pc + 2])) {
        change(stack, slots, slot, turns + 1)
        pc = program[pc + 3]
        continue
      }
    } else if (op === 15) {
      change(stack, slots, program[pc + 1], 0)
      change(stack, slots, program[pc + 1] + 1, -1)
      pc = pc + 2
      continue
    } else if (op === 10) {
      if (i === 0 || program[pc + 1] && ends_line(text, i - 1)) {
        pc = pc + 2
        continue
      }
    } else if (op === 11) {
      if (i === size || program[pc + 1] && ends_line(text, i)) {
        pc = pc + 2
        continue
      }
    } else if (op === 12) {
      const before = i > 0 ? in_table(program, program[pc + 1], unit_at(text, i - 1)) : 0
      const after = i < size ? in_table(program, program[pc + 1], unit_at(text, i)) : 0
      if ((before === after) === (program[pc + 2] === 1)) {
        pc = pc + 3
        continue
      }
    } else if (op === 9) {
      const end = regexp_same(program, pc, text, size, slots, i)
      if (end >= 0) {
        i = end
        pc = pc + 4
        continue
      }
    } else if (op === 13) {
      const old = $new_array(slots.length, -1)
      for (let k = 0; k < slots.length; k++) old[k] = slots[k]
      const height = stack[1]
      const found = regexp_run(program, text, size, i, pc + 3, slots, stack, unicode)
      if (found >= 0) {
        shorten(stack, height)
        for (let k = 0; k < slots.length; k++) if (old[k] !== slots[k]) {
          if (program[pc + 1]) slots[k] = old[k]
          else keep(stack, 0, k, old[k], 0)
        }
      }
      if (found >= 0 !== (program[pc + 1] === 1)) {
        pc = program[pc + 2]
        continue
      }
    } else if (i > 0) {
      const c = unicode ? point_before(text, i) : unit_at(text, i - 1)
      if (op === 2 ? c === program[pc + 1] : in_table(program, program[pc + 1], c)) {
        i = i - (c > 65535 ? 2 : 1)
        pc = pc + 2
        continue
      }
    }
    // Go back to the last choice.
    while (1) {
      const top = stack[1] - 4
      if (top < base) return -1
      const rows = stack[0]
      const kind = rows[top]
      if (kind === 0) {
        slots[rows[top + 1]] = rows[top + 2]
        shorten(stack, top)
        continue
      }
      pc = rows[top + 1]
      if (kind === 1) {
        i = rows[top + 2]
        shorten(stack, top)
        break
      }
      if (kind === 2) {
        i = back_to(program, pc, text, rows[top + 2], rows[top + 3], unicode)
        if (i > rows[top + 2]) rows[top + 3] = i
        else shorten(stack, top)
        if (i >= 0) break
        continue
      }
      i = rows[top + 2]
      const c = i >= size ? -1 : unicode ? point_from(text, i, size) : unit_at(text, i)
      const more = c < 0 ? 0 : in_table(program, program[pc + 1], c)
      if (!more || rows[top + 3] === 1) shorten(stack, top)
      if (more) {
        i = i + (c > 65535 ? 2 : 1)
        if (rows[top + 3] > 1) {
          rows[top + 2] = i
          rows[top + 3] = rows[top + 3] - 1
        }
        pc = pc + 5
        break
      }
    }
  }
}

function back_to(program, pc, text, low, from, unicode) {
  // The next place to try after a loop over a set that can give characters back, or -1.
  let i = from
  while (i > low) {
    i = i - 1
    if (unicode) if (i > low) if (unit_at(text, i) >> 10 === 55 && unit_at(text, i - 1) >> 10 === 54) i = i - 1
    if (program[pc] !== 1 || program[pc + 1] > 65535) return i
    if (i * 2 < text.length) if (unit_at(text, i) === program[pc + 1]) return i
  }
  return -1
}

function regexp_same(program, pc, text, size, slots, i) {
  // Where a back reference ends, or -1. A group without a match is empty.
  const start = slots[program[pc + 1]]
  const end = slots[program[pc + 1] + 1]
  if (start < 0 || end < 0) return i
  const count = end - start
  const from = program[pc + 2] ? i - count : i
  if (from < 0 || from + count > size) return -1
  for (let k = 0; k < count; k++) {
    const a = unit_at(text, start + k)
    const b = unit_at(text, from + k)
    if (a !== b) {
      if (!program[pc + 3]) return -1
      if (a > 127 && b > 127) if (has_case(a) || has_case(b)) unknown_case()
      if (a > 127 || b > 127 || lower_unit(a) !== lower_unit(b)) return -1
    }
  }
  return program[pc + 2] ? from : from + count
}

function lower_unit(c) {
  return c >= 65 && c <= 90 ? c + 32 : c
}

function in_table(program, table, c) {
  if (c < 128) return program[table + (c >> 5)] >> (c & 31) & 1
  const end = table + 7 + program[table + 6]
  for (let k = table + 7; k < end; k = k + 2) if (c <= program[k + 1]) {
    if (c >= program[k]) return 1 - program[table + 4]
    break
  }
  if (program[table + 5]) if (has_case(c)) unknown_case()
  return program[table + 4]
}

function has_case(c) {
  // Whether the other case of a character beyond ASCII can exist.
  return c < 1424 ? c > 180 : c < 42560 ? c > 4255 && c < 7360 || c > 7544 && c < 8586 || c > 9397 && c < 9450 ||
    c > 11263 && c < 11566 : c < 43968 || c > 65312 && c < 65371 || c > 66559 && c < 125252
}

function unknown_case() {
  unsupported("letter-case: the other case of a letter beyond ASCII in a regular expression")
}

function ends_line(text, i) {
  const c = unit_at(text, i)
  return c === 10 || c === 13 || c === 8232 || c === 8233
}

function point_from(text, i, size) {
  const c = unit_at(text, i)
  if (c >> 10 !== 54 || i + 1 >= size) return c
  const low = unit_at(text, i + 1)
  return low >> 10 === 55 ? (c - 55296) * 1024 + low - 56320 + 65536 : c
}

function point_before(text, i) {
  const c = unit_at(text, i - 1)
  if (c >> 10 !== 55 || i < 2) return c
  const high = unit_at(text, i - 2)
  return high >> 10 === 54 ? (high - 55296) * 1024 + c - 56320 + 65536 : c
}

function change(stack, slots, slot, value) {
  keep(stack, 0, slot, slots[slot], 0)
  slots[slot] = value
  return undefined
}

function keep(stack, kind, a, b, c) {
  append(stack, kind)
  append(stack, a)
  append(stack, b)
  return append(stack, c)
}

function shorten(stack, count) {
  stack[1] = count
  return undefined
}
'''
