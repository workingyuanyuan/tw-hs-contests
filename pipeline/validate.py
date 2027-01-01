"""Check every record in data/contests/ and report its verification level.

Run: uv run --isolated --with jsonschema python -I pipeline/validate.py

The level is computed here, never written by the agent that extracted the record:
  (key facts: the deadline and who may enter)
  verified    key facts pass the checks and two independent readings agreed
  checked     key facts pass the checks, one reading
  unverified  at least one key fact has no checked support, or two readings disagreed

Exit code 1 when any record has an error.
"""
import json
import re
import unicodedata
import sys
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import NamedTuple

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parent.parent
# The facts a page needs. Attendance and fee are checked when given and left off the page when unknown.
KEY_FACTS = ("deadline", "eligibility")
SCHEMA = json.loads((ROOT / "data/schema/contest.schema.json").read_text(encoding="utf-8"))
CACHE = ROOT / "cache"
DEADLINES = {"registration_deadline", "submission_deadline"}



# A deadline whose label says it is for entrants already through a round, not for new entrants.
LATER_ROUND = re.compile(r"決賽|複賽|複審|入圍|晉級|決選|補件")
# ...except the end of the schools' own round, when schools register their entries with the organizer
# (「高中組校內科展辦畢及決賽線上報名截止」): for a contest entered through the school, that is its deadline.
SCHOOL_ROUND_END = re.compile(r"校內[^，。；]*?(辦畢|辦理完畢|完成)")
QUALIFIED = re.compile(r"入圍|晉級")
# A contest that is itself a 複賽, its first round held in each school (「化工群116年專題實作及創意競賽複賽」):
# its 「複賽線上報名截止」 is the deadline of a new entrant.
OWN_SEMIFINAL = re.compile(r"複賽[」』）)]?$")
# A deadline one school sets for its own students when it forwards another organizer's contest
# (「國立斗六高中學生校內報名截止」): not the contest's, for no other school's students. It neither opens
# nor closes the contest, and it is no supported deadline (KEY_FACTS). A label that addresses every school
# (「各校統一校內收件截止」) is the organizer's.
ONE_SCHOOL = re.compile(r"校內[^，。；、]{0,4}?(報名|收件|繳件)")
EVERY_SCHOOL = re.compile(r"各校|各學校|各高")
# A deadline for a division of other levels only (「大專組報名截止」, 「國中小組初賽線上報名…截止」). When the
# record gives one that holds for senior-high students too, the catalogue's readers meet that one.
OTHER_LEVELS = re.compile(r"(國小|國中小|國中|大專|大學|研究所|社會)[^、，,（）()高]{0,8}組")
SENIOR_HIGH = re.compile(r"高中|高職|高級中等|五專|各組")
# A division that enters at the final, its first round held inside each school (「高中組決賽線上報名截止」 beside
# 「國小組、國中組初賽線上報名截止」): the final's registration is where a new entrant of that division joins.
FIRST_ROUND = re.compile(r"初賽|初審|初選")
FINAL_ENTRY = re.compile(r"(高中|高職|高級中等)[^、，,（）()]{0,6}組[^，。；（）()]{0,4}決賽[^，。；（）()]{0,6}報名")
FINAL_LEFT = re.compile(r"入圍|晉級|補件|複賽|複審")
TODAY = os.environ.get("BUILD_DATE") or datetime.now(timezone(timedelta(hours=8))).date().isoformat()
# Taiwan time of day, so that a deadline at noon is passed by an evening build. Empty under
# BUILD_DATE: a fixed build date compares whole days.
NOW = "" if os.environ.get("BUILD_DATE") else datetime.now(timezone(timedelta(hours=8))).strftime("%H:%M")


def counts(label: str) -> bool:
    """Whether a registration or submission deadline with this label binds new entrants (entry_deadline)."""
    if one_school(label):
        return False
    if not LATER_ROUND.search(label):
        return True
    return bool(SCHOOL_ROUND_END.search(label)) and not QUALIFIED.search(label)


def one_school(label: str) -> bool:
    return bool(ONE_SCHOOL.search(label)) and not EVERY_SCHOOL.search(label)


def organizers_deadline(d) -> bool:
    """Whether an entry of `dates` is a registration or submission deadline that the organizer sets, with its date."""
    return d["kind"] in DEADLINES and bool(d["date"]) and not one_school(d["label"])


def for_senior_high(label: str) -> bool:
    return not OTHER_LEVELS.search(label) or bool(SENIOR_HIGH.search(label))


def final_entry(label: str) -> bool:
    return bool(FINAL_ENTRY.search(label)) and not FINAL_LEFT.search(label)


def straight_to_final(rec) -> bool:
    """Whether only divisions of other levels register for a first round, so that senior high joins at
    the final (final_entry)."""
    first = [d["label"] for d in rec["dates"] if d["kind"] == "registration_deadline" and FIRST_ROUND.search(d["label"])]
    return bool(first) and not any(for_senior_high(label) for label in first)


def entry_deadline(rec, today: str = TODAY, now: str = NOW):
    """The deadline a new entrant must meet, as (date, time or ""); None when the documents give no deadline
    of the organizer's. contest_state says whether the contest is still open.

    Deadlines for entrants already through a round (LATER_ROUND, but for SCHOOL_ROUND_END and the 複賽
    of a contest that is a 複賽, OWN_SEMIFINAL) and one school's own deadline (ONE_SCHOOL) do not count; the registration for a final that senior high enters
    directly does (straight_to_final). Registration deadlines count; without any,
    submission deadlines do; deadlines of a division of other levels only (OTHER_LEVELS) count after
    both. When the labels leave out every deadline (「決賽網路報名截止」 as the only one, its first round held in
    each county; 「收件截止（完成作品補件）」), the organizer's deadlines count all the same, those for entrants
    already through a round (QUALIFIED) last: a deadline is never unknown because of its label. While the
    documents name a new entrant's deadline without its date (「初賽報名截止：另行公布」), a later round's date that
    is still to come does not stand in for it. Of those found, the first not yet passed at
    `today` `now` (a deadline without a time lasts the whole day; a contest in stages or batches is
    open while one stage is), else the last one: then the contest is closed. Pages, archive,
    re-check and the comparison of two readings use this date."""
    direct = straight_to_final(rec)
    semifinal = bool(OWN_SEMIFINAL.search((rec.get("title") or "").strip()))

    def binds_new(label):
        return counts(label.replace("複賽", "") if semifinal else label)

    def dated(binds):
        for senior_high in (True, False):
            for kind in ("registration_deadline", "submission_deadline"):
                if found := sorted((d["date"], d["time"] or "") for d in rec["dates"]
                                   if d["kind"] == kind and organizers_deadline(d) and binds(d)
                                   and for_senior_high(d["label"]) == senior_high):
                    return found
        return []
    found = dated(lambda d: binds_new(d["label"])
                  or direct and d["kind"] == "registration_deadline" and final_entry(d["label"]))
    if not found:
        found = dated(lambda d: not QUALIFIED.search(d["label"])) or dated(lambda d: True)
        undecided = any(d["kind"] in DEADLINES and not d["date"] and binds_new(d["label"]) for d in rec["dates"])
        if undecided and found and not passed(found[-1], today, now):
            return None
    if not found:
        return None
    return next((d for d in found if not passed(d, today, now)), found[-1])


def passed(deadline, today: str = TODAY, now: str = NOW) -> bool:
    """True when a (date, time or "") deadline is over at `today` `now`, Taiwan time."""
    day, time = deadline
    return day < today or (day == today and bool(time) and bool(now) and time < now)


class State(NamedTuple):
    """`name`: "open", "closed" or "cancelled". `deadline`: entry_deadline, kept in every state; None only
    for a record whose documents give no deadline of the organizer's, which gets no page (KEY_FACTS) and
    counts as open, so that it is still watched and read again."""
    name: str
    deadline: tuple | None


def registration_full(rec) -> bool:
    """Only the organizer's explicit notice for this edition, not 「額滿即止」 or 大專組 alone."""
    official = rec.get("links", {}).get("official")
    return official == "https://sustaintravelai.nkut.net/" and any(
        ev["url"] == official and normalize(ev.get("quote", "")) == "報名截止日期：2026/12/23(大專組)、12/30(高中職組)，皆已額滿"
        for d in rec["dates"] if d["kind"] == "registration_deadline" and d.get("basis") == "quote"
        and for_senior_high(d["label"])
        for ev in d.get("evidence", [])
    )


def contest_state(rec, today: str = TODAY, now: str = NOW) -> State:
    """Whether a contest is open, closed or cancelled at `today` `now`, Taiwan time. The only place that
    decides it: the pages, triage, the queue and the re-check ask here."""
    due = entry_deadline(rec, today, now)
    if rec.get("cancelled"):
        return State("cancelled", due)
    return State("closed" if due and (passed(due, today, now) or registration_full(rec)) else "open", due)


# Look-alikes some PDFs carry in place of ideographs: CJK compatibility ideographs (「年」 for 「年」),
# Kangxi radicals and CJK radical supplements (「⽣」 for 「生」)
LOOKALIKES = re.compile(r"[\u2e80-\u2eff\u2f00-\u2fdf\uf900-\ufaff\U0002f800-\U0002fa1f]")


# Zero-width characters some PDFs put between digits (「10\u200b月\u200b23」)
ZERO_WIDTH = re.compile(r"[\u200b-\u200d\u2060\ufeff]")
WIDE_DIGITS = str.maketrans("０１２３４５６７８９", "0123456789")


def cjk_canon(text: str) -> str:
    """The characters a reader types for those look-alikes (NFKC, one character at a time), without
    zero-width characters, which count as spaces; nothing else in the text changes."""
    return ZERO_WIDTH.sub(" ", LOOKALIKES.sub(lambda m: unicodedata.normalize("NFKC", m.group(0)), text))


def normalize(text: str) -> str:
    # a quote matches whichever of the two forms it was written in
    return re.sub(r"\s+", "", cjk_canon(text))


class Cache:
    """The cached texts of fetched documents (cache/, not committed).

    strict: a document missing from the cache is an error. Used for a reading just written, whose
    documents were fetched in this run. Otherwise a missing document leaves its quotes as they were
    checked when the record was written (a fresh clone has no cache; closed contests are not fetched
    again), and the record keeps its level. A document marked gone (its server answered 404 or 410)
    is an error in either mode."""

    GONE = object()

    def __init__(self, strict: bool = False):
        self.strict = strict
        path = CACHE / "index.json"
        self.index = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.texts = {}

    def text(self, url):
        if url not in self.index:
            return None
        if self.index[url].get("gone"):
            return self.GONE
        if url not in self.texts:
            path = CACHE / f"{self.index[url]['sha256']}.txt"
            self.texts[url] = normalize(path.read_text(encoding="utf-8")) if path.exists() else None
        return self.texts[url]


# English month names, written capitalised or in capitals ("may" is also a verb)
MONTH_NAMES = ("January|Jan", "February|Feb", "March|Mar", "April|Apr", "May", "June|Jun", "July|Jul",
               "August|Aug", "September|Sept|Sep", "October|Oct", "November|Nov", "December|Dec")

# Dashes that separate the numbers of a date or the ends of a range: ASCII hyphen-minus and the
# look-alikes some pages write instead ("2026‑11‑26" with U+2011, which NFKC leaves as U+2010):
# hyphen, non-breaking hyphen, figure dash, en dash, em dash, minus sign, full-width hyphen-minus
DASH = "\\-\u2010\u2011\u2012\u2013\u2014\u2212\uff0d"

# Chinese numerals before 年, 月, 日 or 號 (七月一日, 十一月三十日, 民國一一五年, 一百一十五年)
ZH_DIGITS = {c: i for i, c in enumerate("〇一二三四五六七八九")} | {"零": 0, "兩": 2}
ZH_UNITS = {"十": 10, "廿": 20, "卅": 30, "百": 100, "千": 1000}
ZH_NUMBER = re.compile(rf"[{''.join(ZH_DIGITS)}{''.join(ZH_UNITS)}]+(?=\s*[年月日號])")


def zh_number(text: str) -> int:
    """A Chinese numeral as a number: without units digit by digit (一一五, 二〇二六), else by its
    units (一百一十五, 十一, 三十, 廿一)."""
    if not any(c in ZH_UNITS for c in text):
        return int("".join(str(ZH_DIGITS[c]) for c in text))
    total = digit = 0
    for c in text:
        if c in ZH_DIGITS:
            digit = ZH_DIGITS[c]
        elif c in "廿卅":  # twenty, thirty: a tens digit of their own
            total, digit = total + ZH_UNITS[c], 0
        else:
            total, digit = total + (digit or 1) * ZH_UNITS[c], 0
    return total + digit


def date_in_quote(iso: str, quote: str) -> str:
    """'ok', 'no-year' or 'missing': do the month and day (and year) of iso appear in quote?

    Month and day may be numeric (11/16, 11-16 or 11‑16 with any dash in DASH, 11 月 16 日), in
    Chinese numerals (十一月十六日, 民國一一五年) or English in either order (16 November,
    16th of Nov., November 16, Sept 3rd), either end of a range included (November 1–16, 1–16 November)."""
    y, m, d = (int(x) for x in iso.split("-"))
    q = re.sub(r"\s+", " ", cjk_canon(quote).translate(WIDE_DIGITS))  # 「11 月９日」
    q = ZH_NUMBER.sub(lambda n: str(zh_number(n.group(0))), q)  # 「十一月三十日」 → 「11月30日」
    names = "|".join(n for short in MONTH_NAMES[m - 1].split("|") for n in (short, short.upper()))
    name = rf"(?<![A-Za-z])(?:{names})(?![A-Za-z])\.?"
    sfx = r"(?:st|nd|rd|th|ST|ND|RD|TH)?"
    day = rf"(?<![\d:$])0?{d}{sfx}"  # not the minutes of a time or an amount ("11:30", "$30")
    rng = rf"\s*[{DASH}]\s*\d{{1,2}}{sfx}"
    md = (re.search(rf"(?<!\d)0?{m}\s*[/{DASH}.月]\s*0?{d}(?!\d)", q)
          # the month is not followed by a day of its own ("Round 1 October 15")
          or re.search(rf"{day}(?!\d)(?:{rng})?[\s{DASH}.]*(?:of\s+)?{name}(?![\s,{DASH}]*\d{{1,2}}{sfx}(?![\d:.]))", q)
          # not the hour of a time that follows the month ("November 11:59")
          or re.search(rf"{name}[\s{DASH},]*(?:\d{{1,2}}{sfx}\s*[{DASH}]\s*)?{day}(?![\dA-Za-z]|[.:]\d)", q))
    if not md:
        return "missing"
    if re.search(rf"(?<!\d)({y}|{y - 1911})(?!\d)", q):
        return "ok"
    return "no-year"


# Personal contact details must not be copied into a record, not even inside a quote.
CONTACT = [
    ("e-mail address", re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")),
    ("phone number", re.compile(r"(?<!\d)(\(?0\d{1,2}\)?[-\s]?\d{3,4}[-\s]?\d{3,4}|09\d{2}[-\s]?\d{3}[-\s]?\d{3})(?!\d)")),
]


def contact_details(rec) -> list:
    text = json.dumps({k: v for k, v in rec.items() if k not in ("links", "found_via")}, ensure_ascii=False)
    text = re.sub(r'"url": "[^"]*"', "", text)
    return [name for name, pattern in CONTACT if pattern.search(text)]


# Page text is about the contest: never about the record, the page or the site, and never about what a
# document leaves out (the fact is left out instead). The prose ledger reads the rest (scripts/prose-review.mjs).
SELF_TEXT = re.compile(r"本紀錄|本記錄|本頁|本站|本目錄|未載|未提及|未顯示|未列出|未註明|未明列")


def own_text(value, key=""):
    """The record's own wording: every string outside evidence, links, found_via and the script's notes."""
    if key in ("evidence", "links", "found_via", "url", "verification"):
        return
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for k, v in value.items():
            yield from own_text(v, k)
    elif isinstance(value, list):
        for v in value:
            yield from own_text(v, key)


def check_fact(name, fact, unknown, cache, errors, warnings):
    """Return True when the fact is supported: a checked quote, or documents read that say nothing."""
    basis, evidence = fact["basis"], fact["evidence"]
    if basis == "unread":
        if not unknown:
            errors.append(f"{name}: basis is 'unread' but a value is given")
        return False
    if not evidence:
        errors.append(f"{name}: basis '{basis}' needs at least one evidence entry")
        return False
    ok = True
    quotes = 0
    if basis == "absent":
        short = [ev["url"] for ev in evidence if cache.index.get(ev["url"], {}).get("pages_unread")]
        if short:
            errors.append(f"{name}: basis 'absent' rests on a document with pages not read: {short[0]}; use unknown")
            ok = False
    for ev in evidence:
        text = cache.text(ev["url"])
        if text is Cache.GONE:
            errors.append(f"{name}: the evidence document was removed ({cache.index[ev['url']]['gone']}): {ev['url']}")
            ok = False
            continue
        if text is None:
            if cache.strict:
                errors.append(f"{name}: evidence document is not in the cache: {ev['url']}")
                ok = False
            else:
                quotes += "quote" in ev
            continue
        if "quote" in ev:
            quotes += 1
            if len(normalize(ev["quote"])) < 2 or normalize(ev["quote"]) not in text:
                errors.append(f"{name}: quote not found in the document: {ev['quote'][:40]}")
                ok = False
    if basis == "quote" and quotes == 0:
        errors.append(f"{name}: basis 'quote' but no evidence carries a quote")
        ok = False
    return ok


def check(path: Path, cache: Cache):
    errors, warnings = [], []
    try:
        rec = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"not valid JSON: {e}"], [], "unverified"
    schema_errors = sorted(Draft202012Validator(SCHEMA).iter_errors(rec), key=lambda e: list(e.path))
    if schema_errors:
        return [f"{'/'.join(map(str, e.path)) or '(root)'}: {e.message[:160]}" for e in schema_errors], [], "unverified"

    for name in contact_details(rec):
        errors.append(f"personal contact detail in the record ({name}): leave it out, even inside a quote")
    for text in own_text(rec):
        m = SELF_TEXT.search(text)
        if m:
            errors.append(f"wording about the record or about what a document leaves out ({m.group(0)}): {text[:60]}")

    if rec["id"] != path.stem:
        errors.append(f"id '{rec['id']}' does not match the file name")

    supported = {}
    el = rec["eligibility"]
    supported["eligibility"] = check_fact("eligibility", el, not el["levels"], cache, errors, warnings)
    for key, unknown in (("attendance", rec["attendance"]["value"] == "unknown"),
                         ("fee", rec["fee"]["value"] == "unknown"),
                         ("ai_policy", rec["ai_policy"]["value"] == "unknown"),
                         ("prizes", rec["prizes"]["text"] is None)):
        supported[key] = check_fact(key, rec[key], unknown, cache, errors, warnings)

    deadline_ok = False
    for i, d in enumerate(rec["dates"]):
        name = f"dates[{i}] {d['label']}"
        ok = check_fact(name, d, d["date"] is None, cache, errors, warnings)
        if d["date"]:
            try:
                date.fromisoformat(d["date"])
            except ValueError:
                errors.append(f"{name}: {d['date']} is not a real date")
                continue
            if d["basis"] == "absent":
                errors.append(f"{name}: a date cannot rest on basis 'absent'")
                ok = False
            if ok:
                found = [date_in_quote(d["date"], ev["quote"]) for ev in d["evidence"] if "quote" in ev]
                if "ok" in found:
                    pass
                elif "no-year" in found:
                    warnings.append(f"{name}: the quote gives month and day but no year")
                else:
                    errors.append(f"{name}: {d['date']} does not appear in its quote")
                    ok = False
        if d["kind"] in DEADLINES and one_school(d["label"]):
            warnings.append(f"{name}: one school's own deadline for its students is kind 'other'; "
                            "registration and submission deadlines are the organizer's")
        elif ok and organizers_deadline(d):
            deadline_ok = True
    supported["deadline"] = deadline_ok and entry_deadline(rec) is not None

    urls = [rec["links"]["official"], rec["links"]["registration"]]
    urls += [l["url"] for l in rec["links"]["rules"]] + [f["url"] for f in rec["found_via"]]
    if not any(urls):
        errors.append("no link at all: a reader could not find the contest")

    v = rec["verification"]
    key_ok = all(supported[k] for k in KEY_FACTS)
    if v["method"] in ("migrated", "disputed") or not v["last_verified"] or not key_ok:
        level = "unverified"
        missing = [k for k in KEY_FACTS if not supported[k]]
        if missing:
            warnings.append("no checked support for: " + ", ".join(missing))
    else:
        level = "verified" if v["method"] == "dual" else "checked"
    return errors, warnings, level


def main():
    cache = Cache()
    failed = 0
    levels = {}
    for path in sorted((ROOT / "data/contests").glob("*.json")):
        errors, warnings, level = check(path, cache)
        levels[level] = levels.get(level, 0) + 1
        print(f"{'ERROR' if errors else 'ok':5} {level:10} {path.name}")
        for e in errors:
            print(f"      error: {e}")
        for w in warnings:
            print(f"      note:  {w}")
        failed += bool(errors)
    print(f"\n{sum(levels.values())} records, {failed} with errors; " + ", ".join(f"{k} {n}" for k, n in sorted(levels.items())))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
