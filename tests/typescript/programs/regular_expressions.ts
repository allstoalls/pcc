// Regular expressions: their grammar with its errors, and the methods of texts that use them.
const log = (...values: any[]) => console.log(...values)
log("a1b22c333".match(/\d+/g), "abc".match(/x/g), "abc".match("b"), "x.y".match("."), "abc".match(/(?<first>a)(?<second>z)?/))
for (const m of "k1=v1;k2=v2".matchAll(/(?<key>\w+)=(?<value>\w+)/g)) log(m.index, m[0], m.groups!.key, m.groups!.value)
log([..."aXbX".matchAll("X" as any)].map(m => m.index), "abc".search(/c/), "abc".search("z"), "abc".search(/^/))
for (const wrong of [() => "a".matchAll(/a/), () => "a".replaceAll(/a/, "b")]) try { wrong() } catch (error) { log(String(error)) }
log("John Smith".replace(/(\w+)\s(\w+)/, "$2, $1"), "aaa".replace(/a/g, "[$&$`$']"), "price".replace(/(?<p>p)/, "$<p>$<none>$$$1$2$01$10"))
log("a-b-c".replace(/-(\w)/g, (all, letter, at, text) => `${letter.toUpperCase()}${at}${text.length}`), "abc".replace(/(?<x>b)/, (...all: any[]) => JSON.stringify(all[all.length - 1])))
log("a, b ,c".split(/\s*,\s*/), "abc".split(/(b)/), "abc".split(/(?:)/), "aXbXc".split(/x/i, 2), "".split(/a/), "".split(/(?:)/), "ab".split(/(x)?/))
log("aBc".replaceAll(/[a-z]/g, "*"), "x".replace(/x/, "$"), "x".replace(/x/, "a$"), "x".replace(/y/, "z"), "tel".replace(/(t)(e)(l)/, "$3$2$1$4"))
const named = /(?<year>\d{4})-(?<month>\d\d)/u.exec("on 2024-05")!
log(named.groups!.year, named.index, named.length, Object.keys(named.groups!), /\k<a>(?<a>x)/.test("x"), /(?<a>.)\k<a>/.exec("abb")!.index)
const indices = (/a(?<mid>b)?(c)/d as any).exec("xacabc")
log(indices.indices[0], indices.indices[1], indices.indices.groups.mid, /b/gimsuyd.flags)
log("\u{1F600}x".match(/./u)![0].length, "\u{1F600}x".match(/./)![0].length, /^\u{1F600}$/u.test("\u{1F600}"), /\ud83d/.test("\u{1F600}"), /\ud83d/u.test("\u{1F600}"), /[^a]/gu.exec("\u{1F600}")![0].length, "\u{1F600}a".split(/(?:)/u).length)
log(String(new RegExp("/a/[/]\n")), new RegExp("").source, String(RegExp.prototype.toString.call(/a/g)), new RegExp(/a/g, "i").flags, new RegExp(/a/g).flags, `${/[/]\/x/}`)
for (const [pattern, flags] of [["(", ""], [")", ""], ["a**", ""], ["[b-a]", ""], ["[a", ""], ["\\", ""], ["a{2,1}", ""], ["(?<1>a)", ""], ["(?<a>.)(?<a>.)", ""], ["(?<a>.)\\k<b>", ""], ["(?<a>.)\\k", ""], ["{1}", ""], ["?", ""], ["(?a)", ""],
  ["\\1", "u"], ["{", "u"], ["}", "u"], ["]", "u"], ["\\-", "u"], ["a{1", "u"], ["[\\d-a]", "u"], ["\\u{110000}", "u"], ["\\u12", "u"], ["\\x1", "u"], ["\\c", "u"], ["\\01", "u"], ["(?=a)*", "u"], ["(?<=a)*", ""], ["a", "gg"], ["a", "x"], ["(a", "gi"],
  ["^*", ""], ["\\b+", ""], ["{1}", "u"], ["a{", "u"], ["a{1}{2}", ""], ["(?!a)+", ""], ["(?<!a){2}", ""], ["(?<!a){", ""], ["^{2}", ""], ["\\u{1", "u"], ["\\k<a", "u"], ["(?<a", ""], ["\\2(a)", "u"], ["[\\1]", "u"], ["(?<a-b>.)", ""], ["(?i:a)", ""], ["a{2}?", ""], ["a???", ""]])
  try { new RegExp(pattern, flags); log("fine", pattern) } catch (error) { log(String(error)) }
log(/a{,2}/.test("a{,2}"), /\c/.test("\\c"), /\cA/.test("\x01"), /[\c_]/.test("\x1f"), /\8/.test("8"), /\101/.test("A"), /x{1/.test("x{1"), /a]/.test("a]"), /\k/.test("k"), /[\b]/.test("\b"), /(?=a)*b/.test("b"), /\0/.test("\0"), /\u{2}/.test("uu"))
const g = /a/g, y = /a/y
log(g.test("ba"), g.lastIndex, g.test("ba"), g.lastIndex, y.test("ba"), (y.lastIndex = 1, y.test("ba")), y.lastIndex, Object.keys(g), g)
g.lastIndex = 5; log("aaa".replace(g, "b"), g.lastIndex, "xay".search(g), Object.prototype.toString.call(g), typeof g, [/x/g, { r: /y/i }], JSON.stringify({ r: /y/ }))
log(/^[\w.+-]+@[\w-]+\.[\w.]+$/.test("first.last+tag@example.co"), /(a+)+$/.test("aaaaaaaaaaaaaaaaaaaa"), /^(?:(\d+)|(\w+))*$/.exec("12ab34"), /(?:(a)|b)*/.exec("ab"), /(z)((a+)?(b+)?(c))*/.exec("zaacbbbcac"))
log(/é/i.test("é"), /[à-ü]+/.exec("naïve")![0], /\w/i.test("é"), /\bfoo\b/i.test("a FOO!"), /[^\W_]+/i.exec("__Ab1_")![0], /straße/i.test("STRAßE"), /(a)\1/i.test("aA"))
class Sub extends RegExp {}
const more: any = /a/g; more.extra = 1
log(more, new Sub("x"), [new Sub("x")], new Sub("x").test("x"))
const reader = { [Symbol.replace]: (text: string, by: string) => `${text}|${by}`, [Symbol.split]: (text: string) => [text, "own"], [Symbol.match]: () => "matched", [Symbol.search]: () => 42 } as any
log("t".replace(reader, "b"), "t".split(reader), "t".match(reader), "t".search(reader), "a.b.c".split("."), "a.a".replace("a", "$&$&"))
export {}
