package main
import "internal/bytealg"
func check(s string, c byte, want int) {
    if bytealg.CountString(s,c)!=want {panic("CountString result")}
}
func main() {
    check("",0,0)
    check("a",97,1)
    check("abc",0,0)
    check("aaaa",97,4)
    check("ababa",97,3)
    check("\xff\x80\xff\x00",255,2)
    check("\xff\x80\xff\x00",0,1)
    check("é世界é",0xc3,2)
    check("x\xff\xffx"[1:3],255,2)
    check("00112233"[2:6],49,2)
    check("0123456789012345678901234567890123456789012345678901234567890123456789",57,7)
}
