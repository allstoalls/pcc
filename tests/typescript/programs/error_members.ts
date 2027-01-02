// The own properties of an error are writable and configurable, and only those that were assigned are enumerable.
const shown = (value: any, key: string) => JSON.stringify(Object.getOwnPropertyDescriptor(value, key))
const plain: any = new Error("first", { cause: 1 })
console.log(shown(plain, "message"), shown(plain, "cause"))
Object.defineProperty(plain, "message", { value: "second", enumerable: false, configurable: true, writable: true })
console.log(plain.message, delete plain.cause, "cause" in plain)
console.log(delete plain.message, JSON.stringify(plain.message), shown(plain, "message"))
plain.message = "third"; plain.name = "Own"
console.log(shown(plain, "message"), shown(plain, "name"), Object.keys(plain).join())
const many: any = new AggregateError([1, 2], "all")
console.log(shown(many, "errors"), delete many.errors, many.errors)
class Typed extends Error {
  constructor(text: string) { super(text); Object.defineProperty(this, "message", { value: `<${text}>`, configurable: true }) }
}
console.log(new Typed("x").message, shown(new Typed("x"), "message"))
export {}
