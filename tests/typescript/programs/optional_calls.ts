const table = new Map<string, any>([["a", { name: "A", next: { f(x: any) { return [this.v, x] }, v: 7 } }]])
const known = (name: any): any => table.get(name)
function twice(x: any) { return x === undefined ? undefined : { x: x * 2 } }
const maybe = () => "called", nothing: any = undefined
function inner(name: any) {
  const local = (n: any) => known(n), other = (n: any) => local(n)?.next
  return [local(name)?.name, other(name)?.f(1), other?.(name)?.v, local?.("zz")]
}
console.log(known("a")?.name, known("b")?.name, known("a")?.next.f?.(5), known("a")?.next.g?.(5), twice(4)?.x, twice(undefined)?.x.y.z)
console.log(maybe?.(), nothing?.(), nothing?.a.b.c(), inner("a"), inner("b"))
console.log(Object.keys({ a: 1 })?.length, JSON.parse("[1,2]")?.[1], Math.max(1, 2)?.toFixed(1), "abc".slice(1)?.toUpperCase?.(), [1, 2].map(x => x + 1)?.[0], Array.isArray?.([]), String(5)?.length)
console.log(known("a"), new Date(0)?.getTime(), (known("a")?.next).v)
export { maybe }
