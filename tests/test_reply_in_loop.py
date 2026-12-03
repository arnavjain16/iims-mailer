"""The timed reply inside a real runner loop (all outside effects faked)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from scripts.runner import adapters as A  # noqa: E402
from scripts.runner import tick as T  # noqa: E402
from test_runner import FakeClock, FakeMailer, FakeStore, at, row  # noqa: E402
from test_scheduled_reply import JOB, Box, Issues  # noqa: E402


class Quiet:
    def pull(self):
        pass

    def commit_push(self, *a):
        return True

    def poll(self, rows, st):
        return "", []


def loop(enabled=True, halted="", minutes=5):
    clock = FakeClock(at("10:45", "2026-12-04"))
    store = FakeStore([row("a@x", send_at="2026-12-04 10:45")], enabled=enabled)
    store.st["halted"] = halted
    store.st["seen_uids"] = []
    sent = []
    d = T.Deps()
    d.clock, d.store, d.errors, d.issues = clock, store, A, Issues()
    d.mailer, d.git, d.replies = FakeMailer(clock), Quiet(), Quiet()
    d.reply_job, d.mailbox, d.transport = (lambda: JOB), Box(), sent.append
    c = T.Cfg()
    c.dry_run_to, c.sender_email, c.reply_issues = "", "me@x", False
    runner = T.Runner(d, c)
    for _ in range(minutes):
        runner.iteration()
        clock.sleep(61)
    return d.mailer.sent, sent, store.st


def test_reply_goes_once_and_respects_the_gap_with_the_queue():
    queue, replies, st = loop()
    assert len(queue) == 1 and len(replies) == 1
    assert st["scheduled_replies"][JOB["id"]]["result"].startswith("sent")


def test_kill_switch_and_halt_stop_the_reply_too():
    assert loop(enabled=False)[1] == []
    assert loop(halted="x")[1] == []
