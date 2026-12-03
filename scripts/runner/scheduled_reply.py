"""
One timed reply to a professor's message, sent only if the user has not already answered it.

data/scheduled_reply.json : {"id", "to", "send_at", "give_up_at", "body": [lines]}   times are IST.

Before sending it looks in the mailbox (read-only):
  * INBOX  for the professor's message (needed to reply in the same thread), and
  * Sent   (and our own BCC copy in INBOX) for anything we sent them after that message.
If we already answered: nothing is sent. If the mailbox cannot be checked: nothing is sent and an
alert is raised - a duplicate or out-of-thread reply is worse than a late one.
The outcome is recorded in runner_state.json under "scheduled_replies", so it happens at most once.
"""
import email
import imaplib
import json
import re
import ssl
from datetime import timezone
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

import send  # scripts/send.py (on sys.path)
from scripts.runner import state as S

MAX_CHECKS = 20                     # mailbox errors in a row before giving up


def load_job(path):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _header(value):
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:
        return value or ""


def _plain(msg):
    for part in msg.walk():
        if part.get_content_type() == "text/plain" and not part.get_filename():
            return part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
    return ""


class Mailbox:
    """Read-only IMAP look-ups."""

    def __init__(self, user, token, own_address):
        self.user, self.token, self.own = user, token, own_address.lower()

    def inspect(self, address):
        """-> (their latest message or None, True if we have sent them anything after it)."""
        ctx = ssl.create_default_context()
        ctx.set_ciphers("DEFAULT:AES256-GCM-SHA384")
        m = imaplib.IMAP4_SSL("imap.iitb.ac.in", 993, ssl_context=ctx, timeout=30)
        try:
            m.login(self.user, self.token)
            sent_folder = self._sent_folder(m)
            theirs = self._latest(m, "INBOX", "FROM", address)
            if theirs is None:
                return None, False
            mine = [self._latest(m, sent_folder, "TO", address),
                    self._latest(m, "INBOX", "TO", address, sender=self.own)]
            return theirs, any(x is not None and x["date"] > theirs["date"] for x in mine)
        finally:
            try:
                m.logout()
            except Exception:
                pass

    @staticmethod
    def _sent_folder(m):
        typ, data = m.list()
        names = [x.decode("utf-8", "replace") for x in data if x] if typ == "OK" else []
        for line in sorted(names, key=lambda s: "\\sent" not in s.lower()):
            found = re.search(r'\)\s+(?:"[^"]*"|NIL)\s+"?([^"]+?)"?$', line)
            if found and ("\\sent" in line.lower() or found.group(1).lower().split(".")[-1].startswith("sent")):
                return found.group(1)
        raise RuntimeError("no Sent folder found")

    def _latest(self, m, folder, field, address, sender=None):
        if m.select(f'"{folder}"', readonly=True)[0] != "OK":
            raise RuntimeError(f"cannot open {folder}")
        typ, data = m.uid("SEARCH", None, field, f'"{address}"', "SINCE", "01-Dec-2026")
        if typ != "OK":
            raise RuntimeError("search failed")
        best = None
        for uid in (data[0] or b"").split():
            typ, d = m.uid("FETCH", uid, "(BODY.PEEK[]<0.100000>)")
            if typ != "OK" or not d or not isinstance(d[0], tuple):
                raise RuntimeError("fetch failed")
            msg = email.message_from_bytes(d[0][1])
            if sender and parseaddr(msg.get("From", ""))[1].lower() != sender:
                continue
            date = parsedate_to_datetime(msg.get("Date"))
            date = date if date.tzinfo else date.replace(tzinfo=timezone.utc)
            item = {"date": date, "from": _header(msg.get("From")),
                    "subject": _header(msg.get("Subject")), "message_id": str(msg.get("Message-ID", "")).strip(),
                    "references": str(msg.get("References", "")).split(), "text": _plain(msg)}
            if best is None or item["date"] > best["date"]:
                best = item
        return best


def compose(job, theirs, bcc):
    subject = theirs["subject"].strip()
    if not subject.lower().startswith("re:"):
        subject = "Re: " + subject
    when = theirs["date"].astimezone(S.IST).strftime("%a, %d %b %Y at %H:%M")
    quoted = "\n".join(("> " + x).rstrip() for x in theirs["text"].replace("\r", "").strip().split("\n"))
    body = "\n".join(job["body"]) + f"\n\nOn {when} IST, {theirs['from']} wrote:\n{quoted}\n"
    msg = send.build(job["to"], subject, body, bcc=bcc, reply_to_id=theirs["message_id"], attach=False)
    refs = [x for x in theirs["references"] if x != theirs["message_id"]] + [theirs["message_id"]]
    msg.replace_header("References", " ".join(refs))
    return msg


def step(job, st, rows, now, mailbox, transport, issues, bcc, log):
    """One loop's worth of work. Returns True if the state changed."""
    if not job:
        return False
    record = st.setdefault("scheduled_replies", {}).setdefault(job["id"], {"result": "", "errors": 0})
    due = S.parse_ist(job["send_at"])
    if record["result"] or now < due:
        return False

    def finish(result, alert=None):
        record["result"] = f"{result} {S.stamp(now)}"
        if alert:
            issues.create(f"Timed reply: {alert}", f"To {job['id']}. Please check webmail and reply yourself "
                                                   "if needed.", "needs-attention")
        log(f"timed reply: {result}")
        return True

    if now > S.parse_ist(job["give_up_at"]):
        return finish("not sent, too late", "not sent, the time window passed")
    if not S.gap_ok(S.last_send_time(rows, st), now):
        return False
    try:
        theirs, answered = mailbox.inspect(job["to"])
        if theirs is None or not theirs["message_id"]:
            raise RuntimeError("their message was not found")
    except Exception as e:
        record["errors"] += 1
        log(f"timed reply: mailbox check failed ({type(e).__name__}) {record['errors']}/{MAX_CHECKS}")
        if record["errors"] >= MAX_CHECKS:
            return finish("not sent, mailbox could not be checked", "NOT sent, mailbox check failed")
        return True
    if answered:
        return finish("skipped, already answered by hand")
    try:
        transport(compose(job, theirs, bcc))
    except Exception as e:                       # never retried: it may have gone out
        return finish(f"send error {type(e).__name__}", "send failed, check whether it arrived")
    st["last_sent_at"] = S.stamp(now)
    return finish("sent")
