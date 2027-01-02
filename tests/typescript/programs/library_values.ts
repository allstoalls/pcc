const log = (...values: any[]) => console.log(...values)
const P: any = Promise, O: any = Object, A: any = Array, M: any = Map
function make(Kind: any, ...args: any[]) { return new Kind(...args) }
log(typeof P, typeof O, O.keys({ a: 1 }), O({}) !== undefined, A.isArray([]), make(A, 3).length, make(M, [[1, 2]]).get(1), make(Set, [1, 1]).size, A.from("ab"), A(1, 2))
log([] instanceof A, {} instanceof O, Object.create(null) instanceof Object, (() => 1) instanceof (Function as any), new Map() instanceof M, new Set() instanceof M, O === Object, O.prototype === Object.prototype)
log(({} as any).constructor === Object, [].constructor === Array, "a".constructor === String, (5).constructor === Number, true.constructor === Boolean, (() => 1).constructor === Function, new Map().constructor === Map, Promise.resolve(1).constructor === Promise)
log(Object.getPrototypeOf({}) === Object.prototype, Object.getPrototypeOf([]) === Array.prototype, Object.getPrototypeOf(Object.prototype), Object.getPrototypeOf(class {}) === Function.prototype, Object.getPrototypeOf("a") === String.prototype, Object.getPrototypeOf(new Map()) === Map.prototype)
class Base {}
log(Object.getPrototypeOf(Base.prototype) === Object.prototype, Object.getPrototypeOf(class extends Base {}) === Base, Object.prototype.toString.call([]), (Object.prototype as any).hasOwnProperty.call({ x: 1 }, "x"))
const plain = (value: any) => { if (typeof value !== "object" || value === null) return false; const above = Object.getPrototypeOf(value); return above === null || above === Object.prototype }
log(plain({}), plain([]), plain(new Base()), plain(Object.create(null)), plain(Object.create(Object.prototype)), plain(Object.setPrototypeOf(new Base(), Object.prototype)))
const m: any = Math, j: any = JSON, c: any = console
log(m.max(1, 5), m["min"](1, 5), m.PI > 3, j.stringify({ a: 1 }), typeof c.log, typeof m, String(m), Object.prototype.toString.call(j))
for (const level of ["log", "info"]) c[level]("by", level)
const { keys, assign } = Object, { floor } = Math, { resolve } = Promise
log(keys({ q: 1 }), assign({}, { z: 1 }), floor(2.5), typeof resolve)
log([1, 2, 3].map(String), ["1", "x"].map(Number), [0, 1, ""].filter(Boolean), [3, 1].map(Math.sqrt as any).length, String.name, Object.name, Object.length, [Object, Promise, Symbol])
log((Symbol as any).observable, (Object as any).nothing, "assign" in Object, (Object as any)["entries"]({ a: 1 }), O.prototype.constructor === Object, Array.prototype.constructor === Array)
for (const wrong of [() => P(), () => M(), () => make(Symbol), () => make(Math)]) try { wrong() } catch (error) { log(String(error)) }
log(Reflect.ownKeys({ a: 1, [Symbol.iterator]: 2 }), Reflect.has({ a: 1 }, "a"), Reflect.get({ get a() { return this.b }, b: 1 } as any, "a", { b: 7 }), Reflect.apply(Math.max, null, [1, 9]), Reflect.construct(Base, []), Reflect.deleteProperty({ a: 1 } as any, "a"))
log((Error as any)("plain").message, (TypeError as any)("t") instanceof TypeError, (RegExp as any)("a+", "g").flags)
function Old(this: any, message: string) { (Error as any).call(this, message); this.message = message }
Old.prototype = Object.create(Error.prototype); Old.prototype.name = "Old"
const old = new (Old as any)("bad")
log(String(old), old instanceof Error, old instanceof (Old as any), old.message)
const awaiter = (P2: any) => new (P2 || (P2 = Promise))((done: any) => done(5))
awaiter(undefined).then((v: any) => log("got", v)); awaiter(P).then((v: any) => log("got too", v))
// A name that only iterators have in the library, given by `defineProperty`.
const given: any = Object.defineProperty({}, "drop", { value(count: number) { return "dropped " + count } }); log(given.drop(2))
const map = new Map<any, number>(), keysOf: any[] = []
for (let i = 0; i < 4; i++) { const o = { i }; keysOf.push(o); map.set(o, i) }
for (const o of keysOf) log(Object.prototype.toString.call(o), o, map.get(o))
console.log((1n).constructor === BigInt, Object.getPrototypeOf(1n) === BigInt.prototype, [3, 4].map(BigInt as any))
export {}
