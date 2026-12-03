import sys
from datetime import datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))

from scripts.runner import scheduled_reply as SR  # noqa: E402
from scripts.runner import state as S  # noqa: E402

JOB = SR.load_job(ROOT / "data" / "scheduled_reply.json")


def at(hm):
    return datetime.strptime("2026-12-04 " + hm, "%Y-%m-%d %H:%M").replace(tzinfo=S.IST)


THEIRS = {"date": at("00:00") - timedelta(hours=6), "from": "Prof <p@x>", "message_id": "<hers@x>",
          "subject": "Re: Interest in Research on Urban Governance", "references": ["<mine@x>"], "text": "Dear Arnav,"}


class Box:
    def __init__(self, answered=False, theirs=THEIRS, error=False):
        self.answered, self.theirs, self.error = answered, theirs, error

    def inspect(self, address):
        if self.error:
            raise OSError("down")
        return self.theirs, self.answered


class Issues:
    def __init__(self):
        self.made = []

    def create(self, title, body, label):
        self.made.append(title)
        return True


def run(box, hm="10:46", times=1, st=None):
    st, sent, issues = st if st is not None else S.default_state(), [], Issues()
    for i in range(times):
        SR.step(JOB, st, [], at(hm) + timedelta(minutes=2 * i), box, sent.append, issues, "me@x", lambda m: None)
    return st["scheduled_replies"][JOB["id"]]["result"], sent, issues.made


def test_not_before_time():
    assert run(Box(), "10:44")[:2] == ("", [])


def test_sends_once_in_the_thread_without_attachment():
    result, sent, _ = run(Box(), times=3)
    assert result.startswith("sent") and len(sent) == 1
    msg = sent[0]
    assert msg["To"] == "rima.mondal@iimcal.ac.in" and msg["In-Reply-To"] == "<hers@x>"
    assert msg["References"] == "<mine@x> <hers@x>" and msg["Subject"].startswith("Re: ")
    assert not msg.is_multipart() and "> Dear Arnav," in msg.get_content()


def test_skips_when_already_answered():
    result, sent, issues = run(Box(answered=True), times=2)
    assert result.startswith("skipped") and not sent and not issues


def test_never_sends_if_mailbox_cannot_be_checked():
    result, sent, issues = run(Box(error=True), times=SR.MAX_CHECKS + 2)
    assert result.startswith("not sent") and not sent and len(issues) == 1


def test_never_sends_without_their_message_or_after_the_window():
    assert run(Box(theirs=None))[1] == []
    result, sent, issues = run(Box(), "18:30")
    assert result.startswith("not sent") and not sent and issues


class FakeIMAP:
    """Just enough of imaplib: folders -> list of raw messages."""
    folders = {}

    def __init__(self, *a, **k):
        self.cur = None

    def login(self, *a):
        pass

    def logout(self):
        pass

    def list(self):
        return "OK", [b'(\\HasNoChildren) "/" INBOX', b'(\\HasNoChildren \\Sent) "/" "Sent"']

    def select(self, name, readonly):
        assert readonly
        self.cur = name.strip('"')
        return "OK", [b""]

    def uid(self, cmd, *args):
        msgs = self.folders.get(self.cur, [])
        if cmd == "SEARCH":
            field, address = args[1], args[2].strip('"')
            hits = [str(i).encode() for i, m in enumerate(msgs) if m[field] == address]
            return "OK", [b" ".join(hits)]
        return "OK", [(b"x", msgs[int(args[0])]["raw"])]


def raw(frm, to, date, mid):
    text = f"From: {frm}\nTo: {to}\nDate: {date}\nSubject: Re: T\nMessage-ID: {mid}\n\nHello\n"
    return {"FROM": frm, "TO": to, "raw": text.encode()}


def inspect(monkeypatch, inbox, sent):
    FakeIMAP.folders = {"INBOX": inbox, "Sent": sent}
    monkeypatch.setattr(SR.imaplib, "IMAP4_SSL", FakeIMAP)
    return SR.Mailbox("u", "t", "me@x").inspect("p@x")


HERS = raw("p@x", "me@x", "Thu, 03 Dec 2026 18:31:00 +0530", "<hers@x>")
OURS_BEFORE = raw("me@x", "p@x", "Wed, 02 Dec 2026 09:25:00 +0530", "<first@x>")


def test_mailbox_sees_unanswered_and_answered(monkeypatch):
    theirs, answered = inspect(monkeypatch, [OURS_BEFORE, HERS], [])
    assert theirs["message_id"] == "<hers@x>" and not answered
    by_hand = raw("me@x", "p@x", "Fri, 04 Dec 2026 09:10:00 +0530", "<mine@x>")
    assert inspect(monkeypatch, [OURS_BEFORE, HERS], [by_hand])[1]
    assert inspect(monkeypatch, [OURS_BEFORE, HERS, by_hand], [])[1]      # our BCC copy counts too
