const s = "Hello, W\u00f6rld"
console.log(s.length, s[1], s[99], s.charAt(4), s.charCodeAt(8), s.at(-1), s.indexOf("o"), s.lastIndexOf("o"), s.includes("W\u00f6"))
console.log(s.slice(-5), s.slice(1, 3), s.substring(5, 2), s.slice(3, 1) === "", "abc".indexOf("", 10), "abcabc".indexOf("c", 3))
console.log("a,b,,c".split(",").join("|"), "abc".split("").join("-"), "abc".split().length, "a b c".split(" ", 2).join())
console.log("abc".toUpperCase(), "ABC".toLowerCase(), "  x ".trim() + "|", "  x ".trimStart() + "|", "  x ".trimEnd() + "|")
console.log("abc".padStart(5, "12"), "abc".padEnd(5) + "|", "ab".repeat(3), "abc".startsWith("b", 1), "abc".endsWith("bc"))
console.log("a-b-c".replace("-", "+"), "a-b-c".replaceAll("-", "+"), "abc".replace("b", x => x + x), "abc".replace("b", "[$&$$]"))

// Two code units make one character beyond the first 65536.
const smile = "x\u{1f600}y"
console.log(smile, smile.length, smile.codePointAt(1), smile.charCodeAt(1), [...smile].length, smile.split("").length)
console.log(String.fromCodePoint(128512), String.fromCharCode(72, 105), "lone \ud83d end", smile > "z")

console.log(`a${1 + 1}b${"c"}d${true}${null}${undefined}${[1, 2]}`, `line
two`, "tab\tq\"\u0041\x42")
console.log("a" + 1 + 2, 1 + 2 + "a", true + 1 as any, null + 1, undefined + 1, "a" + null, [] + 1 as any, 1 + [2] as any)
console.log(String(12), String(null), String([1, [2, 3]]), String({}), "" + {}, [1] + [2] as any, "concat".concat("a", 1 as any))
console.log("b" > "a", "a" < "B", "abc" < "abd", "" < "a", "ab" === "a" + "b", typeof ("a" + 1))
let built = ""
for (let i = 0; i < 12; i++) built += i
const key = "length"
console.log(built, built[key], "four"["2"], "x"["toString"]())
switch ("b" + "c") {
  case "bc": console.log("same text"); break
  default: console.log("wrong")
}
export {}
