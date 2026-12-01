"""The date check finds a record's date in its quote: numeric with any dash, in Chinese numerals or
with an English month name.

Run: uv run -q --isolated --with jsonschema python -I tests/pipeline/test_date_in_quote.py

A reading of 2026-aiaa-region-vii-student-conference (first task c0574-1, 2026-12-01) set its abstract,
paper and registration deadlines to null because the check knew numeric months only. Readings on
2026-12-01 set dates to null for the same reason where a page wrote U+2011 between the numbers
(2027-pulima-art-award, 2026-taoyuan-yige-parade) or Chinese numerals (2026-cpra-global-couplet-2).
Prints OK, or fails with an AssertionError.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
from validate import date_in_quote  # noqa: E402

CASES = [
    # numeric forms, as before
    ("2026-11-16", "報名截止：2026/11/16（一）", "ok"),
    ("2026-11-16", "即日起至 115 年 11 月 16 日止", "ok"),
    ("2026-11-09", "收件至１１ 月９日", "no-year"),
    ("2026-11-27", "2026/11/27 23:59 前上傳", "ok"),
    ("2026-11-16", "11/6 截止", "missing"),
    # day before month
    ("2026-11-16", "Registration closes 16 November 2026", "ok"),
    ("2026-11-16", "Registration Deadline: 16 November at 11:59 p.m. Australian Eastern Time", "no-year"),
    ("2026-08-07", "Abstract Deadline: 31 July Extended to 7 August, 11:59PM Australian Eastern Time", "no-year"),
    ("2026-10-24", "Final Paper Deadline: 19 October Extended to 24 October", "no-year"),
    ("2026-11-16", "the 16th of November, 2026", "ok"),
    ("2026-11-16", "16-Nov-2026", "ok"),
    ("2026-11-05", "due 05 Nov 2026", "ok"),
    ("2026-11-30", "30 November 2026 – 1 December 2026", "ok"),
    ("2026-12-01", "30 November 2026 – 1 December 2026", "ok"),
    ("2026-11-01", "Registration: 1–16 November 2026", "ok"),
    ("2026-11-16", "Registration: 1–16 November 2026", "ok"),
    # month before day
    ("2026-08-07", "August 7", "no-year"),
    ("2026-11-16", "Entries close November 16, 2026.", "ok"),
    ("2026-11-05", "Entries close November 05, 2026.", "ok"),
    ("2026-11-16", "DEADLINE: NOVEMBER 16TH", "no-year"),
    ("2026-11-01", "opens November 1st, closes November 22nd", "no-year"),
    ("2026-11-22", "opens November 1st, closes November 22nd", "no-year"),
    ("2026-11-16", "Registration: November 1–16, 2026", "ok"),
    ("2026-11-16", "Registration: November 1-16, 2026", "ok"),
    # abbreviations
    ("2026-11-16", "Submit by Nov. 16, 2026", "ok"),
    ("2026-11-16", "Submit by Nov.16", "no-year"),
    ("2026-09-03", "Sept 3rd 2026", "ok"),
    ("2026-09-03", "3 Sept. 2026", "ok"),
    ("2026-09-03", "Sep 3, 2026", "ok"),
    # hyphen look-alikes between the numbers (bhuntr pages write U+2011)
    ("2027-03-05", "報名期間2027‑01‑05 10:00 ～ 2027‑03‑05 17:00", "ok"),
    ("2027-01-05", "報名期間2027‑01‑05 10:00 ～ 2027‑03‑05 17:00", "ok"),
    ("2027-06-11", "彩排116‑06‑11", "ok"),
    ("2026-11-26", "2026‐11‐26", "ok"),
    ("2026-11-26", "2026‒11‒26", "ok"),
    ("2026-11-26", "2026–11–26", "ok"),
    ("2026-11-26", "2026−11−26", "ok"),
    ("2026-11-26", "2026－11－26", "ok"),
    ("2026-11-16", "16‑Nov‑2026", "ok"),
    ("2026-11-16", "Registration: November 1‑16, 2026", "ok"),
    ("2026-11-26", "2026‑11‑27", "missing"),
    # Chinese numerals
    ("2026-07-01", "第二場於七月一日公告題目", "no-year"),
    ("2026-11-30", "十一月三十日截止收件", "no-year"),
    ("2026-12-31", "同年十二月三十一日公布決審成績", "no-year"),
    ("2026-11-30", "民國一一五年十一月三十日截止", "ok"),
    ("2026-11-30", "一百一十五年十一月三十日截止", "ok"),
    ("2026-11-30", "二〇二六年十一月三十日", "ok"),
    ("2026-11-30", "二零二六年十一月三十號", "ok"),
    ("2026-10-10", "十月十日", "no-year"),
    ("2026-11-21", "十一月廿一日", "no-year"),
    ("2026-11-30", "115年十一月三十日", "ok"),
    ("2026-11-30", "十一月二十日截止", "missing"),
    ("2026-11-03", "十一月三十日截止", "missing"),
    ("2026-01-11", "十一月一日", "missing"),
    ("2026-11-01", "十一月一日", "no-year"),
    # negative: another day, another month, a year or an hour taken for the day
    ("2026-11-16", "Registration closes 6 November 2026", "missing"),
    ("2026-11-16", "Registration closes 16 October 2026", "missing"),
    ("2026-11-16", "Registration closes 116 November", "missing"),
    ("2026-11-02", "Results in November 2026", "missing"),
    ("2026-11-11", "Closes in November 11:59 p.m.", "missing"),
    ("2026-03-05", "Remarkable 5 entries", "missing"),
    ("2026-11-16", "SEPT 16, 2026", "missing"),
    ("2026-11-02", "Round 1 October 15, Round 2 November 30, 2026", "missing"),
    ("2026-10-01", "Round 1 October 15, Round 2 November 30, 2026", "missing"),
    ("2026-11-30", "Entry fee $30 November 16, 2026", "missing"),
    ("2026-11-30", "Submit by 11:30 November 2, 2026", "missing"),
    ("2026-11-11", "16 November 11:59 p.m.", "missing"),
    ("2026-05-10", "Students in Grade 10 may apply; closes 2026/06/01", "missing"),
    ("2026-05-03", "Teams of 3 may enter. Deadline 2026", "missing"),
]

for iso, quote, want in CASES:
    got = date_in_quote(iso, quote)
    assert got == want, f"{iso} in {quote!r}: {got}, expected {want}"
print("OK")
