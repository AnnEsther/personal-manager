"""Gmail access: reads your own sent mail with IMAP, sends only to you with SMTP.

The only change it makes to your mailbox is filing a conversation it has finished with under a label, out of the
inbox (Gmail's version of moving it to a folder). It never deletes email."""
import email
import email.policy
import email.utils
import imaplib
import re
import smtplib
import ssl
import time
from email.message import EmailMessage
from html.parser import HTMLParser

IMAP_HOST = "imap.gmail.com"
SMTP_HOST = "smtp.gmail.com"
FETCH_BYTES = 300_000  # enough for the text without downloading large attachments


class MailError(Exception):
    pass


class _Text(HTMLParser):
    BLOCKS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"}

    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "title"):
            self.skip += 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "title") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def html_to_text(html):
    parser = _Text()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)


def tidy(text):
    # Marketing mail pads its preview with invisible characters.
    text = re.sub("[\u200b-\u200f\u2060\ufeff\u00ad\u034f]", "", text).replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text.replace("\r\n", "\n"))
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def body_text(msg):
    for kind in ("plain", "html"):
        try:
            part = msg.get_body(preferencelist=(kind,))
            if part is None:
                continue
            content = part.get_content()
        except (LookupError, ValueError, KeyError, AttributeError, TypeError):
            continue
        if isinstance(content, bytes):
            content = content.decode("utf-8", "replace")
        text = tidy(html_to_text(content) if kind == "html" else content)
        if text:
            return text
    return ""


def _header(msg, name):
    try:
        return str(msg.get(name, "") or "")
    except Exception:  # malformed headers can fail in many ways inside the email package
        return ""


def parse_message(raw):
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    name, address = email.utils.parseaddr(_header(msg, "From"))
    return {
        "from_name": name or address,
        "from_addr": address.lower(),
        "subject": re.sub(r"\s+", " ", _header(msg, "Subject")).strip() or "(no subject)",
        "date": _header(msg, "Date"),
        "message_id": _header(msg, "Message-ID").strip(),
        "bulk": bool(_header(msg, "List-Unsubscribe") or _header(msg, "List-Id")
                     or _header(msg, "Precedence").lower() in ("bulk", "list")),
        "body": body_text(msg),
    }


class Gmail:
    def __init__(self, address, password):
        self.address, self._password = address, password
        self.imap = None

    def __enter__(self):
        self.imap = imaplib.IMAP4_SSL(IMAP_HOST, ssl_context=ssl.create_default_context(), timeout=60)
        try:
            self.imap.login(self.address, self._password)
            self._find_folders()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc):
        try:
            self.imap.logout()
        except (OSError, imaplib.IMAP4.error):
            pass

    def _ok(self, response, what):
        status, data = response
        if status != "OK":
            raise MailError(f"Gmail refused to {what}.")
        return data

    def _find_folders(self):
        # Folder names depend on the account's language, so use Gmail's flags.
        self.folders = {"inbox": "INBOX"}
        for line in self._ok(self.imap.list(), "list folders"):
            m = re.match(rb'\((.*?)\) (?:"[^"]*"|NIL) (.+)$', line or b"")
            if m:
                for key, flag in (("sent", b"\\Sent"), ("all", b"\\All")):
                    if flag in m[1].split():
                        self.folders[key] = m[2].decode("ascii")
        if "sent" not in self.folders:
            raise MailError(
                "Gmail is hiding the Sent folder. In Gmail settings > Labels, tick 'Show in IMAP' for Sent Mail."
            )

    def _select(self, key):
        self._ok(self.imap.select(self.folders[key], readonly=True), f"open {key}")

    def _search(self, *criteria):
        data = self._ok(self.imap.uid("SEARCH", *criteria), "search")
        return [int(u) for u in (data[0] or b"").split()]

    def _raw(self, uid):
        data = self._ok(self.imap.uid("FETCH", str(uid), f"(BODY.PEEK[]<0.{FETCH_BYTES}>)"), "read an email")
        return next((item[1] for item in data if isinstance(item, tuple)), b"")

    def _ids(self, uid):
        for line in self._ok(self.imap.uid("FETCH", str(uid), "(X-GM-MSGID X-GM-THRID)"), "read an email"):
            m = re.search(rb"X-GM-MSGID (\d+)", line or b""), re.search(rb"X-GM-THRID (\d+)", line or b"")
            if all(m):
                return m[0][1].decode(), m[1][1].decode()
        return None

    def locate_sent(self, message_id):
        """Finds an email this program sent. Returns (gmid, thrid) or None."""
        self._select("sent")
        bare = message_id.strip("<>")
        for query in (("X-GM-RAW", f'"rfc822msgid:{bare}"'),
                      ("HEADER", "X-Google-Original-Message-ID", f'"{bare}"')):
            uids = self._search(*query)
            if uids:
                return self._ids(uids[-1])
        return None

    def own_replies(self, thrid, code):
        """Emails the owner sent in this thread or with this code in the subject, oldest first, as (gmid, body, date).

        Only Gmail puts mail in Sent, so nobody else's email can appear here.
        """
        self._select("sent")
        in_thread = set(self._search("X-GM-THRID", thrid))
        found = []
        for uid in sorted(in_thread | set(self._search("X-GM-RAW", f'"subject:{code}"'))):
            mail = parse_message(self._raw(uid))
            if uid in in_thread or code in mail["subject"].split():
                found.append((self._ids(uid)[0], mail["body"], mail["date"]))
        return found

    def file_away(self, gmids, label):
        """Puts the conversations these emails are in under the label and out of the inbox. Returns the ones filed.

        Gmail keeps each email in Sent and All Mail as well, so replies can still be found afterwards.
        """
        if "all" not in self.folders:
            raise MailError("Gmail is hiding All Mail. In Gmail settings > Labels, tick 'Show in IMAP' for All Mail.")
        name = '"' + label.replace("\\", "").replace('"', "") + '"'
        self.imap.create(name)  # fails harmlessly if the label is already there
        self._ok(self.imap.select(self.folders["all"]), "open All Mail")
        done = []
        for gmid in gmids:
            uids = self._search("X-GM-MSGID", str(gmid))
            if not uids:
                continue
            ids = self._ids(uids[-1])
            thread = self._search("X-GM-THRID", ids[1]) if ids else uids
            where = ",".join(map(str, thread))
            self._ok(self.imap.uid("STORE", where, "+X-GM-LABELS", f"({name})"), "label an email")
            self._ok(self.imap.uid("STORE", where, "-X-GM-LABELS", "(\\Inbox)"), "take an email out of the inbox")
            done.append(gmid)
        return done

    def send_to_self(self, subject, text, html, message_id, images=None, sender=""):
        msg = EmailMessage()
        msg["From"] = email.utils.formataddr((sender, self.address))
        msg["To"] = self.address
        msg["Subject"] = re.sub(r"\s+", " ", subject)
        msg["Date"] = email.utils.formatdate(localtime=True)
        msg["Message-ID"] = message_id
        msg.set_content(text)
        msg.add_alternative(html, subtype="html")
        page = msg.get_payload()[1]
        for name, data in (images or {}).items():
            page.add_related(data, "image", "png", cid=f"<{name}>", disposition="inline")
        with smtplib.SMTP_SSL(SMTP_HOST, 465, context=ssl.create_default_context(), timeout=60) as smtp:
            smtp.login(self.address, self._password)
            smtp.send_message(msg, from_addr=self.address, to_addrs=[self.address])

    def wait_for_sent(self, message_id, tries=6):
        for _ in range(tries):
            found = self.locate_sent(message_id)
            if found:
                return found
            time.sleep(5)
        return None
