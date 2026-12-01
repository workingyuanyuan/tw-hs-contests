"""Fixture run: a task folder never gives its reader an example record of the task's own contest.

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_example_swap.py

It copies pipeline/ and data/schema/ into a temporary folder and serves every document from memory:
nothing is fetched and nothing in the repository is written. pipeline/example.json is the 2026
智慧永續循環 contest of 東海大學; a reading of that contest (first task c0268-1, 2026-12-01) was given it.
Prints OK, or fails with an AssertionError.
"""
import collections
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent

tmp = Path(tempfile.mkdtemp(prefix="example-swap-"))
shutil.copytree(REPO / "pipeline", tmp / "pipeline", ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(REPO / "data/schema", tmp / "data/schema")
(tmp / "data/contests").mkdir(parents=True)
os.environ["BUILD_DATE"] = "2026-12-01"
sys.path.insert(0, str(tmp / "pipeline"))
import extract  # noqa: E402

assert extract.ROOT == tmp, extract.ROOT
FIRST = json.loads((tmp / "pipeline/example.json").read_text(encoding="utf-8"))
SECOND = json.loads((tmp / "pipeline/example-2.json").read_text(encoding="utf-8"))
assert FIRST["id"] == "2026-thu-smart-sustainability" and SECOND["id"] != FIRST["id"]
assert not extract.of_contest(SECOND, {"title": FIRST["title"]}, FIRST["id"], extract.cq.record_urls(FIRST))
THU = FIRST["links"]["official"]
SCHOOL = "https://www.mlaivs.mlc.edu.tw/ischool/public/news_view/show.php?nid=26725"  # a school's announcement of it
LINKS = {}  # url -> the links its page holds


def fake_get(url):
    return (f"text of {url}", LINKS.get(url, [])), None


extract.get = fake_get
extract.load_index = lambda: collections.defaultdict(lambda: {"kind": "html"})


def example_of(title, urls, record=None, reading=1):
    """Write a task folder for a candidate and return the id of the example record it was given, or None."""
    cand = {"key": "c9999", "title": title, "urls": [{"url": u, "role": "announcement"} for u in urls]}
    folder = tmp / "work/task"
    assert extract.write_task(folder, cand, reading, record) is None
    path = folder / "example.json"
    return json.loads(path.read_text(encoding="utf-8"))["id"] if path.exists() else None


def write_record(rid, title, folder="data/contests"):
    rec = dict(json.loads(json.dumps(FIRST)), id=rid, title=title)
    (tmp / folder).mkdir(parents=True, exist_ok=True)
    (tmp / folder / f"{rid}.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")


# 1. An unrelated contest gets the first example.
assert example_of("第 5 屆全國高中職英文短文寫作比賽", ["https://example.org/essay"]) == FIRST["id"]
# 2. Each sign alone. The record's id (no record file, so no title to read):
assert example_of("專題競賽公告", ["https://example.org/a"], FIRST["id"]) == SECOND["id"]
#    the record's title, under another id:
write_record("2026-other-key", FIRST["title"])
assert example_of("專題競賽公告", ["https://example.org/a"], "2026-other-key") == SECOND["id"]
#    a record set aside in data/stale/:
write_record("2026-stale-key", FIRST["title"], "data/stale")
assert example_of("專題競賽公告", ["https://example.org/a"], "2026-stale-key") == SECOND["id"]
#    a link the candidate gives, written as the example writes it, decoded, in upper case, with a query:
for url in (THU, urllib.parse.unquote(THU), re.sub(r"%[0-9a-f]{2}", lambda m: m.group(0).upper(), THU),
            THU + "?lang=zh", THU.replace("https://", "http://www.")):
    assert example_of("轉知東海大學工學院辦理專題競賽", [url]) == SECOND["id"], url
#    a link reached by following links, and a link a document holds but that was not followed:
LINKS["https://example.org/b"] = [{"text": "簡章", "url": THU}]
assert example_of("東海大學工學院專題競賽", ["https://example.org/b"]) == SECOND["id"]
LINKS["https://example.org/c"] = [{"text": "其他公告", "url": THU}]
assert example_of("東海大學工學院專題競賽", ["https://example.org/c"]) == SECOND["id"]
#    the candidate's title:
assert example_of("東海大學「2026智慧永續循環技術研討會暨專題競賽」", ["https://example.org/d"]) == SECOND["id"]
#    a reading of the contest merged into the record, of another edition, whose documents are gone:
write_record("2026-joint-key", "聯合專題競賽")
(tmp / "data/merged-readings.json").write_text(json.dumps({"2026-joint-key": [
    {"id": "2025-thu-smart-sustainability", "edition": "2025", "title": "2025 某競賽", "docs": ["https://example.org/gone"]}]}))
assert example_of("聯合專題競賽", ["https://example.org/e"], "2026-joint-key") == SECOND["id"]
(tmp / "data/merged-readings.json").unlink()
# 3. The reading of 2026-12-01: the same contest under another wording of its title, found through a
#    school's announcement, reading the record again (first and second reading).
write_record(FIRST["id"], FIRST["title"])
assert example_of("2026智慧永續循環技術研討會暨專題競賽", [SCHOOL], FIRST["id"]) == SECOND["id"]
assert example_of("2026智慧永續循環技術研討會暨專題競賽", [SCHOOL], FIRST["id"], reading=2) == SECOND["id"]
# 4. The next edition, under a new id and on a new page.
write_record("2027-thu-smart-sustainability", "2027智慧永續循環技術論文暨專題競賽")
assert example_of("永續競賽", ["https://example.org/f"], "2027-thu-smart-sustainability") == SECOND["id"]
# 5. A title that shares only a common word (專題) is another contest.
assert example_of("2026全國高中職專題競賽", ["https://example.org/g"]) == FIRST["id"]
# 6. The second example's own contest gets the first.
assert example_of(SECOND["title"], [SECOND["links"]["official"]], SECOND["id"]) == FIRST["id"]
# 7. A contest of both examples is read with no example, not with an example of its own contest.
assert example_of("聯合公告", [THU, SECOND["links"]["official"]]) is None

shutil.rmtree(tmp)
print("OK")
