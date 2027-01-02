"""The class `Date`, in TypeScript, and the routines that ask the system for the time and the time zone.

A date holds milliseconds since 1970 in UTC, or NaN. `civil` and `days_of` convert between days and dates of the
proleptic Gregorian calendar. The offset of the local time zone at an instant comes from the C library.

`parse` reads first the format of the specification and then, like V8, almost any other text: words, numbers with
colons as the time, up to three other numbers as the date, and an offset after a sign.
"""

SOURCE = r'''
function clock() {
  // Milliseconds since 1970.
  const place = $new_text(16)
  $c("clock_gettime", "i32,text", "i32", 0, place)
  const seconds = $text_get_u32(place, 4) * 4294967296 + $text_get_u32(place, 0)
  return seconds * 1000 + $text_get_u32(place, 8) / 1000000
}

function local_time(time) {
  // The `struct tm` of an instant: nine numbers of 32 bits, the offset to UTC in seconds, and the name of the zone.
  const seconds = math_floor(undefined, divide(time, 1000))
  const given = $new_text(8)
  $text_set_u32(given, 0, seconds & 4294967295)
  $text_set_u32(given, 4, seconds >> 32 & 4294967295)
  const found = $new_text(64)
  for (let i = 0; i < 64; i = i + 8) { $text_set_u32(found, i, 0); $text_set_u32(found, i + 4, 0) }
  $c("localtime_r", "text,text", "address", given, found)
  return found
}

function zone_offset(time) {
  return $text_get_i32(local_time(time), 40) * 1000
}

function zone_is_utc(time) {
  const found = local_time(time)
  if ($text_get_i32(found, 40) !== 0) return false
  const name = $text_get_u32(found, 52) * 4294967296 + $text_get_u32(found, 48)
  if ($memory_get_u8(name, 0) !== 85 || $memory_get_u8(name, 1) !== 84) return false
  return $memory_get_u8(name, 2) === 67 && $memory_get_u8(name, 3) === 0 ? true : false
}

function random_number() {
  // 53 bits of the generator `sfc32`, which the system seeds.
  const state = random_state
  if (state[3] === 0) {
    const seed = $new_text(16)
    $c("getentropy", "text,u64", "i32", seed, $wide_of_float($float(16)))
    for (let i = 0; i < 4; i++) state[i] = $text_get_u32(seed, i * 4) | 1
    for (let i = 0; i < 12; i++) next_random(state)
  }
  const high = next_random(state) >> 5
  return $float_divide($float_of_integer(high * 67108864 + (next_random(state) >> 6)), $float(9007199254740992))
}

function next_random(state) {
  const b = state[1]
  const c = state[2]
  const found = state[0] + b + state[3] & 4294967295
  state[3] = state[3] + 1 & 4294967295
  state[0] = b ^ b >> 9
  state[1] = c + (c << 3) & 4294967295
  state[2] = ((c << 21 & 4294967295) | c >> 11) + found & 4294967295
  return found
}

function math_random(self) {
  return number(random_number())
}
'''

CLASS = r'''
const DAY = 86400000
const MONTHS = "JanFebMarAprMayJunJulAugSepOctNovDec", WEEK = "SunMonTueWedThuFriSat"

function days_of(year, month) {
  // The days from 1970-01-01 to the first of a month.
  const whole = year + Math.floor(month / 12), at = month - Math.floor(month / 12) * 12
  const y = at < 2 ? whole - 1 : whole, era = Math.floor(y / 400), rest = y - era * 400
  return era * 146097 + rest * 365 + Math.floor(rest / 4) - Math.floor(rest / 100) +
    Math.floor((153 * (at < 2 ? at + 10 : at - 2) + 2) / 5) - 719468
}

function civil(time) {
  // Year, month, day, hours, minutes, seconds, milliseconds and the day of the week.
  const days = Math.floor(time / DAY), rest = time - days * DAY
  const all = days + 719468, era = Math.floor(all / 146097), day = all - era * 146097
  const y = Math.floor((day - Math.floor(day / 1460) + Math.floor(day / 36524) - Math.floor(day / 146096)) / 365)
  const left = day - (365 * y + Math.floor(y / 4) - Math.floor(y / 100)), m = Math.floor((5 * left + 2) / 153)
  return [y + era * 400 + (m > 9 ? 1 : 0), m < 10 ? m + 2 : m - 10, left - Math.floor((153 * m + 2) / 5) + 1,
    Math.floor(rest / 3600000), Math.floor(rest / 60000) % 60, Math.floor(rest / 1000) % 60, rest % 1000,
    ((days + 4) % 7 + 7) % 7]
}

function made(parts) {
  // The time of numbers in the order of `civil`.
  for (const part of parts) if (!Number.isFinite(part)) return NaN
  const [year, month, day, hours, minutes, seconds, rest] = parts.map(Math.trunc)
  if (Math.abs(year) > 400000 || Math.abs(month) > 4800000) return NaN
  return (days_of(year, month) + day - 1) * DAY + (hours * 3600000 + minutes * 60000 + seconds * 1000 + rest)
}

function clipped(time) {
  return Math.abs(time) <= 8.64e15 ? Math.trunc(time) + 0 : NaN
}

function utc(time) {
  // The instant of a local time. One that occurs twice means the first, one that a change skips comes after it.
  if (!(Math.abs(time) <= 8.64e15 + DAY)) return NaN
  const before = $zone_offset(time - DAY), after = $zone_offset(time + DAY)
  if (before === after || $zone_offset(time - before) === before) return time - before
  return $zone_offset(time - after) === after ? time - after : time - before
}

function full_year(year) {
  const whole = Math.trunc(year)
  return whole >= 0 && whole <= 99 ? 1900 + whole : year
}

function digits(value, count) {
  return String(value).padStart(count, "0")
}

function scan(text) {
  // Tokens: [1, number, count of digits], [2, letters in lower case], [3, symbol], [4] for a blank.
  const found = []
  let i = 0
  while (i < text.length) {
    const start = i, c = text[i]
    if (c >= "0" && c <= "9") {
      while (i < text.length && text[i] >= "0" && text[i] <= "9") i++
      let from = start
      while (from < i - 1 && text[from] === "0") from++
      found.push([1, Number(text.slice(from, Math.min(i, from + 9))), i - start])
    } else if (c >= "a" && c <= "z" || c >= "A" && c <= "Z") {
      while (i < text.length && (text[i] >= "a" && text[i] <= "z" || text[i] >= "A" && text[i] <= "Z")) i++
      found.push([2, text.slice(start, i).toLowerCase()])
    } else if (c === "(") {
      let depth = 0
      do {
        if (text[i] === "(") depth++
        if (text[i] === ")") depth--
        i++
      } while (depth > 0 && i < text.length)
      found.push([3, "("])
    } else {
      i++
      found.push(c.trim() === "" ? [4, c] : [3, c])
    }
  }
  return found
}

function thousandths(token) {
  // The milliseconds of the digits after a point.
  let value = token[1], count = Math.min(token[2], 9)
  if (count === 1) return value * 100
  if (count === 2) return value * 10
  for (; count > 3; count--) value = Math.floor(value / 10)
  return value
}

const ZONES = { ut: 0, utc: 0, gmt: 0, z: 0, est: -5, edt: -4, cst: -6, cdt: -5, mst: -7, mdt: -6, pst: -8, pdt: -7 }

function parsed(text) {
  const tokens = scan(text), day = [], time = []
  let at = 0, iso = false, month = 0, noon = -1, sign = 0, hour = -1, minute = -1
  const symbol = (c) => at < tokens.length && tokens[at][0] === 3 && tokens[at][1] === c
  const skip = (c) => symbol(c) ? (at++, true) : false
  const fixed = (count, low, high) =>
    at < tokens.length && tokens[at][0] === 1 && tokens[at][2] === count && tokens[at][1] >= low && tokens[at][1] <= high
  const zone = (hours) => { sign = hours < 0 ? -1 : 1; hour = hours * sign; minute = 0 }
  const read = () => {
    // The format of the specification. 1: all of it, 0: an error, 2: the rest is something else.
    if (symbol("+") || symbol("-")) {
      const negative = symbol("-")
      at++
      if (!fixed(6, 0, 999999) || negative && tokens[at][1] === 0) { at--; return 2 }
      day.push(negative ? -tokens[at++][1] : tokens[at++][1])
    } else if (fixed(4, 0, 9999)) day.push(tokens[at++][1])
    else return 2
    if (skip("-")) {
      if (!fixed(2, 1, 12)) return 2
      day.push(tokens[at++][1])
      if (skip("-")) {
        if (!fixed(2, 1, 31)) return 2
        day.push(tokens[at++][1])
      }
    }
    if (at < tokens.length && tokens[at][0] === 2 && tokens[at][1] === "t") {
      at++
      if (!fixed(2, 0, 24)) return 0
      const last = tokens[at][1] === 24
      time.push(tokens[at++][1])
      if (!skip(":") || !fixed(2, 0, last ? 0 : 59)) return 0
      time.push(tokens[at++][1])
      if (skip(":")) {
        if (!fixed(2, 0, last ? 0 : 59)) return 0
        time.push(tokens[at++][1])
        if (skip(".")) {
          if (at === tokens.length || tokens[at][0] !== 1 || last && tokens[at][1] > 0) return 0
          time.push(thousandths(tokens[at++]))
        }
      }
      if (at < tokens.length && tokens[at][0] === 2 && tokens[at][1] === "z") { at++; zone(0) }
      else if (symbol("+") || symbol("-")) {
        sign = symbol("-") ? -1 : 1
        at++
        if (fixed(4, 0, 2359)) {
          hour = Math.floor(tokens[at][1] / 100)
          minute = tokens[at++][1] % 100
          if (minute > 59) return 0
        } else {
          if (!fixed(2, 0, 23)) return 0
          hour = tokens[at++][1]
          if (!skip(":") || !fixed(2, 0, 59)) return 0
          minute = tokens[at++][1]
        }
      }
      if (at < tokens.length) return 0
    } else if (at < tokens.length) return 2
    if (hour < 0 && time.length === 0) zone(0)
    return 1
  }
  const first = read()
  if (first === 0) return NaN
  iso = first === 1
  let seen = day.length > 0
  const expected = (n) => time.length > 0 && time.length < 4 && n < (time.length === 3 ? 1000 : 60)
  while (at < tokens.length) {
    const token = tokens[at++], kind = token[0], value = token[1]
    if (kind === 1) {
      seen = true
      if (symbol(":")) {
        at++
        if (symbol(":")) {
          if (time.length > 0) return NaN
          time.push(value, 0)
        } else {
          if (time.length === 4) return NaN
          time.push(value)
          skip(".")
        }
      } else if (skip(".") && expected(value)) {
        time.push(value)
        if (at === tokens.length || tokens[at][0] !== 1) return NaN
        time.push(thousandths(tokens[at++]))
        while (time.length < 4) time.push(0)
      } else if (hour >= 0 && minute < 0 && value < 60) minute = value
      else if (expected(value)) {
        time.push(value)
        while (time.length < 4) time.push(0)
        if (at < tokens.length && tokens[at][0] !== 4 && !symbol("+") && !symbol("-") &&
          !(tokens[at][0] === 2 && tokens[at][1] === "z")) return NaN
      } else {
        if (day.length === 3) return NaN
        day.push(value)
        skip("-")
      }
    } else if (kind === 2) {
      const named = value.length < 3 ? -1 : MONTHS.toLowerCase().indexOf(value.slice(0, 3))
      if ((value === "am" || value === "pm") && time.length > 0) noon = value === "pm" ? 12 : 0
      else if (named >= 0 && named % 3 === 0) { month = named / 3 + 1; skip("-") }
      else if (seen && Object.hasOwn(ZONES, value)) zone(ZONES[value])
      else if (seen || at < tokens.length && tokens[at][0] === 1) return NaN
    } else if ((value === "+" || value === "-") && (hour === 0 && minute === 0 || time.length > 0)) {
      sign = value === "-" ? -1 : 1
      let n = 0, size = 0
      if (at < tokens.length && tokens[at][0] === 1) { n = tokens[at][1]; size = tokens[at++][2] }
      seen = true
      if (symbol(":")) { hour = n; minute = -1 }
      else if (size === 1 || size === 2) { hour = n; minute = 0 }
      else if (size === 3 || size === 4) { hour = Math.floor(n / 100); minute = n % 100 }
      else return NaN
    } else if ((value === "+" || value === "-" || value === ")") && seen) return NaN
  }
  if (day.length === 0) return NaN
  while (day.length < 3) day.push(1)
  const is_day = (n) => n >= 1 && n <= 31
  let [year, of_year, date] = day
  if (month === 0) {
    if (!iso && is_day(day[0])) [of_year, date, year] = day
  } else {
    of_year = month
    if (!is_day(day[0])) date = day[1]
    else { date = day[0]; year = day[1] }
  }
  if (!iso) year += year >= 0 && year <= 49 ? 2000 : year >= 50 && year <= 99 ? 1900 : 0
  if (of_year < 1 || of_year > 12 || !is_day(date)) return NaN
  while (time.length < 4) time.push(0)
  let [hours, minutes, seconds, rest] = time
  if (noon >= 0) {
    if (hours > 12) return NaN
    hours = hours % 12 + noon
  }
  if (hours > 23 || minutes > 59 || seconds > 59 || rest > 999)
    if (hours !== 24 || minutes > 0 || seconds > 0 || rest > 0) return NaN
  const found = made([year, of_year - 1, date, hours, minutes, seconds, rest])
  if (sign === 0) return clipped(utc(found))
  return clipped(found - sign * ((hour < 0 ? 0 : hour) * 60 + (minute < 0 ? 0 : minute)) * 60000)
}

class Date {
  #time

  constructor(year, month, date, hours, minutes, seconds, ms) {
    const count = arguments.length
    $mark(this, 128)
    if (count === 0) this.#time = $clock()
    else if (count === 1) {
      const value = typeof year === "object" && year !== null && #time in year ? year.#time : $to_primitive(year, 2)
      this.#time = typeof value === "string" ? parsed(value) : clipped(Number(value))
    } else {
      const parts = [0, 0, 1, 0, 0, 0, 0]
      for (let i = 0; i < count && i < 7; i++) parts[i] = Number(arguments[i])
      parts[0] = full_year(parts[0])
      this.#time = clipped(utc(made(parts)))
    }
  }

  static now() { return $clock() }
  static parse(string) { return parsed(String(string)) }
  static UTC(year, month, date, hours, minutes, seconds, ms) {
    const parts = [NaN, 0, 1, 0, 0, 0, 0]
    for (let i = 0; i < arguments.length && i < 7; i++) parts[i] = Number(arguments[i])
    parts[0] = full_year(parts[0])
    return clipped(made(parts))
  }

  #local() { return this.#time + $zone_offset(this.#time) }
  #part(local, index) {
    if (this.#time !== this.#time) return NaN
    return civil(local ? this.#local() : this.#time)[index]
  }
  #change(local, index, count, values) {
    const given = []
    for (let i = 0; i < count; i++) if (i === 0 || i < values.length) given.push(Number(values[i]))
    let time = this.#time
    if (time !== time) {
      if (index > 0) return NaN
      time = 0
    } else if (local) time = this.#local()
    const parts = civil(time).slice(0, 7)
    for (let i = 0; i < given.length; i++) parts[index + i] = given[i]
    const found = made(parts)
    return this.#time = clipped(local ? utc(found) : found)
  }

  getTime() { return this.#time }
  valueOf() { return this.#time }
  setTime(time) { return this.#time = clipped(Number(time)) }
  getTimezoneOffset() { return this.#time !== this.#time ? NaN : 0 - Math.trunc($zone_offset(this.#time) / 60000) }

  getFullYear() { return this.#part(true, 0) }
  getMonth() { return this.#part(true, 1) }
  getDate() { return this.#part(true, 2) }
  getHours() { return this.#part(true, 3) }
  getMinutes() { return this.#part(true, 4) }
  getSeconds() { return this.#part(true, 5) }
  getMilliseconds() { return this.#part(true, 6) }
  getDay() { return this.#part(true, 7) }
  getYear() { return this.#part(true, 0) - 1900 }
  getUTCFullYear() { return this.#part(false, 0) }
  getUTCMonth() { return this.#part(false, 1) }
  getUTCDate() { return this.#part(false, 2) }
  getUTCHours() { return this.#part(false, 3) }
  getUTCMinutes() { return this.#part(false, 4) }
  getUTCSeconds() { return this.#part(false, 5) }
  getUTCMilliseconds() { return this.#part(false, 6) }
  getUTCDay() { return this.#part(false, 7) }

  setFullYear(year, month, date) { return this.#change(true, 0, 3, arguments) }
  setMonth(month, date) { return this.#change(true, 1, 2, arguments) }
  setDate(date) { return this.#change(true, 2, 1, arguments) }
  setHours(hours, minutes, seconds, ms) { return this.#change(true, 3, 4, arguments) }
  setMinutes(minutes, seconds, ms) { return this.#change(true, 4, 3, arguments) }
  setSeconds(seconds, ms) { return this.#change(true, 5, 2, arguments) }
  setMilliseconds(ms) { return this.#change(true, 6, 1, arguments) }
  setUTCFullYear(year, month, date) { return this.#change(false, 0, 3, arguments) }
  setUTCMonth(month, date) { return this.#change(false, 1, 2, arguments) }
  setUTCDate(date) { return this.#change(false, 2, 1, arguments) }
  setUTCHours(hours, minutes, seconds, ms) { return this.#change(false, 3, 4, arguments) }
  setUTCMinutes(minutes, seconds, ms) { return this.#change(false, 4, 3, arguments) }
  setUTCSeconds(seconds, ms) { return this.#change(false, 5, 2, arguments) }
  setUTCMilliseconds(ms) { return this.#change(false, 6, 1, arguments) }

  #day_text(parts) {
    const year = (parts[0] < 0 ? "-" : "") + digits(Math.abs(parts[0]), 4)
    return [WEEK.substr(parts[7] * 3, 3), MONTHS.substr(parts[1] * 3, 3), digits(parts[2], 2), year]
  }
  #time_text(parts) { return digits(parts[3], 2) + ":" + digits(parts[4], 2) + ":" + digits(parts[5], 2) }
  #zone_text() {
    if (!$zone_is_utc(this.#time)) $unsupported("time-zone: the name of the local time zone in the text of a date")
    return " GMT+0000 (Coordinated Universal Time)"
  }
  toDateString() {
    return this.#time !== this.#time ? "Invalid Date" : this.#day_text(civil(this.#local())).join(" ")
  }
  toTimeString() {
    return this.#time !== this.#time ? "Invalid Date" : this.#time_text(civil(this.#local())) + this.#zone_text()
  }
  toString() {
    return this.#time !== this.#time ? "Invalid Date" : this.toDateString() + " " + this.toTimeString()
  }
  toUTCString() {
    if (this.#time !== this.#time) return "Invalid Date"
    const parts = civil(this.#time), [week, month, day, year] = this.#day_text(parts)
    return week + ", " + day + " " + month + " " + year + " " + this.#time_text(parts) + " GMT"
  }
  toGMTString() { return this.toUTCString() }
  toISOString() {
    if (this.#time !== this.#time) throw new RangeError("Invalid time value")
    const parts = civil(this.#time), year = parts[0]
    return (year < 0 ? "-" + digits(-year, 6) : year > 9999 ? "+" + digits(year, 6) : digits(year, 4)) + "-" +
      digits(parts[1] + 1, 2) + "-" + digits(parts[2], 2) + "T" + this.#time_text(parts) + "." + digits(parts[6], 3) + "Z"
  }
  toJSON(key) {
    const value = $to_primitive(this, 0)
    return typeof value === "number" && !Number.isFinite(value) ? null : this.toISOString()
  }
  toLocaleString() { $unsupported("builtin-method: the method 'toLocaleString' of a date") }
  toLocaleDateString() { $unsupported("builtin-method: the method 'toLocaleDateString' of a date") }
  toLocaleTimeString() { $unsupported("builtin-method: the method 'toLocaleTimeString' of a date") }
}
'''
