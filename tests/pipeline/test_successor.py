"""Where a contest page that is gone sends its reader (successor in pipeline/build_pages.py): by a shared link,
else by a judgement of data/same-contests.json when another contest shares the links.

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_successor.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
import build_pages as bp  # noqa: E402
import extract  # noqa: E402

LINK = "https://example.org/rules"
links = {bp.cq.same_url(LINK)}
cand = lambda rid: {"record": rid, "urls": [{"url": LINK}]}
written = {"contests/kept", "contests/other"}
judge = lambda *pairs: setattr(extract, "load_judged", lambda: {"same": [list(p) for p in pairs], "distinct": []})

judge()
assert bp.successor("contests/old", links, written, [cand("kept")]) == "contests/kept"  # one record by link
assert bp.successor("contests/old", links, written, [cand("kept"), cand("other")]) is None  # two: unclear
judge(("old", "kept"))
assert bp.successor("contests/old", links, written, [cand("kept"), cand("other")]) == "contests/kept"
assert bp.successor("contests/old", set(), written, []) == "contests/kept"
assert bp.successor("contests/old", links, written, [cand("old"), cand("other")]) is None  # its record still stands
judge(("old", "middle"), ("kept", "middle"))
assert bp.successor("contests/old", set(), written, []) == "contests/kept"  # through a record merged away
judge(("old", "kept"), ("old", "other"))
assert bp.successor("contests/old", set(), written, []) is None  # two pages: unclear
print("OK")
