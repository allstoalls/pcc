"""ftplib, poplib, imaplib and smtplib against small servers of the program's
own, run by CPython and by pcc."""
import email.message
import ftplib
import imaplib
import io
import poplib
import smtplib
import socket
import threading


def attempt(function, *args, **kwargs):
    try:
        return function(*args, **kwargs)
    except Exception as error:
        return type(error).__name__, str(error)


class Server:
    """Answers each line of a client from a table by its first word. An answer
    may be a function of the server and the line."""

    def __init__(self, greeting, answers):
        self.greeting = greeting
        self.answers = answers
        self.lines = []
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.thread = threading.Thread(target=self.run)
        self.thread.start()

    def run(self):
        connection, _ = self.listener.accept()
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_OOBINLINE, 1)  # for ftplib's abort()
        with connection, connection.makefile("rwb") as self.file:
            self.send(self.greeting)
            for line in self.file:
                line = line.rstrip(b"\r\n")
                self.lines.append(self.shown(line))
                answer = self.answer(line)
                if callable(answer):
                    answer = answer(self, line)
                if answer is None:
                    break
                self.send(answer)

    def answer(self, line):
        return self.answers.get(line.split(b" ")[0].upper().decode(), b"500 unknown\r\n")

    def shown(self, line):
        return line

    def send(self, data):
        self.file.write(data)
        self.file.flush()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.thread.join()
        self.listener.close()
        print(self.lines)


# ------------------------------------------------------------------- ftplib

class FTPServer(Server):
    stored = b""

    def passive(self, line):
        self.data = socket.create_server(("127.0.0.1", 0))
        port = self.data.getsockname()[1]
        if line == b"EPSV":
            return b"229 Entering (|||%d|)\r\n" % port
        return b"227 Entering (127,0,0,1,%d,%d)\r\n" % (port >> 8, port & 255)

    def give(self, content):
        self.send(b"150 here\r\n")
        connection, _ = self.data.accept()
        with connection:
            connection.sendall(content)
        self.data.close()
        return b"226 done\r\n"

    def take(self, line):
        self.send(b"150 go on\r\n")
        connection, _ = self.data.accept()
        with connection, connection.makefile("rb") as file:
            self.stored += file.read()
        self.data.close()
        return b"226 stored\r\n"


FTP = {
    "USER": b"331 password\r\n", "PASS": b"230-Welcome\r\n to all\r\n230 in\r\n", "PWD": b'257 "/a ""b""" here\r\n',
    "CWD": b"250 ok\r\n", "CDUP": b"250 up\r\n", "MKD": b'257 "/new" made\r\n', "RMD": b"250 gone\r\n",
    "DELE": b"550 no such file\r\n",
    "SIZE": b"213 12\r\n", "RNFR": b"350 go\r\n", "RNTO": b"250 ok\r\n", "TYPE": b"200 ok\r\n", "NOOP": b"200 ok\r\n",
    "PASV": FTPServer.passive, "EPSV": FTPServer.passive, "STOR": FTPServer.take, "APPE": FTPServer.take,
    "LIST": lambda server, line: server.give(b"first\r\nsecond\r\n"), "NLST": lambda server,
    line: server.give(b"a\r\nb\r\n"),
    "RETR": lambda server, line: server.give(b"binary\r\ncontent\xe9"), "REST": b"350 ok\r\n",
    "MLSD": lambda server, line: server.give(b"type=file;size=5; name one\r\ntype=dir; sub\r\n"),
    "OPTS": b"200 ok\r\n", "SITE": b"999\r\n", "ABOR": b"226 aborted\r\n",
    "QUIT": lambda server, line: server.send(b"221 bye\r\n"),
}


def ftp():
    with FTPServer(b"220 ready\r\n", FTP) as server:
        with ftplib.FTP(encoding="latin-1") as client:
            print(client.connect("127.0.0.1", server.port, timeout=10), client.getwelcome())
            print(client.login("user", "secret"), client.pwd(), client.cwd("dir"), client.cwd(".."), client.mkd("new"))
            lines = []
            print(client.retrlines("LIST", lines.append), lines, client.nlst("dir"))
            blocks = []
            print(client.retrbinary("RETR name", blocks.append, blocksize=4), b"".join(blocks),
                  client.retrbinary("RETR x", len, rest=5))
            print(client.storbinary("STOR name", io.BytesIO(b"data" * 5), 7, len),
                  client.storlines("APPE name", io.BytesIO(b"one\ntwo")))
            print(server.stored, client.size("name"), client.rename("a", "b"), client.rmd("x"))
            print(list(client.mlsd(facts=["type", "size"])), attempt(client.delete, "none"),
                  attempt(client.sendcmd, "SITE x"))
            print(attempt(client.sendcmd, "BAD\r\nLINE"), attempt(client.voidcmd, "UNKNOWN"), client.abort())
            client.set_pasv(True)
            client.af = socket.AF_INET6
            print(client.nlst())
            print(client.quit(), client.sock)
    print(ftplib.parse257('257 "/x""y" z'), ftplib.parse227("227 (1,2,3,4,5,6)"),
          attempt(ftplib.parse229, "229 (|||x|)", ("h", 1)))
    print(ftplib.FTP_TLS.ssl_version if hasattr(ftplib.FTP_TLS, "ssl_version") else None, ftplib.all_errors[:2])


# ------------------------------------------------------------------- poplib

POP = {
    "USER": b"+OK who\r\n", "PASS": b"+OK in\r\n", "STAT": b"+OK 2 320\r\n", "NOOP": b"+OK\r\n", "RSET": b"+OK\r\n",
    "DELE": b"-ERR no such message\r\n",
    "RETR": b"+OK follows\r\nSubject: x\r\n\r\n..dots\r\nend\r\n.\r\n", "TOP": b"+OK\r\nSubject: x\r\n\r\n.\r\n",
    "RPOP": b"+OK\r\n",
    "CAPA": b"+OK\r\nTOP\r\nSASL PLAIN CRAM\r\n.\r\n", "UTF8": b"+OK\r\n", "APOP": b"+OK\r\n",
    "LIST": lambda server, line: b"+OK 2 120\r\n" if b" " in line else b"+OK\r\n1 200\r\n2 120\r\n.\r\n",
    "UIDL": lambda server, line: b"+OK 1 abc\r\n" if b" " in line else b"+OK\r\n1 abc\r\n2 def\r\n.\r\n",
    "QUIT": lambda server, line: server.send(b"+OK bye\r\n"),
}


def pop():
    with Server(b"+OK ready <1.2@host>\r\n", POP) as server:
        client = poplib.POP3("127.0.0.1", server.port, timeout=10)
        print(client.getwelcome(), client.user("me"), client.pass_("secret"), client.stat(), client.list(),
              client.list(2))
        print(client.retr(1), client.top(1, 0), client.uidl(), client.uidl(1), client.capa(), client.noop(),
              client.rset())
        print(attempt(client.dele, 5), client.apop("me", "secret"), client.utf8(), client.rpop("me"))
        print(client.quit())


# ------------------------------------------------------------------ imaplib

class IMAPServer(Server):
    def shown(self, line):
        return line.partition(b" ")[2]  # without the random tag

    def answer(self, line):
        tag, _, rest = line.partition(b" ")
        self.tag = tag
        word = rest.split(b" ")[0].upper().decode()
        if word == "UID":
            word += rest.split(b" ")[1].decode()
        answer = IMAP.get(word)
        if answer is None:
            return tag + b" BAD unknown\r\n"
        if callable(answer):
            return answer
        return answer + tag + b" OK " + word.encode() + b" completed\r\n"

    def append(self, line):
        size = int(line[line.index(b"{") + 1:-1])
        self.send(b"+ go on\r\n")
        self.lines.append(self.file.read(size + 2))
        return self.tag + b" OK [APPENDUID 1 2] done\r\n"

    def idle(self, line):
        self.send(b"+ idling\r\n* 3 EXISTS\r\n")
        self.lines.append(self.file.readline())
        return self.tag + b" OK IDLE completed\r\n"

    def logout(self, line):
        self.send(b"* BYE leaving\r\n" + self.tag + b" OK LOGOUT completed\r\n")


IMAP = {
    "CAPABILITY": b"* CAPABILITY IMAP4rev1 IDLE UNSELECT\r\n", "LOGIN": b"", "NOOP": b"* 5 EXPUNGE\r\n", "CLOSE": b"",
    "CREATE": b"",
    "LIST": b'* LIST (\\HasNoChildren) "/" INBOX\r\n* LIST () "/" {4}\r\nname\r\n',
    "SELECT": b"* 2 EXISTS\r\n* 1 RECENT\r\n* FLAGS (\\Seen)\r\n",
    "SEARCH": b"* SEARCH 1 2\r\n", "FETCH": b"* 1 FETCH (FLAGS (\\Seen) BODY[] {5}\r\nhello)\r\n",
    "STORE": b"* 1 FETCH (FLAGS ())\r\n",
    "STATUS": b"* STATUS INBOX (MESSAGES 2)\r\n", "EXPUNGE": b"* 1 EXPUNGE\r\n", "UIDSEARCH": b"* SEARCH 7\r\n",
    "APPEND": IMAPServer.append, "IDLE": IMAPServer.idle, "LOGOUT": IMAPServer.logout, "UNSELECT": b"",
}


def imap():
    with IMAPServer(b"* OK ready\r\n", {}) as server:
        with imaplib.IMAP4("127.0.0.1", server.port, timeout=10) as client:
            print(client.welcome, client.capabilities, client.state, client.PROTOCOL_VERSION)
            print(client.login("me", 'pass"word'), client.state, client.list(), client.select(), client.state)
            print(client.search(None, "ALL"), client.fetch("1", "(FLAGS BODY[])"),
                  client.store("1", "-FLAGS", "\\Seen"))
            print(client.status("INBOX", "(MESSAGES)"), client.uid("SEARCH", "ALL"), client.noop(),
                  client.response("EXPUNGE"))
            print(client.append("INBOX", None, imaplib.Time2Internaldate('"01-Jan-2020 00:00:00 +0000"'), b"line\nend"))
            print(client.recent(), attempt(client.uid, "WRONG"), attempt(client.delete, "x"),
                  attempt(client.proxyauth, "x"))
            with client.idle(duration=5) as idler:
                print(next(idler))
            print(client.unselect(), client.state, attempt(client.search, None, "ALL"))
    print(imaplib.ParseFlags(b"1 (FLAGS (\\Seen a))"), imaplib.Int2AP(1000),
          imaplib.Internaldate2tuple(b'1 (INTERNALDATE "01-Jan-2020 00:00:00 +0000")') is not None)


# ------------------------------------------------------------------ smtplib

class SMTPServer(Server):
    def data(self, line):
        self.send(b"354 go\r\n")
        lines = []
        while (text := self.file.readline()) != b".\r\n":
            lines.append(text)
        self.lines.append(b"".join(lines))
        return b"250 taken\r\n"

    def recipient(self, line):
        return b"550 nobody\r\n" if b"nobody" in line else b"250 ok\r\n"

    def login(self, line):
        if line.startswith(b"AUTH PLAIN"):
            return b"535 no\r\n"
        self.send(b"334 PDEyMz4=\r\n")
        self.lines.append(self.file.readline())
        return b"235 in\r\n"


SMTP = {
    "EHLO": b"250-host\r\n250-SIZE 1000\r\n250-8BITMIME\r\n250-SMTPUTF8\r\n250 AUTH CRAM-MD5 PLAIN\r\n",
    "HELO": b"250 host\r\n", "NOOP": b"250 ok\r\n",
    "MAIL": b"250 ok\r\n", "RCPT": SMTPServer.recipient, "DATA": SMTPServer.data, "RSET": b"250 ok\r\n",
    "VRFY": b"252 maybe\r\n", "HELP": b"214 help\r\n",
    "AUTH": SMTPServer.login, "QUIT": lambda server, line: server.send(b"221 bye\r\n"),
}


def smtp():
    with SMTPServer(b"220 host ready\r\n", SMTP) as server:
        with smtplib.SMTP("127.0.0.1", server.port, local_hostname="here", timeout=10) as client:
            print(client.ehlo(), client.esmtp_features, client.has_extn("size"), client.login("me", "secret"))
            print(client.sendmail("a@x", ["b@x", "nobody@x"], "Subject: x\n\n.dot\nend"))
            print(attempt(client.sendmail, "a@x", "nobody@x", "text"), client.verify("me"), client.help(),
                  client.noop())
            message = email.message.EmailMessage()
            message["Subject"], message["From"] = "caf\u00e9", "a@x"
            message["To"], message["Bcc"] = "b@x, C <c@x>", "d@x"
            message.set_content("body \u00e9\n")
            print(client.send_message(message), attempt(client.starttls), attempt(client.docmd, "bad\r\nline"))
    with Server(b"554 closed\r\n", {}) as server:
        print(attempt(smtplib.SMTP, "127.0.0.1", server.port))
    print(smtplib.quoteaddr("Name <a@b>"), smtplib.quotedata(".x\ny"), smtplib.SMTPResponseException(5, "x").args)


ftp()
pop()
imap()
smtp()
