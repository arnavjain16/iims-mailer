"""Add reviewed international e-mails to data/batch.csv. Sends nothing by itself.

  python scripts/queue_intl.py DECISIONS.json --plan          # show the schedule only
  python scripts/queue_intl.py DECISIONS.json --write         # add 'send' rows as approved, with send_at
  python scripts/queue_intl.py --test-row DRAFTS.csv EMAIL     # one approved row with NO send_at (dry-run only)
  python scripts/queue_intl.py --remove-test-rows

DECISIONS.json is the file saved by resume_making/international_review.html.
Only rows marked "send" are queued. Addresses must already be in data/international.csv (official pages).
Timing: each university gets one slot a weekday (local teaching day start minus 45 min, as IST),
at most PER_UNI_PER_DAY e-mails per university per day, 1 minute apart. The runner keeps >= 60 s
between any two e-mails anyway.
"""
import csv
import json
import sys
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import send  # noqa: E402

BATCH = ROOT / "data" / "batch.csv"
OFFICIAL = ROOT / "data" / "international.csv"
HOLIDAYS = ROOT / "data" / "holidays.txt"
TEST_TAG = "TEST ROW (dry run only)"
PER_UNI_PER_DAY = 10
# IST start of each university's slot (local day start minus 45 min, from data/university_times.json, December)
SLOT_IST = {"NTU Singapore": (5, 15), "Cambridge": (13, 45), "NYU Stern": (18, 45), "UC Berkeley": (20, 45)}


def load(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def save(rows):
    with open(BATCH, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=send.FIELDS, extrasaction="ignore", restval="")
        w.writeheader()
        w.writerows(rows)


def official_emails():
    return {r["email"].strip().lower() for r in load(OFFICIAL) if r.get("email")}


def surname(subject_body_name, body):
    first = body.strip().split("\n", 1)[0]                     # "Dear Professor Xu,"
    if first.startswith("Dear Professor ") and first.endswith(","):
        return first[len("Dear Professor "):-1].strip()
    raise ValueError(f"{subject_body_name}: body does not start with 'Dear Professor <Surname>,'")


def row_for(item, send_at):
    r = {k: "" for k in send.FIELDS}
    r.update(name=item["name"], surname=surname(item["name"], item["body"]), institute=item["university"],
             email=item["email"].strip(), status="approved", send_at=send_at,
             custom_subject=item["subject"].strip(), custom_body=item["body"].replace("\r\n", "\n").strip() + "\n")
    return r


def plan(items, start):
    """send_at per item: per university, PER_UNI_PER_DAY a weekday from `start`, skipping slots already past."""
    hol = {l.strip()[:10] for l in HOLIDAYS.read_text(encoding="utf-8").splitlines()} if HOLIDAYS.exists() else set()
    out, by_uni = [], {}
    for it in items:
        by_uni.setdefault(it["university"], []).append(it)
    for uni, its in by_uni.items():
        h, m = SLOT_IST[uni]
        day, n = start.replace(hour=0, minute=0, second=0, microsecond=0), 0
        while its:
            slot = day.replace(hour=h, minute=m)
            if day.weekday() < 5 and day.strftime("%Y-%m-%d") not in hol and slot > start + timedelta(minutes=20):
                for k, it in enumerate(its[:PER_UNI_PER_DAY]):
                    out.append((it, (slot + timedelta(minutes=k)).strftime("%Y-%m-%d %H:%M")))
                its = its[PER_UNI_PER_DAY:]
            day += timedelta(days=1)
    return sorted(out, key=lambda t: t[1])


def main(a):
    rows = load(BATCH)
    if a and a[0] == "--remove-test-rows":
        keep = [r for r in rows if r.get("reply_note") != TEST_TAG]
        save(keep)
        print(f"removed {len(rows) - len(keep)} test row(s)")
        return
    if a and a[0] == "--test-row":
        d = {r["email"]: r for r in load(a[1])}[a[2]]
        r = row_for({"name": d["name"], "university": d["university"], "email": "dry-run-only@invalid.example",
                     "subject": d["subject"], "body": d["body"]}, send_at="")
        r["reply_note"] = TEST_TAG                                 # never due: no send_at
        save([x for x in rows if x.get("reply_note") != TEST_TAG] + [r])
        print("test row added (status approved, no send_at): only a dry run can send it")
        return
    dec = json.load(open(a[0], encoding="utf-8"))["items"]
    ok = official_emails()
    have = {r["email"].strip().lower() for r in rows}
    chosen, problems = [], []
    for it in dec:
        if it["decision"] != "send":
            continue
        e = it["email"].strip().lower()
        if e not in ok:
            problems.append(f"{it['name']}: address not in international.csv")
        elif e in have:
            problems.append(f"{it['name']}: already in batch.csv (not added again)")
        else:
            chosen.append(it)
    sched = plan(chosen, datetime.now())
    for it, t in sched:
        print(f"{t}  {it['university']:<14} {it['name']}{'  [edited]' if it.get('edited') else ''}")
    print(f"\n{len(sched)} to queue; {len(problems)} not queued")
    for p in problems:
        print("  -", p)
    if "--write" in a:
        save([r for r in rows if r.get("reply_note") != TEST_TAG] + [row_for(it, t) for it, t in sched])
        print("written to data/batch.csv (status approved)")


if __name__ == "__main__":
    main(sys.argv[1:])
