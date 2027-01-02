// Symbols that the program makes, the registry, and what the symbols of the language do.
const log = (...values: any[]) => console.log(...values)
const a = Symbol("a"), b = Symbol("a"), none = Symbol(), made = Symbol.for("shared")
log(a, none, typeof a, a === b, a == (a as any), made === Symbol.for("shared"), Symbol.keyFor(made), Symbol.keyFor(a), a.description, none.description, String(a), a.toString())
const o: any = { [a]: 1, plain: 2, [b]: 3, [none]() { return 4 }, get [made]() { return 5 } }
log(o, o[a], o[b], o[none](), o[made], Object.keys(o), Object.getOwnPropertySymbols(o), JSON.stringify(o), a in o, Symbol("a") in o)
log(o[none].name === "", { ...o }, Object.assign({}, o)[b], delete o[a], o[a], JSON.stringify([a]), JSON.stringify({ a }))
for (const name in o) log(name)
class Money {
  constructor(public amount: number) {}
  [Symbol.toPrimitive](hint: string) { return hint === "number" ? this.amount : hint === "string" ? `$${this.amount}` : hint }
  get [Symbol.toStringTag]() { return "Money!" }
}
const m: any = new Money(5)
log(+m, `${m}`, m + "", m * 2, m == "default", m, Object.prototype.toString.call(m), m instanceof Money)
class Numbers { static [Symbol.hasInstance](value: any) { return typeof value === "number" } }
log((5 as any) instanceof Numbers, m instanceof Numbers)
class Plain {}
log(new Plain() instanceof Plain, Object.prototype.toString.call(new Plain()), Object.prototype.toString.call(a), Object.prototype.toString.call(async () => 1), Object.prototype.toString.call(function* () {}))
const tagged: any = Object.defineProperty({}, Symbol.toStringTag, { value: "Module" })
log(tagged, { [Symbol.toStringTag]: "own", x: 1 }, Object.defineProperty({ y: 1 }, Symbol.toStringTag, { value: "T" }))
const map = new Map<any, number>([[a, 1], [b, 2], [Symbol.iterator, 3]])
log(map.get(a), map.get(b), map.get(Symbol("a")), map.get(Symbol.iterator), [a, b].indexOf(b), [a].includes(a), new Set([a, a, b]).size)
for (const wrong of [() => a + "", () => `${a as any}`, () => +(a as any), () => Symbol.keyFor("x" as any), () => (a as any) * 2]) try { wrong() } catch (error) { log(String(error)) }
log(a ? "yes" : "no", !a, a !== b, [a, none], { s: a }, typeof Symbol, Symbol.asyncIterator)
function Old(this: any) {}
Old.prototype[a] = function () { return "inherited" }
log(new (Old as any)()[a](), (Plain as any)[Symbol.hasInstance](new Plain()), (Plain as any)[Symbol.hasInstance](1))
const { [a]: taken, ...others } = { [a]: 1, [b]: 2, z: 3 } as any
log(taken, others, Reflect_keys(others))
function Reflect_keys(value: any) { return [...Object.getOwnPropertyNames(value), ...Object.getOwnPropertySymbols(value)].length }
export {}
