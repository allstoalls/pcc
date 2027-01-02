const custom = Symbol.for("nodejs.util.inspect.custom")
class Box { value: any; constructor(value: any) { this.value = value } [custom](depth: any, options: any, inspect: any) { return depth < 0 ? "[Box]" : `Box<${inspect(this.value, options)}> ${depth} ${options.depth} ${typeof options.stylize}` } }
console.log(new Box(5), [new Box("text")], { a: { b: { c: new Box([1, 2]) } } }, new Box({ x: { y: { z: 1 } } }))
console.log({ deep: { er: { still: { more: new Box(1) } } } })
console.log({ [custom]() { return { plain: 1, list: [1, 2] } } }, { [custom]: 5, x: 1 }, { [custom]() { return 7 } }, { [custom]() { return null } }, { [custom]() { return this } })
console.log({ nested: { [custom]() { return { text: "x".repeat(60), other: "y".repeat(30) } } } })
console.log({ a: { b: { [custom]() { return "two\nlines" } } } }, [{ [custom]() { return [["x".repeat(50)], ["y".repeat(50)]] } }]); console.log("%s and %O", new Box(2), new Box(1)); console.log(Object.create({ [custom]() { return "inherited" } }))
export {}
