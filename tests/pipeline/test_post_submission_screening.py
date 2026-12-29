"""The reading contest takes student submissions before the school's selection.

Run: uv run -q --isolated --with jsonschema python -I tests/pipeline/test_post_submission_screening.py
"""
import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
import build_pages as bp  # noqa: E402
from validate import contest_state  # noqa: E402

record = json.loads((bp.ROOT / "data/contests/2027-shs-reading-reflection.json").read_text(encoding="utf-8"))
assert record["eligibility"]["team_max"] == 1
assert record["ai_policy"]["value"] == "banned"
assert "小論文" not in record["title"]
assert not any(d["kind"] == "registration_deadline" for d in record["dates"])

with patch.object(bp, "contest_state", lambda r: contest_state(r, "2027-03-01", "12:00")):
    page = bp.contest_page(record)
    assert "| 投稿截止 | 2027-03-10 12:00 |" in page
    assert "截稿後篩選" in page and "推薦或薦送" not in page
    assert "小論文" not in page

with patch.object(bp, "contest_state", lambda r: contest_state(r, "2027-03-10", "12:01")):
    assert "投稿已於 2027-03-10 12:00 截止" in bp.caveat(record)

# A separate registration or a requirement to select before submission retains the normal labels.
registration = dict(record, dates=[*record["dates"], {"kind": "registration_deadline"}])
assert not bp.screened_after_submission(registration)
record["eligibility"]["evidence"] = [{"quote": "學校須於投稿前完成校內篩選。"}]
assert not bp.screened_after_submission(record)
print("OK")
