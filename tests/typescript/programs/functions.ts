function fib(n: number): number { return n < 2 ? n : fib(n - 1) + fib(n - 2) }
const twice = (f: (x: number) => number) => (x: number) => f(f(x))
console.log(fib(15), twice(x => x * 3)(7))

// A missing argument is undefined and one too many is ignored.
function three(a?, b?, c?) { return a + "," + b + "," + c }
console.log(three(1), three(1, 2, 3, 4), three())
function many(a, b, c, d, e, f) { return a + b + c + d + e + f }
const alias = many
console.log(many(1, 2, 3, 4, 5, 6), alias(1, 2, 3, 4, 5, 6), alias(1, 2))
function rest(first, ...others) { return first + ":" + others.length + ":" + others.join("|") }
console.log(rest(1), rest(1, 2), rest(...[1, 2, 3], 4, ...[5]))
function defaults(a = 1, b = a + 1, c = () => a + b) { return a + b + c() }
console.log(defaults(), defaults(5), defaults(undefined, 7), defaults(1, 2, () => 100))
console.log(many.length, rest.length, defaults.length, many.name, (() => 1).name === "")

// Closures share a variable that changes, and each round of a `for` has its own.
function counter() {
  let count = 0
  return { next: () => ++count, reset() { count = 0 } }
}
const first = counter(), second = counter()
first.next(); first.next(); second.next()
console.log(first.next(), second.next())
first.reset()
console.log(first.next())
const made: any[] = []
for (let i = 0, step = 10; i < 5; i++) {
  if (i === 1) continue
  if (i === 4) break
  step--
  made.push(() => i * 100 + step)
}
for (let i = 0; i < 2; ) { made.push(() => ++i); i++ }
console.log(made.map(f => f()).join(), made[3](), made[4]())

// Functions that call each other, before and after their declaration.
console.log(isEven(10), isOdd(7), hoisted())
function isEven(n) { return n === 0 ? true : isOdd(n - 1) }
function isOdd(n) { return n === 0 ? false : isEven(n - 1) }
function hoisted() { return typeof later + typeof isEven }
var later = 1
function parity(n) {
  let calls = 0
  function even(k) { calls++; return k === 0 || odd(k - 1) }
  function odd(k) { calls++; return k !== 0 && even(k - 1) }
  const result = even(n)
  return result + ":" + calls + ":" + [even, odd].map(f => f.name).join()
}
console.log(parity(7), parity(4))
const factorial = function me(n) { return n <= 1 ? 1 : n * me(n - 1) }
console.log(factorial(10), factorial.name)

// `this` is the receiver, or undefined.
function self() { return typeof this }
const object = { n: 5, method() { return [1, 2].map(x => x + this.n).join() }, self, arrow: () => typeof this }
console.log(self(), object.self(), self.call(1), object.arrow(), object.method(), (0, object.self)())
console.log(Math.max.apply(null, [3, 9, 4]), many.bind(null, 1, 2, 3)(4, 5, 6), many.bind(null, 1).length)
function counted(a, b) {}
Object.defineProperty(counted, "length", { value: 7 })
console.log(counted.length, Object.getOwnPropertyDescriptor(counted, "length"))
Object.defineProperty(counted, "length", { value: 8, writable: true })
counted.length = 9
Object.defineProperty(counted, "name", { value: "other" })
console.log(counted.length, counted.name, Object.getOwnPropertyDescriptor(counted, "name"))
class Named { static own = 1; static act() {} }
counted.extra = 1
console.log(Object.getOwnPropertyNames(counted), Object.getOwnPropertyNames(() => 1), Object.getOwnPropertyNames(Named), Reflect.ownKeys(counted))
console.log((() => 1).prototype, ({ method() {} }).method.prototype, counted.prototype)
export {}
