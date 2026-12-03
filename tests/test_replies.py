import sys
from email.message import EmailMessage
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import read_replies as R  # noqa: E402
import send  # noqa: E402

ROW = {"name": "A Prof", "surname": "Prof", "institute": "IIM A", "email": "a@iima.ac.in", "field": "D",
       "subject_topic": "Topic", "opening_line": "Line.", "quant_line": "", "status": "sent",
       "sent_at": "2026-11-24 09:30:00", "message_id": "<one@iitb.ac.in>"}


def msg(frm, subject="Re: hello", body="Hi", **headers):
    m = EmailMessage()
    m["From"], m["Subject"] = frm, subject
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return m


def test_matches_replies_autoreplies_and_bounces():
    by_mid, by_addr = R.index([ROW])
    assert R.match(msg("other@x.com", In_Reply_To="<one@iitb.ac.in>"), by_mid, by_addr)[1] == "reply"
    assert R.match(msg("a@iima.ac.in", "Out of office"), by_mid, by_addr)[1] == "mail from the professor"
    row, kind = R.match(msg("MAILER-DAEMON@iitb.ac.in", "Undelivered", "to a@iima.ac.in failed"), by_mid, by_addr)
    assert kind == "delivery failure" and row["email"] == "a@iima.ac.in"
    assert R.match(msg("news@x.com", "Offers"), by_mid, by_addr) is None
    assert R.match(msg("25b2704@iitb.ac.in", In_Reply_To="<one@iitb.ac.in>"), by_mid, by_addr) is None


def test_only_the_new_words_are_kept():
    assert R.new_part("No vacancy\n\nOn Tue, Arnav wrote:\n> Dear Professor") == "No vacancy"


def test_followup_quotes_what_was_actually_sent_and_does_not_mention_a_new_resume():
    subject, body = send.render_followup(ROW)
    own, quoted = body.split("\nOn Tue, 24 Nov 2026 at 09:30 IST", 1)
    assert subject == "Re: Interest in Research on Topic"
    assert "updated" not in own and "Human Development" not in body
    assert "> Dear Professor Prof," in quoted and "regime-switching" in quoted


def test_followup_to_an_earlier_email_attaches_the_original_resume():
    assert send.resume_for(ROW) == send.ORIGINAL_RESUME and send.ORIGINAL_RESUME.exists()
    assert send.resume_for(dict(ROW, status="approved")) == send.RESUME
    assert send.resume_for(dict(ROW, sent_at="2026-12-04 08:30:00")) == send.RESUME
