"""Friday 4 Dec 2026: remaining IIM professors + follow-ups. IIM Mumbai excluded this week.

  python scripts/queue_dec4.py                      preview only, changes nothing
  python scripts/queue_dec4.py --apply --upto 2026-11-24     write the files (follow-ups for first
                                                    e-mails sent up to that date; run only after approval)
Writes data/batch.csv (new rows) and data/followup_plan.csv. Does not commit, push or send.
Opening lines use each professor's own official research text; e-mails are from the official lists.
"""
import argparse
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import send  # noqa: E402

DAY = "2026-12-04"
NEW_AT = f"{DAY} 10:00"          # after today's 90 (08:30 -> about 10:00)
FOLLOW_AT = f"{DAY} 07:00"
LATER_AT = "2026-12-07 08:30"    # Monday: the rest of the follow-ups that are due
# out-of-office notes (read by the user in webmail on 4 Dec): follow up only after they are back.
# address -> (when to follow up, True if the runner had counted the automatic note as a reply)
AWAY = {
    "devivijay@iimcal.ac.in": ("2026-12-07 08:30", True),    # asked to be written to again early that week
    "bibekb@iima.ac.in": ("2026-12-09 08:30", True),         # away till 7 Dec
    "dmalghan@iimb.ac.in": ("2026-12-09 08:30", False),      # back 7 Dec (note came from another address)
}
F = "I am deeply fascinated by your work on "
# (list file, name on list, name, surname, institute, field, subject topic, rest of opening line, quant)
PICKS = [
    ("ahmedabad", "Tarun Jain", "Tarun Jain", "Jain", "IIM A", "A", "Development and Labor Economics",
     "development, labor and public economics.", "yes"),
    ("bangalore", "Panda Kumar Sachin", "Panda Kumar Sachin", "Panda", "IIM B", "E",
     "Information Systems and Decision Making",
     "how firms use information systems for knowledge creation and sharing, better decision making and "
     "innovative problem-solving.", ""),
    ("lucknow", "Sushil Kumar (OM Area)", "Sushil Kumar", "Kumar", "IIM L", "D", "System Performance and Reliability",
     "system performance, dependency and reliability analysis, including the performance of supply-chain networks.", "yes"),
    ("lucknow", "Nishant Uppal", "Nishant Uppal", "Uppal", "IIM L", "B", "Organizational Culture and Job Performance",
     "organizational culture, personality and job performance.", ""),
    ("kozhikode", "Surya Prakash Pati", "Surya Prakash Pati", "Pati", "IIM K", "B", "Labour Issues in Management",
     "labour issues, and gender in management.", ""),
    ("kozhikode", "Vijay Kuriakose", "Vijay Kuriakose", "Kuriakose", "IIM K", "B", "Workplace Conflict and Wellbeing",
     "workplace conflict, employee wellbeing and workplace incivility.", ""),
    ("kozhikode", "Shannu Narayan", "Shannu Narayan", "Narayan", "IIM K", "B", "International Economic Law",
     "international economic law and political economy.", ""),
    ("kozhikode", "Suraj Gogoi", "Suraj Gogoi", "Gogoi", "IIM K", "B", "Law, Food and Citizenship",
     "the intersection of law, hospitality, food, citizenship and the state.", ""),
    ("calcutta", "Pragyan Rath", "Pragyan Rath", "Rath", "IIM C", "B", "Discourse and Narrative Strategy",
     "discourse, inter-media and arts, and the strategy of narratives.", ""),
]


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def new_rows(rows):
    have = {r["email"].strip().lower() for r in rows}
    out = []
    for key, listed, name, surname, inst, field, topic, rest, quant in PICKS:
        src = next(r for r in read(ROOT / "data" / f"iim_{key}.csv") if r["name"].strip() == listed)
        email = src["email"].strip()
        if email.lower() in have:
            continue
        r = {"name": name, "surname": surname, "institute": inst, "email": email, "field": field,
             "subject_topic": topic, "opening_line": F + rest, "quant_line": quant,
             "profile_url": src["profile_url"], "status": "approved", "send_at": NEW_AT}
        send.render(r)
        out.append(r)
    return out


def followups(rows, upto):
    dnc = {r["profile_url"] for r in read(ROOT / "data" / "do_not_contact.csv")}
    return [r for r in rows
            if r["status"] == "sent" and r["institute"] != "IIM Mumbai" and r["sent_at"][:10] <= upto
            and r["profile_url"] not in dnc and not (r.get("followup_sent_at") or "").strip()]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--upto", default="2026-11-24", help="follow up TODAY first e-mails sent on or before this date")
    ap.add_argument("--later-upto", default="2026-11-30", help="follow up on Monday those sent up to this date")
    a = ap.parse_args()
    rows = send.load()
    new = new_rows(rows)
    today = [r for r in followups(rows, a.upto) if r["email"].lower() not in AWAY]
    later = [r for r in followups(rows, a.later_upto) if r not in today and r["email"].lower() not in AWAY]
    plan = [[r["email"], FOLLOW_AT, ""] for r in today] + [[r["email"], LATER_AT, ""] for r in later]
    for r in today + later:
        send.render_followup(r)                       # fails loudly on an incomplete row
    by_email = {r["email"].lower(): r for r in rows}
    for address, (at, was_counted) in AWAY.items():
        r = by_email[address]
        send.render_followup(dict(r, status="sent"))
        plan.append([r["email"], at, r["replied_at"] if was_counted else ""])
    print(f"{len(new)} new e-mails at {NEW_AT}; {len(today)} follow-ups from {FOLLOW_AT} (first sent <= {a.upto}); "
          f"{len(later)} on {LATER_AT}; {len(AWAY)} after leave")
    if not a.apply:
        for r in new:
            print(f"  {r['institute']:<6} {r['name']:<22} Prof. {r['surname']:<10} [{r['field']}] {r['opening_line']}")
        return
    send.save(rows + new)
    with (ROOT / "data" / "followup_plan.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["email", "followup_send_at", "reopen_reply_at"])
        w.writerows(plan)
    dnc = ROOT / "data" / "do_not_contact.csv"
    url = "https://www.iima.ac.in/faculty-research/faculty-directory/srikumar-krishnamoorthy"
    if url not in dnc.read_text(encoding="utf-8-sig"):
        with dnc.open("a", encoding="utf-8", newline="") as f:
            csv.writer(f).writerow([url, "Srikumar Krishnamoorthy", "I am not offering any short-term projects. "
                                    "My apologies for not responding to internship requests."])
    print("files written")


if __name__ == "__main__":
    main()
