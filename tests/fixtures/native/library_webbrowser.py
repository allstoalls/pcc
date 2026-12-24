import webbrowser
class B(webbrowser.BaseBrowser):
    def open(self, url, new=0, autoraise=True): print("open", url, new); return True
webbrowser.register("mine", None, B("mine"), preferred=True)
print(webbrowser.get("mine").name, webbrowser.open("http://x/"), webbrowser.open_new_tab("http://y/"))
try: webbrowser.get("no such thing")
except webbrowser.Error as e: print(e)
