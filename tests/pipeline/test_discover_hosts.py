"""Sources on different hosts are read side by side, two on one host one after the other, and the
results come back in the order of the sources (pipeline/discover.py, read_sources).

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_discover_hosts.py
"""
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
import discover  # noqa: E402

SOURCES = [{"id": f"s{i}", "name": f"s{i}", "url": f"https://h{i % 5}.example/list{i}", "read": "html", "item": "."}
           for i in range(8)]  # s5, s6 and s7 share a host with s0, s1 and s2
busy, most, lock = {}, {"hosts": 0, "one": 0}, threading.Lock()


def page_items(src, url):
    host = urlparse(url).hostname
    with lock:
        busy[host] = busy.get(host, 0) + 1
        most["one"] = max(most["one"], busy[host])
        most["hosts"] = max(most["hosts"], sum(1 for n in busy.values() if n))
    time.sleep(0.05 * (8 - int(src["id"][1:])))  # the first source answers last
    with lock:
        busy[host] -= 1
    if src["id"] == "s3":
        raise OSError("no answer")
    return [{"title": f"announcement of {src['id']}", "url": f"{url}/1", "date": None}]


discover.page_items = page_items
got = discover.read_sources(SOURCES, {}, {})
assert [entry["name"] for entry, _ in got] == [s["name"] for s in SOURCES], "not in the order of the sources"
assert [items[0]["title"] for _, items in got if items] == [f"announcement of s{i}" for i in range(8) if i != 3]
assert got[3][0]["status"] == "failed", "a source that does not answer is not failed"
assert most["one"] == 1, "two requests at once to one host"
assert most["hosts"] > 1, "hosts were read one after another"
print("ok")
