"""Fixture run: a second reading that says skip withholds the page; a reading again keeps the candidate's
documents; a personal parameter leaves a record's links.

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_second_skip.py

It copies pipeline/ and data/schema/ into a temporary folder: nothing is fetched and nothing in the
repository is written. Until 2026-12-16 a second reading's skip was dropped: 2027-taoyuan-youth-placemaking
kept its page at level checked after two second readings found a subsidy programme, not a contest.
Prints OK, or fails with an AssertionError.
"""
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent

tmp = Path(tempfile.mkdtemp(prefix="second-skip-"))
shutil.copytree(REPO / "pipeline", tmp / "pipeline", ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(REPO / "data/schema", tmp / "data/schema")
(tmp / "data/contests").mkdir(parents=True)
os.environ["BUILD_DATE"] = "2026-12-16"
sys.path.insert(0, str(tmp / "pipeline"))
import extract  # noqa: E402

assert extract.ROOT == tmp, extract.ROOT
NEWS = "https://bhuntr.example.org/c/1"
OFFICIAL = "https://youth.example.gov.tw/News_Content.aspx?n=1&s=2"
RULES_PDF = "https://ws.example.gov.tw/Download.ashx?u=abc"


def record(rid, method):
    rec = {"id": rid, "title": "青年行動計畫", "found_via": [{"name": "獎金獵人", "url": NEWS}],
           "links": {"official": OFFICIAL, "registration": None, "rules": []}, "dates": [],
           **{f: {"value": "unknown", "basis": "quote", "evidence": [{"url": NEWS, "quote": "q"}]}
              for f in ("eligibility", "attendance", "fee", "prizes", "ai_policy")},
           "verification": {"last_verified": "2026-12-09", "method": method, "unread": [], "note": None,
                            "readers": ["model-a"] if method == "single" else ["model-a", "model-b"]}}
    (tmp / f"data/contests/{rid}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    return rec


def reading(name, rid, out):
    folder = tmp / "work/tasks" / name
    folder.mkdir(parents=True)
    (folder / "task.json").write_text(json.dumps({"docs": [OFFICIAL, RULES_PDF], "record": rid}), encoding="utf-8")
    (folder / "out.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    (folder / "model.txt").write_text("model-c\n", encoding="utf-8")
    return folder


def load(rid):
    return json.loads((tmp / f"data/contests/{rid}.json").read_text(encoding="utf-8"))


# 1. A record read once: a second reading that says skip makes it disputed, with its reason and reader.
record("2027-fixture-single", "single")
cand = {"key": "c9998", "urls": [], "record": "2027-fixture-single"}
line = extract.finish_second(cand, reading("c9998-2", "2027-fixture-single", {"skip": "這是補助計畫，不是競賽。"}))
v = load("2027-fixture-single")["verification"]
assert line.startswith("second reading: disputed"), line
assert v["method"] == "disputed" and "補助計畫" in v["note"] and v["readers"] == ["model-a", "model-c"], v
assert cand["second"]["attempts"] == 1 and cand["second"]["note"] == "disputed (skip)", cand
# 2. Two readings that agreed stand: a later skip changes nothing.
record("2027-fixture-dual", "dual")
cand = {"key": "c9997", "urls": [], "record": "2027-fixture-dual"}
line = extract.finish_second(cand, reading("c9997-2", "2027-fixture-dual", {"skip": "不是競賽。"}))
assert line.startswith("no second reading") and load("2027-fixture-dual")["verification"]["method"] == "dual", line
# 3. Reading a record again keeps the documents its candidate had (asked for, found), not its announcements twice.
rec = load("2027-fixture-single")
keep = [{"url": NEWS, "role": "announcement", "name": "獎金獵人"}, {"url": OFFICIAL, "role": "rules", "name": ""},
        {"url": RULES_PDF, "role": "rules", "name": ""}]
urls = extract.reading_urls(rec, keep=keep)
assert [(u["url"], u["role"]) for u in urls] == [(OFFICIAL, "rules"), (RULES_PDF, "rules"), (NEWS, "announcement")], urls
assert [u["url"] for u in extract.reading_urls(rec)] == [OFFICIAL, NEWS]
# 4. A personal parameter leaves the links; the rest of the address stays as written.
clean = extract.clean_link
assert clean("http://www.gloje-chea.org/extend_reading.php?rely_id=255&user_name=x705") == \
    "http://www.gloje-chea.org/extend_reading.php?rely_id=255"
assert clean("https://a.example/p?user_name=x") == "https://a.example/p"
assert clean("https://a.example/p?user_name=x&b=%E5%85%AC#top") == "https://a.example/p?b=%E5%85%AC#top"
assert clean("https://a.example/p?user=x&id=2") == "https://a.example/p?user=x&id=2"
assert clean(None) is None
rec = record("2027-fixture-links", "single")
rec["links"].update(official=OFFICIAL + "&user_name=x", rules=[{"name": "簡章", "url": RULES_PDF + "&user_name=x"}])
(tmp / "data/contests/2027-fixture-links.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
assert extract.clean_all_links() == ["2027-fixture-links"]
links = load("2027-fixture-links")["links"]
assert links["official"] == OFFICIAL and links["rules"][0]["url"] == RULES_PDF, links
assert extract.clean_all_links() == []

shutil.rmtree(tmp)
print("OK")
