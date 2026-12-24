import email, email.message, email.utils, email.policy
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.header import Header, decode_header
m = email.message_from_string("From: A <a@b.c>\nTo: x@y, Z <z@w>\nSubject: =?utf-8?q?caf=C3=A9?=\nContent-Type: text/plain; charset=utf-8\n\nbody\nline\n")
print(m["from"], m.get_content_type(), m.get_payload(), decode_header(m["subject"]), m.keys(), email.utils.getaddresses(m.get_all("to")))
t = MIMEMultipart("alternative", boundary="XX"); t["Subject"] = Header("é t", "utf-8"); t.attach(MIMEText("plain é")); t.attach(MIMEText("<b>", "html")); print(t.as_string())
for part in email.message_from_string(t.as_string()).walk(): print(part.get_content_type(), part.get_payload(decode=True))
print(email.utils.parsedate_tz("Mon, 20 Nov 1995 19:12:08 -0500"), email.utils.formatdate(0), email.utils.parseaddr("X <x@y>"), email.utils.quote('a"b'))
