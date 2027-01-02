// Methods with `async` in an object literal have their own names, and `async` is a name like any other.
const key = "made"
const all: any = {
  async one() { return 1 },
  async *two() { yield 2 },
  async [key + "Up"]() { return 3 },
  async "four"() { return 4 },
  async 5() { return 5 },
  *six() { yield 6 },
  async: 7,
}
console.log(Object.keys(all).join(), all.one.name, all.two.name, all.madeUp.name, all.four.name, all[5].name)
const other: any = { async() { return 8 }, get get() { return 9 } }
console.log(Object.keys(other).join(), other.async(), other.get)
async function run() {
  const found = [await all.one(), await all.madeUp(), await all.four(), await all[5](), all.six().next().value, all.async]
  for await (const value of all.two()) found.push(value)
  console.log(found.join())
}
run()
export {}
