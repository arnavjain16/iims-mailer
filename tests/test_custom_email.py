"""International e-mails: the reviewed subject and body are sent exactly as written."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import send  # noqa: E402

BODY = "Dear Professor Xu,\r\n\r\nI hope you are well.\r\n\r\nWarm regards,\r\nArnav Jain\r\n"


def intl(**kw):
    r = {k: "" for k in send.FIELDS}
    r.update(name="Chenzi Xu", surname="Xu", institute="UC Berkeley", email="x@berkeley.edu",
             status="approved", custom_subject="Undergrad at IIT Bombay: Interest in research on X",
             custom_body=BODY)
    r.update(kw)
    return r


def test_custom_row_sends_reviewed_text():
    subject, body = send.render(intl())
    assert subject == "Undergrad at IIT Bombay: Interest in research on X"
    assert body == "Dear Professor Xu,\n\nI hope you are well.\n\nWarm regards,\nArnav Jain\n"


def test_custom_row_needs_subject():
    try:
        send.render(intl(custom_subject=""))
    except ValueError:
        return
    raise AssertionError("empty subject accepted")


def test_custom_followup_quotes_original_in_thread():
    r = intl(status="sent", sent_at="2026-12-08 20:45:00", message_id="<m1@x>")
    subject, body = send.render_followup(r)
    assert subject == "Re: Undergrad at IIT Bombay: Interest in research on X"
    assert "> Dear Professor Xu," in body and "Dear Professor Xu" in body.split("\n")[0]


def test_iim_rows_unchanged():
    r = {k: "" for k in send.FIELDS}
    r.update(name="A B", surname="B", field="A", subject_topic="Finance", opening_line="I am fascinated.")
    subject, _ = send.render(r)
    assert subject == "Interest in Research on Finance"


def test_built_message_has_resume_attached():
    subject, body = send.render(intl())
    msg = send.build("x@berkeley.edu", subject, body)
    assert any(p.get_filename() for p in msg.iter_attachments())
