console.log(0.1 + 0.2, 1 / 3, 100 / 3, 1e21, 1e-7, 123456789012345680000, 5e-324, 1.7976931348623157e308)
console.log(-0, 0 * -1, [0 * -1].join(), 1 / -0, 0 / 0, -1 / 0, 0 === -0, Object.is(0, -0))
console.log(9007199254740991 + 1, 9007199254740992 + 1, 18446744073709552000, 5e-324, 8.98846567431158e307)
console.log(4.35 * 100, 1.1 + 2.2, 1e23, 123e-20, 1.0000000000000002, 0.000001, 0.00001234, 9.5367431640625e-7)
console.log(7 % 3, -7 % 3, 7 % -3, 5.5 % 2, -5.5 % 2, 5 % 0, 1e20 % 7, -4 % 2)
console.log(5 & 3, 5 | 3, 5 ^ 3, ~5, 1 << 31, 1 << 32, -1 >> 1, -1 >>> 0, -1 >>> 28, 1099511627776 | 0, 4294967295 | 0)
console.log(1.5 | 0, -1.5 | 0, NaN | 0, 1e100 | 0, Infinity >> 0, 3 * 1.5, 0.5 - 0.5, 1e308 * 10)
console.log(3037000500 * 3037000500, 94906267 * 94906267, Math.imul(0xffffffff, 5), Math.clz32(1))

console.log("5" * "2" as any, "5" - 2 as any, "5" + 2, +"  12.5 ", +"", +"abc", +"0x1f", +"1e3", -"3", +true, +null, +undefined)
console.log(1 < 2, "a" < "b", "10" < "9", 10 < "9" as any, NaN < 1, null >= 0, undefined == null, null == 0, "1" == 1 as any)
console.log(Number("1_000"), Number("1."), Number(".1"), Number("."), Number("-Infinity"), Number("123456789012345678901234567890"))
console.log(parseInt("42px"), parseInt("ff", 16), parseInt(""), parseInt("0x1F"), parseFloat("3.14abc"), parseFloat("-.5e2x"))
console.log(Number("9007199254740993"), Number("2.4703282292062328e-324"), Number("1.7976931348623159e308"), Number("4.9e-324"))

console.log(Math.floor(-1.5), Math.ceil(-1.5), Math.round(-1.5), Math.round(2.5), Math.round(-0.2), Math.trunc(-1.7))
console.log(Math.abs(-3), Math.max(1, 3, 2), Math.min(), Math.sign(-3), Math.max(-0, 0), Math.min(0, -0), Math.max(NaN, 1))
console.log((255).toString(16), (-255).toString(36), (3.14159).toFixed(2), (1.005).toFixed(2), (0).toFixed(2))
console.log((1e21).toFixed(2), (0.5).toFixed(0), (2.5).toFixed(0), (-1.5).toFixed(0), (123.456).toFixed(1))
console.log(Number.isInteger(5), Number.isInteger(5.5), Number.isSafeInteger(9007199254740992), Number.isNaN(NaN), isNaN("x" as any))
let x = 5
x += 2; x -= 1; x *= 3; x /= 4; x %= 3; x <<= 1; x |= 8; x &= 12; x ^= 5; x >>= 1; x >>>= 0
let y = 1.5
console.log(x, y++, y, --y, y--, y)
let big = 9007199254740991
big++
console.log(big, ++big, -big)
for (const text of "-1.3701135617873088e-206 6.294675241195386e-44 -8.98846567431158e+307 0.1000000000000000055 987654321.125".split(" ")) {
  console.log(Number(text), Number(text).toFixed(3))
}
export {}
