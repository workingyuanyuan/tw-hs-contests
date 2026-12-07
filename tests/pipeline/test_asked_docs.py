"""Fixture run: documents a reader asked for stay with the candidate, so a later reading has them unasked.

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_asked_docs.py

It copies pipeline/ and data/schema/ into a temporary folder and serves every document from memory:
nothing is fetched and nothing in the repository is written. On 2026-12-07 the second readings of
c0808, c0836 and c0839 asked again for the documents their first readings had asked for, one round each.
Prints OK, or fails with an AssertionError.
"""
import collections
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent

tmp = Path(tempfile.mkdtemp(prefix="asked-docs-"))
shutil.copytree(REPO / "pipeline", tmp / "pipeline", ignore=shutil.ignore_patterns("__pycache__"))
shutil.copytree(REPO / "data/schema", tmp / "data/schema")
(tmp / "data/contests").mkdir(parents=True)
os.environ["BUILD_DATE"] = "2026-12-07"
sys.path.insert(0, str(tmp / "pipeline"))
import extract  # noqa: E402

assert extract.ROOT == tmp, extract.ROOT
NEWS = "https://school.example.org/news/1"
RULES = "https://organizer.example.org/rules.pdf"
FORM = "https://organizer.example.org/form.pdf"
GONE = "https://organizer.example.org/gone.pdf"
LINKS = {NEWS: [{"text": "其他公告", "url": u} for u in (RULES, FORM, GONE)]}  # scores too low to be followed


def fake_get(url):
    if url == GONE:
        return None, "HTTP 404"
    return (f"text of {url}", LINKS.get(url, [])), None


extract.get = fake_get
extract.load_index = lambda: collections.defaultdict(lambda: {"kind": "html"})


def task_docs(folder):
    return json.loads((folder / "task.json").read_text(encoding="utf-8"))["docs"]


def answer(folder, out):
    (folder / "out.json").write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")


cand = {"key": "c9999", "title": "全國戲劇節", "urls": [{"url": NEWS, "role": "announcement", "name": ""}]}
first = tmp / "work/tasks/c9999-1"
# 1. The first reading has only the announcement and asks for the rules, the form and a page that is gone.
assert extract.write_task(first, cand, 1) is None and task_docs(first) == [NEWS]
answer(first, {"need": [RULES, FORM, GONE]})
assert extract.finish_first(cand, first).startswith("asks for 3")
# 2. Read again with them; it settles (a skip is the simplest settled answer). What the folder got is kept.
assert extract.write_task(first, cand, 1) is None and set(task_docs(first)) == {NEWS, RULES, FORM}
answer(first, {"skip": "fixture"})
extract.finish_first(cand, first)
urls = [u["url"] for u in cand["urls"]]
assert "need" not in cand and urls == [NEWS, RULES, FORM], urls  # the page that is gone is not kept
# 3. A second reading gets them without asking.
second = tmp / "work/tasks/c9999-2"
assert extract.write_task(second, cand, 2, "2026-fixture") is None
assert set(task_docs(second)) == {NEWS, RULES, FORM}
assert "already asked" not in (second / "task.md").read_text(encoding="utf-8")  # it may still ask once itself
# 4. Kept once: settling again with the same documents adds nothing.
cand["need"] = [RULES]
extract.finish_first(cand, first)
assert [u["url"] for u in cand["urls"]] == [NEWS, RULES, FORM]
# 5. What a second reading asks for is kept too, for its retry or a later reading.
EXTRA = "https://organizer.example.org/faq"
LINKS[NEWS].append({"text": "其他公告", "url": EXTRA})
cand["second"] = {"attempts": 0, "need": [EXTRA]}
assert extract.write_task(second, cand, 2, "2026-fixture") is None and EXTRA in task_docs(second)
answer(second, {"skip": "fixture"})
extract.finish_second(cand, second)
assert "need" not in cand["second"] and [u["url"] for u in cand["urls"]][-1] == EXTRA

shutil.rmtree(tmp)
print("OK")
