"""The entry deadline is the one a new senior-high entrant meets: not one school's own deadline for its
students, and not a division of other levels when one for senior high is given.

Run: uv run -q --isolated --with jsonschema python -I tests/pipeline/test_entry_deadline.py

Readings of 2026-12-17 recorded one school's forwarding of a national olympiad, whose only deadline was
that school's (「國立斗六高中學生校內報名截止」, 2027-tw-geography-olympiad): the page gave it as the
contest's deadline. 2026-nkut-sustainable-travel-ai-image showed the 大專組 deadline before the 高中職組
one, and 2027-tyc-science-fair the 國中小組 deadline, because LATER_ROUND left out the 高中組 one.
Prints OK, or fails with an AssertionError.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
from validate import entry_deadline, one_school  # noqa: E402


def rec(*dates, title=""):
    return {"title": title, "dates": [{"kind": k, "date": d, "time": None, "label": label} for k, d, label in dates]}


REG, SUB, OTHER = "registration_deadline", "submission_deadline", "other"
TODAY = "2026-12-17"

CASES = [
    # one school's own deadline is not the contest's
    (rec((REG, "2027-01-08", "國立斗六高中學生校內報名截止")), None),
    (rec((REG, "2026-10-02", "金門高中學生校內報名截止"), (REG, "2026-10-06", "彰化高中學生校內報名截止")), None),
    (rec((REG, "2026-10-02", "彰化高中在校學生校內報名截止"), (REG, "2026-10-12", "全國初選報名截止（由學校統一報名）")),
     ("2026-10-12", "")),
    # an organizer's deadline for schools is the contest's, though it names the school round
    (rec((REG, "2026-12-30", "未取得學籍之非學校型態實驗教育學生由主管機關報名校內初賽截止")), ("2026-12-30", "")),
    (rec((REG, "2027-02-26", "國中小組初賽線上報名及上傳資料截止"), (REG, "2027-03-11", "高中組校內科展辦畢及決賽線上報名截止")),
     ("2027-03-11", "")),
    # a division of other levels counts only when no deadline for senior high is given
    (rec((REG, "2026-12-23", "大專組報名截止"), (REG, "2026-12-30", "高中職組報名截止")), ("2026-12-30", "")),
    (rec((REG, "2026-12-23", "大專組報名截止")), ("2026-12-23", "")),
    (rec((REG, "2026-10-12", "國中組、高中職組線上初賽截止"), (SUB, "2026-10-12", "國小四至六年級組記帳本寄回截止")), ("2026-10-12", "")),
    (rec((REG, "2026-12-23", "大專組報名截止"), (SUB, "2026-12-30", "高中職組作品繳交截止")), ("2026-12-30", "")),
    (rec((REG, "2026-12-23", "社會組報名截止"), (REG, "2026-12-30", "學生組報名截止")), ("2026-12-30", "")),
    # the school round's end, but not a step for entrants already through it
    (rec((REG, "2027-03-11", "高中組校內科展辦理完畢及決賽線上報名截止")), ("2027-03-11", "")),
    (rec((REG, "2026-12-01", "報名截止"), (REG, "2027-01-10", "入圍隊伍校內資料確認完成及決賽報名截止")), ("2026-12-01", "")),
    # senior high enters at the final when only other divisions register for a first round
    # (2027-tyc-science-fair, readings of 2026-12-24)
    (rec((REG, "2027-02-26", "國小組、國中組初賽線上報名與表件上傳截止（2 月 11 日起）"), (REG, "2027-03-11", "高中組決賽線上報名截止"),
         (REG, "2027-03-25", "無學籍之高中階段非學校型態實驗教育學生及外國僑民學校學生紙本報名送件截止")), ("2027-03-11", "")),
    (rec((REG, "2026-12-01", "國中組、高中組初賽報名截止"), (REG, "2027-01-10", "高中組決賽線上報名截止")), ("2026-12-01", "")),
    (rec((REG, "2026-12-01", "國中組初賽報名截止"), (REG, "2026-12-05", "高中組報名截止"),
         (REG, "2027-01-10", "高中組入圍決賽隊伍報名截止")), ("2026-12-05", "")),
    # a place named in the label is no division
    (rec((SUB, "2026-09-30", "報名截止，參賽作品寄達大業國中輔導室（以郵戳日期為憑）")), ("2026-09-30", "")),
    # later rounds still do not count
    (rec((REG, "2026-12-01", "報名截止"), (REG, "2027-01-10", "決賽報名截止")), ("2026-12-01", "")),
    # a contest that is itself a 複賽: its 複賽 registration is the new entrant's, whatever else has a deadline
    # (2027-agri-food-project-creative-semifinal, second reading of 2027-01-01)
    (rec((REG, "2026-12-10", "未取得學籍之非學校型態實驗教育學生初賽報名截止"), (REG, "2027-02-17", "複賽線上報名截止"),
         (REG, "2027-03-26", "複賽入圍隊伍決賽報名截止"), title="農業群、食品群116年專題實作及創意競賽複賽"), ("2027-02-17", "")),
    (rec((REG, "2026-12-10", "初賽報名截止"), (REG, "2027-02-17", "複賽線上報名截止"), title="115 年創意競賽"),
     ("2026-12-10", "")),
    (rec((OTHER, "2027-01-08", "國立斗六高中學生校內報名截止")), None),
]

for record, want in CASES:
    got = entry_deadline(record, TODAY, "")
    assert got == want, (record["dates"], got, want)
for label in ("國立彰化高級中學學生校內報名截止", "斗六高中學生校內統一報名截止", "斗六高中校內繳件截止"):
    assert one_school(label), label
for label in ("學校線上報名截止", "各校統一校內收件截止", "高中組校內科展辦畢及決賽線上報名截止"):
    assert not one_school(label), label
print("OK")
