"""contest_state is the one place that says whether a contest is open, closed or cancelled, and every script
that needs to know follows it; a contest with an organizer's deadline always has a deadline.

Run: uv run -q --isolated --with jsonschema --with pymupdf --with playwright python -I tests/pipeline/test_contest_state.py

Until 2026-12-25 a record whose deadline labels all name a later round or 「補件」 had no entry deadline
and so stayed open for ever: 2026-saylingwen-essay, over since June, was one of 7 contests in 「截止日未定」, and
an announcement of its next edition was settled as this one. `cancelled` was read by nothing.
Prints OK, or fails with an AssertionError.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
os.environ["BUILD_DATE"] = "2026-12-25"
sys.path.insert(0, str(ROOT / "pipeline"))
import build_pages as pages  # noqa: E402
import candidates as cq  # noqa: E402
import extract  # noqa: E402
import triage  # noqa: E402
from validate import DEADLINES, contest_state, one_school  # noqa: E402

REG, SUB = "registration_deadline", "submission_deadline"


def dated(*dates, **more):
    return {"dates": [{"kind": k, "date": d, "time": t, "label": label} for k, d, t, label in dates], **more}


ESSAY = [(REG, "2026-03-25", None, "複賽報名、作品上傳截止（由學校報名）"),
         (REG, "2026-05-06", None, "決賽報名截止（複賽入圍者，由學校報名）"), ("final_event", "2026-05-30", None, "決賽")]
FINAL = [(REG, "2026-12-25", "17:00", "決賽網路報名截止")]
ZONES = [(REG, "2026-10-30", None, "東區區決賽報名截止"), (REG, "2026-12-04", None, "南區區決賽報名截止")]
VIDEO = [(SUB, "2027-03-10", "23:59", "收件截止（完成作品補件）")]
PLAIN = [(REG, "2027-01-31", None, "報名截止")]
CASES = [
    # labels that all name a later round: the organizer's deadline counts all the same
    (dated(*ESSAY), "2026-12-25", "", "closed", ("2026-03-25", "")),
    (dated(*ESSAY), "2026-03-25", "", "open", ("2026-03-25", "")),
    (dated(*FINAL), "2026-12-25", "16:59", "open", ("2026-12-25", "17:00")),
    (dated(*FINAL), "2026-12-25", "17:01", "closed", ("2026-12-25", "17:00")),
    (dated(*ZONES), "2026-11-01", "", "open", ("2026-12-04", "")),
    (dated(*ZONES), "2026-12-25", "", "closed", ("2026-12-04", "")),
    (dated(*VIDEO), "2026-12-25", "", "open", ("2027-03-10", "23:59")),
    # only entrants already through a round: a deadline still, not 「未定」
    (dated((REG, "2026-12-01", None, "入圍決賽隊伍報名截止")), "2026-12-25", "", "closed", ("2026-12-01", "")),
    # a first round whose date is not announced: the date of a later one says nothing until it has passed
    (dated((REG, None, None, "初賽報名截止"), (SUB, "2027-03-15", None, "複審資料繳交截止")), "2026-12-25", "", "open", None),
    (dated((REG, None, None, "初賽報名截止"), (SUB, "2027-03-15", None, "複審資料繳交截止")), "2027-03-16", "", "closed", ("2027-03-15", "")),
    (dated((REG, None, None, "第二梯次報名截止"), *PLAIN), "2026-12-25", "", "open", ("2027-01-31", "")),
    # cancelled, whatever the dates say
    (dated(*PLAIN, cancelled=True), "2026-12-25", "", "cancelled", ("2027-01-31", "")),
    (dated(*ESSAY, cancelled=True), "2026-12-25", "", "cancelled", ("2026-03-25", "")),
    (dated(*PLAIN, cancelled=False), "2026-12-25", "", "open", ("2027-01-31", "")),
    # no deadline of the organizer's: no page, and still read again
    (dated((REG, "2026-10-02", None, "甲生高中學生校內報名截止")), "2026-12-25", "", "open", None),
]
for rec, today, now, name, due in CASES:
    got = contest_state(rec, today, now)
    assert got == (name, due), (rec["dates"], today, now, got)

records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((ROOT / "data/contests").glob("*.json"))]
for rec in records:
    given = any(d["kind"] in DEADLINES and d["date"] and not one_school(d["label"]) for d in rec["dates"])
    assert bool(contest_state(rec).deadline) == given, rec["id"]


def record(rid, dates, **more):
    rec = json.loads((ROOT / "pipeline/example.json").read_text(encoding="utf-8"))
    url = f"https://contest.example.org/{rid}"
    rec.update(id=rid, title=f"甲生盃{rid}", links={"official": url, "registration": None, "rules": []}, found_via=[], **more)
    rec["dates"] = [{"kind": k, "date": d, "time": t, "label": label, "basis": "quote", "evidence": []} for k, d, t, label in dates]
    rec["verification"].update(method="single", readers=["m1"])
    return rec


# The pages of a cancelled contest and of an open one.
gone, live, over = record("2027-gone", PLAIN, cancelled=True), record("2027-live", PLAIN), record("2026-over", ESSAY)
page = pages.contest_page(gone)
assert "| 辦理情形 | 已停辦 |" in page and 'caveat: "這一屆已停辦。' in page and "\ncancelled: true\n" in page, page
assert "| 報名截止 | 2027" not in page and "\ndeadline:" not in page, page
page = pages.contest_page(live)
assert "| 報名截止 | 2027-01-31 |" in page and "停辦" not in page and '\ndeadline: "2027-01-31"' in page, page
assert "| 報名截止 | 2026-03-25 |" in pages.contest_page(over)

# Both divisions filled before the advertised deadline. The January upload is for entrants only.
nkut = record("2026-nkut-sustainable-travel-ai-image", [
    (REG, "2026-12-30", "23:59", "高中職組報名截止"), (SUB, "2027-01-11", "23:59", "高中職組作品繳交截止")])
official = nkut["links"]["official"] = "https://sustaintravelai.nkut.net/"
notice = {"url": official, "quote": "報名截止日期：2026/12/23 (大專組)、12/30(高中職組)，皆已額滿"}
nkut["dates"][0]["evidence"] = [notice]
assert contest_state(nkut, "2026-12-29") == ("closed", ("2026-12-30", "23:59"))
page = pages.contest_page(nkut)
assert "已額滿" in page and "僅限報名成功者繳交作品" in page and "2027-01-11 23:59" in page
assert "停辦" not in page and "\ndeadline:" not in page
assert "報名已額滿" in pages.contest_table([nkut])[2]
assert "最晚在 2026-12-30" not in pages.archive_answer("2026 年 12 月", [over, nkut])
for ending in ("額滿即止", "大專組已額滿", "皆已額滿，追加名額"):
    notice["quote"] = "報名截止日期：2026/12/23 (大專組)、12/30(高中職組)，" + ending
    assert contest_state(nkut, "2026-12-29").name == "open"

home = pages.home_page([gone, live, over], {"2027-01": [live]}, {}, {"2027-01": [gone], "2026-03": [over]})
assert "可以報名的比賽有 1 則" in home and "[2027 年 1 月截止](/archive/2027-01/)：1 則" in home, home
assert not any(word in home for word in ("現在", "即將", "未定")), home

# An archive month: a cancelled contest is listed as such and never counted as closed on its date.
assert pages.archive_answer("2027 年 1 月", [gone]) == "原訂 2027 年 1 月截止的比賽 1 則已停辦。"
assert pages.archive_answer("2026 年 3 月", [over]) == "2026 年 3 月已截止的比賽 1 則，最晚在 2026-03-25 截止。"
assert pages.archive_answer("2026 年 3 月", [over, record("2026-gone", ESSAY, cancelled=True)]) \
    == "2026 年 3 月已截止的比賽 1 則，最晚在 2026-03-25 截止；另有 1 則已停辦。"
assert [row.split(" | ")[0] for row in pages.contest_table([gone, over])[2:]] == ["| 2026-03-25", "| 已停辦"]

# The scripts that match announcements and choose readings: only the open record takes part.
with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp) / "data/contests"
    folder.mkdir(parents=True)
    for rec in (gone, live, over):
        (folder / f"{rec['id']}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    cq.ROOT = triage.ROOT = Path(tmp)
    extract.CONTESTS = folder

    def queue(status, **more):
        return [{"key": f"c{i:04d}", "title": rec["title"], "status": status, "record": None,
                 "urls": [{"url": rec["links"]["official"], "role": "announcement", "name": "x"}], **more}
                for i, rec in enumerate((gone, live, over))]

    new = queue("new")
    cq.link_records(new)
    assert [c["record"] for c in new] == [None, "2027-live", None], new  # the next edition is read on its own
    assert [k["ref"] for k in triage.known_contests([])] == ["2027-live"]
    assert [rid for _, rid in extract.second_todo([], 9)] == ["2027-live"]
    tried = queue("given_up", tried="2026-12-01")
    for c, rec in zip(tried, (gone, live, over)):
        c["record"] = rec["id"]
    extract.retry(tried)
    assert [c["status"] for c in tried] == ["given_up", "new", "given_up"], tried
print("OK")
