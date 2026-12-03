"""Collect every response to the outreach e-mails from the IITB inbox. READ-ONLY.

Run it yourself in a normal PowerShell window (it asks for the IITB SSO access token; typing is hidden,
the token is not saved or printed):

  python scripts/read_replies.py

It never marks, moves, deletes or sends anything. It writes OUTSIDE this (public) repository:
  ..\\replies_private\\replies.json
Matched messages: replies to our e-mails, any mail from a professor we wrote to (including out-of-office
notes), mail carrying our subject line, and delivery failures that name one of those addresses.
"""
import csv
import email
import getpass
import imaplib
import json
import os
import re
import ssl
import sys
from email.header import decode_header, make_header
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT.parent / "replies_private"
SINCE = "24-Nov-2026"
OWN = "25b2704@iitb.ac.in"
SKIP_FOLDERS = ("sent", "draft", "outbox", "template")
BOUNCE = re.compile(r"(?i)^(mailer-daemon|postmaster)@")


def header(value):
    try:
        return str(make_header(decode_header(value or "")))
    except Exception:
        return value or ""


def body_text(msg):
    plain, html = [], []
    for part in msg.walk():
        if part.is_multipart() or part.get_filename():
            continue
        try:
            text = part.get_payload(decode=True).decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:
            continue
        if part.get_content_type() == "text/plain":
            plain.append(text)
        elif part.get_content_type() == "text/html":
            html.append(re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(style|script).*?</\1>", " ", text)))
        elif part.get_content_type() == "message/delivery-status":
            plain.append(text)
    return "\n".join(plain or html)


def new_part(text):
    """The sender's own words: stop where our quoted e-mail begins."""
    out = []
    for line in text.replace("\r", "").split("\n"):
        s = line.strip()
        if s.startswith(">") or re.match(r"^(On .+wrote:|-+\s*Original Message\s*-+|_{10,}|From: .*25b2704)", s, re.I):
            break
        out.append(line.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


def index(rows):
    sent = [r for r in rows if (r.get("sent_at") or "").strip()]
    by_mid = {}
    for r in sent:
        for f in ("message_id", "followup_message_id"):
            if (r.get(f) or "").strip():
                by_mid[r[f].strip()] = r
    return by_mid, {r["email"].strip().lower(): r for r in sent}


def match(msg, by_mid, by_addr):
    """(row or None, kind) for a message that concerns the outreach, else None."""
    frm = parseaddr(msg.get("From", ""))[1].lower()
    if frm == OWN:
        return None
    refs = (str(msg.get("In-Reply-To", "")) + " " + str(msg.get("References", ""))).split()
    row = next((by_mid[x] for x in refs if x in by_mid), None)
    if BOUNCE.match(frm):
        text = body_text(msg).lower() + msg.as_string()[:20000].lower()
        hit = row or next((r for a, r in by_addr.items() if a in text), None)
        return (hit, "delivery failure") if hit else None
    if row:
        return row, "reply"
    if frm in by_addr:
        return by_addr[frm], "mail from the professor"
    if "interest in research on" in header(msg.get("Subject")).lower():
        return None, "our subject, other sender"
    return None


def folders(imap):
    typ, data = imap.list()
    names = []
    for line in data if typ == "OK" else []:
        m = re.search(r'\)\s+(?:"[^"]*"|NIL)\s+(.+)$', line.decode("utf-8", "replace"))
        if m:
            name = m.group(1).strip().strip('"')
            if not any(s in name.lower() for s in SKIP_FOLDERS):
                names.append(name)
    return names or ["INBOX"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    with (ROOT / "data" / "batch.csv").open(encoding="utf-8-sig", newline="") as f:
        by_mid, by_addr = index(list(csv.DictReader(f)))
    user = os.environ.get("SMTP_USER") or input("IITB login name [25b2704]: ").strip() or "25b2704"
    token = os.environ.get("SENDER_APP_TOKEN") or getpass.getpass("IITB SSO access token (hidden): ").strip()
    ctx = ssl.create_default_context()
    ctx.set_ciphers("DEFAULT:AES256-GCM-SHA384")        # the TLS 1.2 cipher IITB offers; checks stay ON
    imap = imaplib.IMAP4_SSL("imap.iitb.ac.in", 993, ssl_context=ctx, timeout=60)
    try:
        imap.login(user, token)
    except imaplib.IMAP4.error:
        sys.exit("Login failed. Not retrying, so the account is not locked.")
    found, seen = [], set()
    for folder in folders(imap):
        if imap.select(f'"{folder}"', readonly=True)[0] != "OK":
            continue
        typ, data = imap.uid("SEARCH", None, "SINCE", SINCE)
        uids = (data[0] or b"").split() if typ == "OK" else []
        print(f"{folder}: checking {len(uids)} messages", flush=True)
        for uid in uids:
            typ, d = imap.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT IN-REPLY-TO REFERENCES)])")
            if typ != "OK" or not d or not isinstance(d[0], tuple):
                continue
            head = email.message_from_bytes(d[0][1])
            frm = parseaddr(head.get("From", ""))[1].lower()
            if not (match(head, by_mid, by_addr) or BOUNCE.match(frm)):
                continue
            typ, d = imap.uid("FETCH", uid, "(BODY.PEEK[]<0.150000>)")
            if typ != "OK" or not d or not isinstance(d[0], tuple):
                continue
            msg = email.message_from_bytes(d[0][1])
            hit = match(msg, by_mid, by_addr)
            key = str(msg.get("Message-ID", f"{folder}:{uid}"))
            if not hit or key in seen:
                continue
            seen.add(key)
            row, kind = hit
            try:
                when = parsedate_to_datetime(msg.get("Date")).strftime("%Y-%m-%d %H:%M %z")
            except Exception:
                when = str(msg.get("Date", ""))
            text = body_text(msg) if kind == "delivery failure" else new_part(body_text(msg))
            found.append({"kind": kind, "folder": folder, "date": when, "from": frm,
                          "subject": header(msg.get("Subject")),
                          "professor": row["name"] if row else "", "institute": row["institute"] if row else "",
                          "professor_email": row["email"] if row else "", "text": text[:3000]})
    imap.logout()
    OUT_DIR.mkdir(exist_ok=True)
    out = OUT_DIR / "replies.json"
    out.write_text(json.dumps(found, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"\n{len(found)} messages saved to {out}. Nothing in your mailbox was changed.")


if __name__ == "__main__":
    main()
