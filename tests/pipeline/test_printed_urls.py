r"""An address printed in the text is offered to the reader as a link, an escaped one included.

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_printed_urls.py

A school's notice gave the organizer's site only as 「https\://violin.ntdtv.com」, so the address was not
offered and the first reading of c1012 (2026-12-31) had to skip the contest.
Prints OK, or fails with an AssertionError.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
from extract import printed_urls  # noqa: E402

CASES = {
    r"網址為https\://violin.ntdtv.com": ["https://violin.ntdtv.com"],
    r"請見 https\:\/\/example.org\/a\_b 說明": ["https://example.org/a_b"],
    "同步公告於官網（https://example.org/news）。": ["https://example.org/news"],
    "https://a.example.org/x,https://b.example.org/y": ["https://a.example.org/x", "https://b.example.org/y"],
}
for text, want in CASES.items():
    got = [l["url"] for l in printed_urls(text, [])]
    assert got == want, (text, got)
assert printed_urls(r"https\://example.org", [{"text": "", "url": "https://example.org"}]) == []
print("OK")
