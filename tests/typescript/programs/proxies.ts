// A Proxy asks its handler, and the answers of the handler are checked against the target.
const show = (...v: any[]) => console.log(...v)
const fail = (f: () => any) => { try { show("no error", f()) } catch (e: any) { show(e.name + ": " + e.message) } }
// Without traps everything reaches the target.
const target: any = { a: 1, get twice() { return this.a * 2 }, set half(v: number) { this.a = v * 2 }, [Symbol.for("s")]: "symbol" }
const plain: any = new Proxy(target, {})
show(plain.a, plain.twice, plain[Symbol.for("s")], "a" in plain, "b" in plain, plain.missing); plain.b = 5; plain.half = 4; show(target.a, target.b, delete plain.b, "b" in target)
show(Object.keys(plain), Object.values(plain), Object.entries(plain).length, JSON.stringify(plain), { ...plain }.a, plain, typeof plain, String(plain), Object.getOwnPropertyNames(plain), Object.getOwnPropertySymbols(plain))
for (const name in plain) show("in", name)
show(Object.getPrototypeOf(plain) === Object.prototype, plain instanceof Object, Object.getOwnPropertyDescriptor(plain, "a"), plain.hasOwnProperty("a"), Object.prototype.propertyIsEnumerable.call(plain, "a"), Object.is(plain, target))
// Every trap with its arguments.
const log: any[] = []
const named = (key: any) => typeof key === "symbol" ? key.toString() : key
const all: ProxyHandler<any> = {}
for (const name of ["get", "set", "has", "deleteProperty", "ownKeys", "getOwnPropertyDescriptor", "defineProperty", "getPrototypeOf", "setPrototypeOf", "isExtensible", "preventExtensions"])
  (all as any)[name] = (...given: any[]) => { log.push([name, typeof given[1] === "object" ? "{}" : named(given[1])].join(" ")); return (Reflect as any)[name](...given) }
const inner: any = { x: 1, y: [2, 3] }, traced: any = new Proxy(inner, all)
const said = () => log.splice(0).join("; ")
traced.x; traced.x = 2; show(said()); traced.z = 3; show(said()); "x" in traced; delete traced.z; show(said()); Object.keys(traced); show(said()); ({ ...traced }); show(said())
JSON.stringify(traced); show(said()); Object.assign({}, traced); show(said()); Object.entries(traced); show(said()); for (const k in traced) k; said()
Object.defineProperty(traced, "w", { value: 1, configurable: true }); show(said()); Object.getPrototypeOf(traced); Object.isExtensible(traced); show(said()); traced instanceof Map; show(said())
Object.setPrototypeOf(traced, null); show(said(), Object.getPrototypeOf(inner)); Object.setPrototypeOf(traced, Object.prototype); Object.freeze(traced); show(said()); show(Object.isFrozen(traced), Object.isFrozen(inner)); show(said())
const { x, ...rest } = new Proxy({ x: 1, p: 2, q: 3 }, all) as any; show(x, rest); show(said())
// What a trap says.
const fixed: any = Object.defineProperty({}, "c", { value: 1 })
show(new Proxy({}, { get: (t, k, r) => [named(k), typeof r] } as any).foo, "q" in new Proxy({}, { has: () => true }), Object.keys(new Proxy({ a: 1, b: 2 }, { ownKeys: () => ["b", "a", "c"] })))
fail(() => new Proxy(fixed, { get: () => 2 }).c); fail(() => { new Proxy({}, { set: () => false } as any).k = 1 }); fail(() => { (new Proxy(fixed, { set: () => true }) as any).c = 3 })
fail(() => "c" in new Proxy(fixed, { has: () => false })); fail(() => delete (new Proxy({ v: 1 }, { deleteProperty: () => false }) as any).v); fail(() => delete (new Proxy(fixed, { deleteProperty: () => true }) as any).c)
fail(() => Object.keys(new Proxy(fixed, { ownKeys: () => [] }))); fail(() => Object.keys(new Proxy({}, { ownKeys: () => ["a", "a"] }))); fail(() => Object.keys(new Proxy({}, { ownKeys: () => [1 as any] })))
fail(() => Object.getOwnPropertyDescriptor(new Proxy(fixed, { getOwnPropertyDescriptor: () => undefined }), "c")); fail(() => Object.getOwnPropertyDescriptor(new Proxy({}, { getOwnPropertyDescriptor: () => 1 as any }), "c"))
fail(() => Object.getOwnPropertyDescriptor(new Proxy({}, { getOwnPropertyDescriptor: () => ({ value: 1 }) }), "c")); show(Object.getOwnPropertyDescriptor(new Proxy({}, { getOwnPropertyDescriptor: () => ({ value: 1, configurable: true }) }), "c"))
fail(() => Object.defineProperty(new Proxy({}, { defineProperty: () => false }), "c", { value: 1 })); show(Reflect.defineProperty(new Proxy({}, { defineProperty: () => false }), "c", { value: 1 }))
fail(() => Object.getPrototypeOf(new Proxy({}, { getPrototypeOf: () => 1 as any }))); fail(() => Object.setPrototypeOf(new Proxy({}, { setPrototypeOf: () => false }), null)); fail(() => Object.isExtensible(new Proxy({}, { isExtensible: () => false }))); fail(() => Object.preventExtensions(new Proxy({}, { preventExtensions: () => false }))); fail(() => Object.preventExtensions(new Proxy({}, { preventExtensions: () => true })))
fail(() => (new Proxy({}, { get: 5 as any }) as any).a); fail(() => new Proxy(1 as any, {})); fail(() => (Proxy as any)({}, {}))
// The receiver of accessors, and a proxy of a proxy.
class Counter { #n = 1; label = "L"; get own() { return this.label } bump() { return this.label + "!" } read() { return this.#n } }
const counter = new Proxy(new Counter(), { get: (t, k, r) => k === "label" ? "proxied" : Reflect.get(t, k, r) })
show(counter.own, counter.bump(), counter instanceof Counter, counter); fail(() => counter.read())
const twice = new Proxy(new Proxy({ v: 1 } as any, { get: (t, k, r) => k === "v" ? t.v + 1 : Reflect.get(t, k, r) }), { get: (t, k, r) => k === "v" ? t.v * 10 : Reflect.get(t, k, r) }); show(twice.v, twice)
// Arrays.
const list: any = new Proxy([3, 1, 2], {}); show(Array.isArray(list), list.length, [...list], list[1], JSON.stringify({ list }), list, Object.prototype.toString.call(list), list instanceof Array); list[3] = 9; list.length = 2; show(Array.from(list))
const pair: any = new Proxy([] as any[], { get(e: any, s: any) { if (s === "0") return "key"; e[0] = "key"; e[1] = "value"; return e[s] }, set(e, s, i) { if (s !== "1") throw new TypeError("prop must be 1"); show("set", s, i); return true } }); show(pair[0], pair[1]); pair[1] = 7; fail(() => { pair[0] = 1 })
// Revocation, weak keys and Reflect.
const { proxy, revoke } = Proxy.revocable({ r: 1 } as any, {}); show(proxy.r); revoke(); revoke(); fail(() => proxy.r); fail(() => Object.keys(proxy)); fail(() => Array.isArray(proxy)); show(typeof proxy)
const weak = new WeakMap([[plain, "kept"]]), set = new Set([plain]); show(weak.get(plain), weak.has(target), set.has(plain), set.has(target))
const o: any = { get g() { return 1 } }, sealed = Object.freeze({ f: 1 }); show(Reflect.set(o, "n", 1), Reflect.set(o, "g", 1), Reflect.set(sealed, "f", 2), Reflect.set(o, "n", 2, { n: 1 }), o.n, Reflect.defineProperty(sealed, "f", { value: 3 }), Reflect.isExtensible(sealed), Reflect.preventExtensions({}), Reflect.setPrototypeOf(sealed, {}), Reflect.getOwnPropertyDescriptor(o, "n"), Reflect.set([1], 0, 5), Reflect.deleteProperty(sealed, "f"))
const receiver: any = {}; Reflect.set({ set s(v: any) { (this as any).got = v } }, "s", 4, receiver); show(receiver, Reflect.get({ get s() { return (this as any).got } }, "s", receiver))
// Immutable settings, the way a library does it.
const settings: any = new Proxy(Object.freeze({ port: 1, deep: Object.freeze({ a: 1 }) }), { set(t, name) { throw Error(`Can not ${Reflect.has(t, name) ? "update" : "add"} "${String(name)}"`) } })
const holder: any = {}; Object.defineProperty(holder, "settings", { value: settings, writable: false, configurable: false }); Object.preventExtensions(holder.settings); show(holder.settings.port, holder.settings.deep); fail(() => { holder.settings.port = 2 }); fail(() => { holder.settings.other = 2 })
export {}
class Base { } class Derived extends Base { }
const derived: any = new Proxy(new Derived(), {}); show(derived instanceof Base, derived instanceof Map, new Proxy(new Map(), {}) instanceof Map, new Proxy({}, { getPrototypeOf: () => Array.prototype }) instanceof Array, new Proxy({}, { getPrototypeOf: () => null }) instanceof Object, new Proxy(new TypeError("t"), {}) instanceof Error)
