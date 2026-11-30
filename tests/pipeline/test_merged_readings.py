"""Fixture run: the readings of a record merged from several readings are given each merged reading's
documents; a record never merged is read from the same documents as before.

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_merged_readings.py

It copies pipeline/ and data/schema/ into a temporary folder, loads the three regional records of the
57th 全國技能競賽 and one unmerged record (fixtures/national-skills-57.json, frozen from the
repository) with their candidates, and serves every document from memory: nothing is fetched and
nothing in the repository is written. Prints OK, or fails with an AssertionError.
"""
import collections
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
FIXTURE = json.loads((HERE / "fixtures/national-skills-57.json").read_text(encoding="utf-8"))
NORTH, CENTRAL, SOUTH = "2026-national-skills-north", "2026-national-skills-central", "2026-national-skills-south-57"
OTHER = "2026-trpec-kuayue-math"
RECS = {r["id"]: r for r in FIXTURE["records"]}
# A rules document that only link-following finds: the announcement the north record was found
# through links it. Its link must still be followed when merged readings add documents.
PLAN = "https://www.csghs.tp.edu.tw/wp-content/uploads/doc/zs2221/北區分區技能競賽實施計畫.pdf"

tmp = Path(tempfile.mkdtemp(prefix="merged-readings-"))
shutil.copytree(REPO / "pipeline", tmp / "pipeline", ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(REPO / "data/schema", tmp / "data/schema")
os.environ["BUILD_DATE"] = "2026-11-30"
sys.path.insert(0, str(tmp / "pipeline"))
import daily  # noqa: E402
import extract  # noqa: E402

assert extract.ROOT == tmp, extract.ROOT


def fake_get(url):
    links = []
    if url in {f["url"] for f in RECS[NORTH]["found_via"]}:
        links = [{"text": "第57屆全國技能競賽北區分區技能競賽實施計畫", "url": PLAN}]
    return (f"text of {url}", links), None


extract.get = fake_get
extract.load_index = lambda: collections.defaultdict(lambda: {"kind": "html"})


def reset():
    shutil.rmtree(tmp / "data/contests", ignore_errors=True)
    shutil.rmtree(tmp / "work", ignore_errors=True)
    (tmp / "data/contests").mkdir(parents=True)
    for p in [tmp / "data/merged-readings.json", tmp / "data/same-contests.json", tmp / "upstream/manifest.json"]:
        p.unlink(missing_ok=True)
    for rec in FIXTURE["records"]:
        rec = json.loads(json.dumps(rec))
        rec["verification"].update(method="single", readers=["fixture"])  # open and read once: due a second reading
        (tmp / f"data/contests/{rec['id']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    daily.cq.save(json.loads(json.dumps(FIXTURE["candidates"])))


def readings(rid):
    """Queue `rid` to be read again, write its first-reading task, then (as if that reading passed)
    its second-reading task. Returns (first docs, second docs, candidate keys of the two, first task)."""
    daily.reread(SimpleNamespace(ids=[rid]))
    queue = daily.cq.load()
    cand = next(c for c in extract.first_todo(queue, 100) if c.get("record") == rid)
    assert extract.write_task(tmp / "work/1", cand, 1, cand.get("record")) is None
    first = json.loads((tmp / "work/1/task.json").read_text(encoding="utf-8"))
    cand["status"] = "done"
    cand.pop("second", None)  # as finish_first does when the reading passes
    pair = next(p for p in extract.second_todo(queue, 100) if p[1] == rid)
    assert extract.write_task(tmp / "work/2", pair[0], 2, rid) is None
    second = json.loads((tmp / "work/2/task.json").read_text(encoding="utf-8"))
    return first["docs"], second["docs"], (cand["key"], pair[0]["key"]), first


# 1. Never merged: the inputs before any merge.
reset()
north_plain, north_plain_2, keys, task = readings(NORTH)
assert PLAN in north_plain and task["merged"] == [], north_plain
assert keys[0] == keys[1], keys
reset()
other_plain, other_plain_2, keys, _ = readings(OTHER)
assert keys[0] == keys[1], keys

# 2. Merge the three regional records as `pnpm daily same` does.
reset()
judged = extract.load_judged()
judged["same"] += [[NORTH, CENTRAL], [NORTH, SOUTH]]
extract.save_judged(judged)
queue = daily.cq.load()
# a central reading the re-check queued for a change in its documents, waiting when the merge runs
next(c for c in queue if c["key"] == "c0198").update(status="new", change="correction posted: 更正公告", note="主辦單位貼出更正，重新讀取")
next(c for c in queue if c["key"] == "c0100")["status"] = "given_up"  # a south one that retry() would revive
lines = extract.merge_duplicates(queue)
daily.cq.save(queue)
assert lines == [f"{CENTRAL}, {SOUTH} merged into {NORTH}"], lines
assert sorted(p.stem for p in (tmp / "data/contests").glob("*.json")) == sorted([NORTH, OTHER])
merged = json.loads((tmp / "data/merged-readings.json").read_text(encoding="utf-8"))
assert list(merged) == [NORTH] and [e["id"] for e in merged[NORTH]] == [CENTRAL, SOUTH], merged
for rid in (CENTRAL, SOUTH):
    entry = next(e for e in merged[NORTH] if e["id"] == rid)
    assert entry["edition"] == RECS[rid]["edition"]
    for rule in RECS[rid]["links"]["rules"]:
        assert rule["url"] in entry["docs"], (rid, rule["url"])
queue = daily.cq.load()
# the dropped readings' candidates only joined the record: none reads it, none waits to be read
for c in queue:
    if c["key"] in ("c0100", "c0198", "c0233", "c0760"):
        assert c["record"] == NORTH and c.get("joined") and c["status"] == "done", c
# the change is not lost: the record kept is read again, once, by the candidate that reads it
reader = extract.reading_candidate(queue, NORTH)
assert [c["key"] for c in queue if c["status"] in ("new", "failed", "search", "given_up")] == [reader["key"]]
assert reader["change"] == "correction posted: 更正公告" and reader["key"] in ("c0099", "c0197"), reader
assert [u["url"] for u in reader["urls"]] == [u["url"] for u in extract.reading_urls(RECS[NORTH])]
assert extract.retry(queue) == 0
# The merge runs again on every finish: nothing changes.
again = json.loads(json.dumps(queue))
assert extract.merge_duplicates(again) == [] and again == queue
assert json.loads((tmp / "data/merged-readings.json").read_text(encoding="utf-8")) == merged

# 3. The merged record's readings: its own documents and link-following as before, then each
#    merged reading's rules; the second reading gets the same documents with the same candidate.
north_merged, north_merged_2, keys, task = readings(NORTH)
merged_task = task
assert north_merged[:len(north_plain)] == north_plain, (north_merged, north_plain)
extra = north_merged[len(north_plain):]
assert extra == task["merged"] and extra, task
for rid in (CENTRAL, SOUTH):
    for rule in RECS[rid]["links"]["rules"]:
        assert rule["url"] in north_merged, (rid, rule["url"])
assert len(set(north_merged)) == len(north_merged)
assert north_merged_2 == north_merged and keys[0] == keys[1], (keys, north_merged_2)
md = (tmp / "work/1/task.md").read_text(encoding="utf-8")
assert md.count("merged into this record") == len(extra)

# 4. Two merges in turn, the fuller reading not the kept id's: the kept id's own first reading
#    stays a merged reading, and the reading whose content the record holds is not one. All three
#    were written on one day, as duplicates of one round are.
reset()
for rid in (NORTH, CENTRAL, SOUTH):
    path = tmp / f"data/contests/{rid}.json"
    path.write_text(json.dumps(dict(json.loads(path.read_text(encoding="utf-8")), updated="2026-11-30"), ensure_ascii=False))
judged = extract.load_judged()
judged["same"] += [[NORTH, CENTRAL]]  # the same day and first seen together: central's id is kept, north is fuller
extract.save_judged(judged)
queue = daily.cq.load()
assert extract.merge_duplicates(queue) == [f"{NORTH} merged into {CENTRAL} (content of {NORTH})"]
kept = json.loads((tmp / f"data/contests/{CENTRAL}.json").read_text(encoding="utf-8"))
assert kept["links"] == RECS[NORTH]["links"]
assert all(c.get("joined") for c in queue if c["key"] in ("c0198", "c0233"))  # central's own readings
assert not any(c.get("joined") for c in queue if c["key"] in ("c0099", "c0197"))  # north's: the content kept
judged["same"] += [[CENTRAL, SOUTH]]
extract.save_judged(judged)
assert extract.merge_duplicates(queue) == [f"{SOUTH} merged into {CENTRAL}"]
merged = json.loads((tmp / "data/merged-readings.json").read_text(encoding="utf-8"))
assert [e["id"] for e in merged[CENTRAL]] == [CENTRAL, SOUTH], merged
assert merged[CENTRAL][0]["docs"] == extract.reading_docs(RECS[CENTRAL])
daily.cq.save(queue)
docs, docs_2, keys, _ = readings(CENTRAL)
for rid in (NORTH, CENTRAL, SOUTH):
    for rule in RECS[rid]["links"]["rules"]:
        assert rule["url"] in docs, (rid, rule["url"])
assert docs_2 == docs and keys[0] == keys[1] and keys[0] in ("c0099", "c0197"), keys

# 5. The record never merged: the same documents as before the merge, in both readings.
other_merged, other_merged_2, keys, _ = readings(OTHER)
assert other_merged == other_plain and other_merged_2 == other_plain_2 == other_plain, (other_merged, other_plain)

# 6. Bounds: merged documents never displace the record's own or what its links lead to, at most
#    MERGED_DOCS of them are added, and they alone do not make a task.
cand = {"key": "x", "title": RECS[NORTH]["title"], "urls": extract.reading_urls(RECS[NORTH])}
own, _ = extract.gather(cand)
many = [[f"https://example.org/{i}/{j}.pdf" for j in range(3)] for i in range(6)]
docs, _ = extract.gather(cand, merged=many)
assert [d["url"] for d in docs[:len(own)]] == [d["url"] for d in own] and PLAN in [d["url"] for d in own]
added = [d["url"] for d in docs[len(own):]]
assert len(added) == extract.MERGED_DOCS and added[:6] == [m[0] for m in many], added  # each reading's first, first
real_get = extract.get
extract.get = lambda url: (fake_get(url) if "example.org" in url else (None, "HTTPError: 404"))
reset()
(tmp / "data/merged-readings.json").write_text(json.dumps({NORTH: [{"id": "x", "edition": RECS[NORTH]["edition"], "docs": many[0]}]}))
problem = extract.write_task(tmp / "work/3", cand, 1, NORTH)
assert problem and problem.startswith("no document could be fetched"), problem
extract.get = real_get

# 7. A reread whose page now shows another edition may not quote the documents merged into the
#    record of the earlier one: check.py and finish refuse it (reading_shape); the same edition may.
later = json.loads(json.dumps(RECS[NORTH]))
later.update(edition="第 58 屆", title=later["title"].replace("57", "58"))
later["dates"][0]["evidence"][0]["url"] = merged_task["merged"][0]
assert merged_task["record_edition"]["edition"] == RECS[NORTH]["edition"]
kind, problems = extract.reading_shape(later, merged_task)
assert kind == "record" and problems and "another edition" in problems[0], problems
same = json.loads(json.dumps(RECS[NORTH]))
same["dates"][0]["evidence"][0]["url"] = merged_task["merged"][0]
assert extract.reading_shape(same, merged_task) == ("record", []), extract.reading_shape(same, merged_task)
assert extract.reading_shape(later, dict(merged_task, merged=[])) == ("record", [])
assert extract.reading_shape(dict(later, edition=58), merged_task) == ("record", [])  # left to the schema check

shutil.rmtree(tmp)
print(f"OK: {NORTH} read from {len(north_plain)} documents before the merge and {len(north_merged)} after "
      f"({len(extra)} of {CENTRAL} and {SOUTH}); {OTHER} from the same {len(other_plain)}")
