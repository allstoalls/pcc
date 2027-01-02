// bigint: literals, operators, comparison, conversion, errors and arrays of 64-bit integers.
const show = (...values: any[]) => console.log(...values)
const fail = (f: () => any) => {
  try { show("no error", f()) } catch (error: any) { show(error.name + ": " + error.message) }
}
const any = (value: any) => value

show(1n, -5n, [2n, { a: 0n }], new Map([[1n, 2n]]), `${12n}`, String(-7n), "a" + 1n, typeof 1n, typeof BigInt)
show(123456789012345678901234567890n, 0xffn, 0b101n, 0o17n, 1_000n)

const big = 123456789012345678901234567890n, small = 987654321n, minus = -98765432109876543210n
const pairs = [[big, small], [minus, big], [small, -3n], [minus, minus], [2n ** 61n, 2n ** 61n], [-(2n ** 61n), 1n],
  [2n ** 62n, -1n], [7n, -2n], [0n, -5n], [2n ** 64n - 1n, 2n ** 32n]]
for (const [a, b] of pairs) {
  show(a + b, a - b, a * b, a / b, a % b, a & b, a | b, a ^ b, ~a, -a)
  show(a < b, a <= b, a > b, a >= b, a == b, a === b, a !== b)
}
show(big ** 5n, (-3n) ** 3n, 2n ** 200n, 0n ** 0n, (-1n) ** 7n, (-1n) ** 8n, 1n ** (2n ** 80n), 10n ** 40n)
show(big << 70n, big >> 33n, minus >> 40n, minus >> 400n, -1n >> 1n, 5n << 60n, 5n >> 2n, -5n >> 1n, 1n << -1n)
show(3n >> -62n, 1n << 61n, -1n << 61n, 1n << 0n, 0n << 1000000000000000000000n, 5n >> 1000000000000000000000n)

let count = 5n
const old = count++
show(old, count, ++count, --count, count--, count)
count += 3n; count *= 2n; count **= 2n; count <<= 3n
show(count)
let sum: any = 1
sum++
show(sum)
for (let i = 0n; i < 3n; i++) show(i)

show(1n == any(1), 1n == any("1"), 1n == any("x"), 2n > 1, 2n > 1.5, 2n < 2.5, 2n >= any("2"), 1n < NaN, 1n > -Infinity)
show(1n < Infinity, 0n == any(false), 0n == any(""), 2n ** 70n > 1e21, 2n ** 70n == any(2 ** 70), null == any(0n))
show(2n ** 53n + 1n > 2 ** 53, 9007199254740993n == any(9007199254740992), 1n === any(1), Object.is(1n, 1n))
show(Object.is(big, big + 0n), -2n < -1.5, -1n < -1.5, 5 < 6n, any("7") < 8n)
show(!0n, !!1n, 0n ? "t" : "f", 0n || "or", 1n && "and", 0n ?? "x", [0n, 1n].filter(Boolean))

show(BigInt(12), BigInt("  -42 "), BigInt("0xFf"), BigInt("0b11"), BigInt(""), BigInt(true), BigInt(1e30))
show(BigInt(-9007199254740992), BigInt("123456789012345678901234567890") === big, BigInt(Number.MAX_VALUE) % 1000n)
show(BigInt(any({ valueOf: () => 3 })), Number(big), Number(-5n), Number(2n ** 64n), Number(2n ** 1024n))
show(Number(9007199254740993n), parseInt("12n"), parseFloat(String(1n)), Number(any([5n])), Math.round(Number(7n)))
show(big.toString(16), (-255n).toString(2), (35n).toString(36), big.toString(), (5n).valueOf(), minus.toString(8))
show((0n).toString(2), Object.prototype.toString.call(1n), BigInt.prototype.toString.call(9n), typeof BigInt.prototype.valueOf)
show(BigInt.asIntN(8, 255n), BigInt.asUintN(8, -1n), BigInt.asIntN(64, 2n ** 63n), BigInt.asUintN(64, -1n))
show(BigInt.asIntN(0, 5n), BigInt.asUintN(65, -1n), BigInt.asIntN(3, 4n), BigInt.asUintN(3, 12n))
show(BigInt.asUintN(200, big), BigInt.asIntN(64, big), BigInt.asUintN(32, big), BigInt.asIntN(1, 1n), BigInt.asIntN(62, 2n ** 61n))

fail(() => any(1n) + 1)
fail(() => any(1) * 1n)
fail(() => +any(1n))
fail(() => Math.max(any(1n)))
fail(() => 1n / 0n)
fail(() => big % 0n)
fail(() => 2n ** -1n)
fail(() => any(1n) >>> 0n)
fail(() => BigInt(1.5))
fail(() => BigInt("1.5"))
fail(() => BigInt(any(undefined)))
fail(() => BigInt(NaN))
fail(() => BigInt(any(Symbol("s"))))
fail(() => new (BigInt as any)(1))
fail(() => JSON.stringify({ a: 1n }))
fail(() => (1n).toString(1))
fail(() => BigInt.asIntN(-1, 1n))
fail(() => BigInt.asIntN(8, any(1)))
fail(() => BigInt.prototype.toString.call(any("x")))
fail(() => 2n ** (2n ** 40n))
fail(() => 1n << (2n ** 40n))
fail(() => any(1n) + Symbol("q"))
fail(() => isNaN(any(1n)))

// The operators of numbers stay what they are in a program with bigint.
show(any(1n) + "a", any([1n]) + 2n, any({ valueOf: () => 2n }) * 3n, any({ valueOf: () => 2 }) * 3)
show(-any({ valueOf: () => 2n }), any("3") * any("4"), any(null) + 1, any(undefined) + 1, any(7.5) % 2)
show(any(7) & any("3"), ~any("5"), any(1n) + any("x"), any(-7) >>> 28, any(2) ** 10, any("8") - 1, -any("9"))

const map = new Map<any, string>([[1n, "big"], [1, "number"], [big, "large"]])
show(map.get(1n), map.get(1), map.get(big * 1n), map.size, new Set([1n, 1n, 2n, big, big + 0n]).size)
show([1n, 2n].includes(2n), [big].indexOf(big - 1n + 1n), [3n, 1n, 10n, 2n].sort())
show([3n, 1n, big, 2n].sort((a, b) => a < b ? -1 : a > b ? 1 : 0), [1n, 2n].join("-"))
show([1n, 2n].reduce((a, b) => a + b, 0n))
const keyed: any = { 1n: "one", a: 1 }
keyed[any(2n)] = "two"
show(keyed, keyed[any(1n)], [5, 6][any(1n)])
switch (any(big)) {
  case 1n: show("no"); break
  case 123456789012345678901234567890n: show("switch")
}
show(JSON.stringify({ a: 5n }, (_, value) => typeof value === "bigint" ? `${value}n` : value))
show(Number.isInteger(any(1n)))
show("%d %i %f %s", 5n, 6n, 7n, 8n)

const view = new DataView(new ArrayBuffer(24))
view.setBigInt64(0, -2n)
view.setBigUint64(8, 2n ** 64n - 3n, true)
view.setBigInt64(16, 2n ** 65n + 7n, true)
show(view.getBigInt64(0), view.getBigUint64(0), view.getBigUint64(8, true), view.getBigInt64(8, true))
show(view.getBigInt64(16, true), view.getUint8(7), view)
fail(() => view.setBigInt64(0, any(1)))
fail(() => view.getBigInt64(20))
const longs = new BigInt64Array(3), words = BigUint64Array.from([1n, 2n, -1n])
longs[0] = -5n
longs[1] = 2n ** 63n
longs.set([9n], 2)
show(longs, words, longs.length, longs.BYTES_PER_ELEMENT, words.at(-1), longs.slice(1), [...words])
show(words.includes(2n), words.indexOf(2n), words.lastIndexOf(2n), new Uint8Array(longs.buffer, 0, 8))
show(longs.map(v => v * 2n))
show(new BigInt64Array(2).fill(4n), BigInt64Array.of(3n, 1n, 2n).sort())
fail(() => { longs[0] = any(1) })

function factorial(n: bigint): bigint { return n < 2n ? 1n : n * factorial(n - 1n) }
show(factorial(40n), factorial(40n) / factorial(38n))
class Money {
  #cents = 0n
  add(value: bigint) { this.#cents += value; return this.#cents }
}
show(new Money().add(5n))

export {}
