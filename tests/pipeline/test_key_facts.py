"""Two readings that name one place, one of them with the division it holds for, agree on the region.

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_key_facts.py

The readings of 2026-zhuqi-yangxiong-painting of 2026-12-24 gave 「嘉義縣立竹崎高級中學（高中組）」 and
「嘉義縣立竹崎高級中學」; the contest was marked disputed and lost its page. Other notes in brackets still
count. Prints OK, or fails with an AssertionError.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
from extract import key_facts  # noqa: E402


def regions(*names):
    return key_facts({"dates": [], "eligibility": {"levels": ["高中"], "division": "separate", "regions": list(names),
                                                   "nomination": "none"}})["地區"]


assert regions("嘉義縣", "嘉義縣立竹崎高級中學（高中組）") == regions("嘉義縣立竹崎高級中學", "嘉義縣")
assert regions("臺中市（限山線）") != regions("臺中市")
assert regions("嘉義縣") != regions("嘉義市")
assert regions("全國（高中組）") == ["全國"]
print("OK")
