# mailbox: the five formats, their messages and flags, and conversions between them.
import email.message, io, mailbox, os, tempfile, time

root = tempfile.mkdtemp()


def show(call, *arguments):
    try:
        print(call(*arguments))
    except Exception as error:
        print(type(error).__name__, str(error).replace(root, "ROOT"))


def remove_again(box, key):
    # A Maildir's keys hold the time and the process.
    try:
        box.remove(key)
    except KeyError as error:
        return error.args == (f"No message with key: {key!r}",) or error.args[0].replace(str(key), "KEY")


def letter(subject, body="line one\nFrom the start\n"):
    m = email.message.Message(); m["Subject"] = subject; m["From"] = "a@example.com"; m.set_payload(body); return m


for kind, name in ((mailbox.mbox, "mbox"), (mailbox.MMDF, "mmdf"), (mailbox.Babyl, "babyl"), (mailbox.MH, "mh"), (mailbox.Maildir, "maildir")):
    box = kind(os.path.join(root, name)); box.lock() if name != "maildir" else None
    keys = [box.add(letter("one")), box.add("Subject: two\n\ntext\n"), box.add(b"Subject: three\n\nbytes\n"), box.add(io.BytesIO(b"Subject: four\n\nfile\n"))]
    box.flush(); print(name, len(box), [type(k).__name__ for k in keys], sorted(m["subject"] for m in box))
    first = box[keys[0]]; print(type(first).__name__, first["from"], repr(first.get_payload()), keys[0] in box, box.get("nothing"), box.get_string(keys[1]).splitlines(), box.get_bytes(keys[2])[:14])
    with box.get_file(keys[3]) as file:
        print(file.readline(), file.read())
    box[keys[1]] = letter("changed"); box.remove(keys[2]); box.discard(keys[2]); show(remove_again, box, keys[2]); show(box.__getitem__, "none")
    print(sorted(m["subject"] for m in box.values()), len(box.keys()), box.pop(keys[3])["subject"], len(box)); box.flush()
    box.unlock() if name != "maildir" else None
    box.close()
    again = kind(os.path.join(root, name), create=False); print(sorted(m["subject"] for m in again)); again.clear(); print(len(again)); again.close()
show(lambda: mailbox.mbox(os.path.join(root, "absent"), create=False))
m = mailbox.MaildirMessage(letter("flags")); m.set_flags("SR"); m.add_flag("F"); m.remove_flag("R"); m.set_subdir("cur"); print(m.get_flags(), m.get_subdir(), m.get_info()); m.set_date(1000.5); print(m.get_date())
for kind in (mailbox.mboxMessage, mailbox.MMDFMessage, mailbox.MHMessage, mailbox.BabylMessage, mailbox.MaildirMessage):
    n = kind(m); print(kind.__name__, n.get_flags() if hasattr(n, "get_flags") else n.get_sequences() if hasattr(n, "get_sequences") else n.get_labels(), n["subject"])
    back = mailbox.MaildirMessage(n); print(back.get_flags(), back.get_subdir())
f = mailbox.mboxMessage(); f.set_from("me@example.com", time.gmtime(0)); f.set_flags("RO"); print(f.get_from(), f["status"], f.get_flags()); f.add_flag("D"); print(f["x-status"], f.get_flags())
mh = mailbox.MH(os.path.join(root, "mh2")); a, b, c = (mh.add(letter(str(i))) for i in range(3)); mh.set_sequences({"unseen": [1, 2, 3], "odd": [1, 3]}); print(mh.get_sequences(), mh.add_folder("inner") is not None, mh.list_folders()); mh.remove(b); mh.pack(); print(mh.keys(), mh.get_sequences()); mh.remove_folder("inner"); print(mh.list_folders()); show(mh.get_folder, "inner")
d = mailbox.Maildir(os.path.join(root, "md2")); sub = d.add_folder("work"); sub.add(letter("in folder")); print(d.list_folders(), len(d.get_folder("work"))); key = d.add(m); d.set_flags(key, "T"); print(d.get_flags(key), d.get_info(key)); show(d.remove_folder, "work"); d.clean()
print(issubclass(mailbox.NoSuchMailboxError, mailbox.Error), len(mailbox.__all__))
