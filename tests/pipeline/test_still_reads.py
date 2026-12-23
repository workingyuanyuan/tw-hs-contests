"""A record read again keeps its id when its `-2` was judged the same contest (still_reads in pipeline/extract.py).

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_still_reads.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
import extract  # noqa: E402

rec = lambda edition, rid="2027-dance": {"id": rid, "title": "舞蹈競賽", "edition": edition}
judge = lambda *pairs: setattr(extract, "load_judged", lambda: {"same": [list(p) for p in pairs], "distinct": []})
long = "2027 第三屆「讓愛1家1」公益市集"

judge()
assert extract.still_reads(rec("2027"), rec("2027"))
assert not extract.still_reads(rec(long), rec("2027"))  # not judged: a record of its own, as before
assert not extract.still_reads(rec("115 學年度第一學期"), rec("115 學年度第二學期"))
judge(("2027-dance", "2027-dance-2"))
assert extract.still_reads(rec(long), rec("2027"))
assert not extract.still_reads(rec(long), rec("2028"))  # the next edition is never the same record
judge(("2027-dance", "2027-song"), ("2027-dance-hall", "2027-dance-hall-2"))
assert not extract.still_reads(rec(long), rec("2027"))  # judgements about other ids say nothing here
print("OK")
