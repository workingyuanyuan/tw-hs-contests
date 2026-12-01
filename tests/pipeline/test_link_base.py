"""Relative links of a fetched HTML page resolve against the address it came from after redirects,
or against its <base href>, never against the address that was asked for.

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_link_base.py

http://www.pulima.com.tw/ redirects to https://www.pulima.com.tw/Pulima/index.aspx, whose links
("artaward….aspx") are relative to /Pulima/. They were resolved against the address asked for,
stored as http://www.pulima.com.tw/artaward….aspx and marked gone (HTTP 404), so the readings of
2027-pulima-art-award (tasks c0714-1, c0714-2, 2026-12-01) never got the organizer's rules.
Nothing is fetched: the HTTP answer is given from memory. Prints OK, or fails with an AssertionError.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
import fetch  # noqa: E402

ASKED = "http://www.pulima.com.tw/"
FINAL = "https://www.pulima.com.tw/Pulima/index.aspx"
RULES = "https://www.pulima.com.tw/Pulima/artaward20232407231605160061026093018140515676.aspx"
FILLER = "<p>" + "原住民族藝術獎項說明文字。" * 30 + "</p>"  # above MIN_TEXT, so no browser is started
PAGE = f"""<html><head><title>Pulima</title></head><body>{FILLER}
<a href="artaward20232407231605160061026093018140515676.aspx">藝術獎簡章</a>
<a href="/About.aspx">關於</a>
<a href="../Other/x.aspx">其他</a>
<a href="https://example.org/abs">外部</a>
</body></html>"""


def urls(links):
    return {l["text"]: l["url"] for l in links}


# from_html: relative links resolve against the final address
_, links = fetch.from_html(PAGE, FINAL)
got = urls(links)
assert got["藝術獎簡章"] == RULES, got
assert got["關於"] == "https://www.pulima.com.tw/About.aspx", got
assert got["其他"] == "https://www.pulima.com.tw/Other/x.aspx", got
assert got["外部"] == "https://example.org/abs", got

# <base href> replaces the address; a relative base resolves against it; only the first with href
# counts; a malformed one is ignored
for base_tag, want in [
    ('<base href="https://cdn.example.org/docs/">', "https://cdn.example.org/docs/a/rules.pdf"),
    ('<base href="/files/2027/">', "https://www.pulima.com.tw/files/2027/a/rules.pdf"),
    ('<base target="_blank"><base href="/one/"><base href="/two/">', "https://www.pulima.com.tw/one/a/rules.pdf"),
    ('<base href="http://https：//bad">', "https://www.pulima.com.tw/Pulima/a/rules.pdf"),
]:
    html = f'<html><head>{base_tag}</head><body><a href="a/rules.pdf">簡章</a></body></html>'
    text, links = fetch.from_html(html, FINAL)
    assert urls(links) == {"簡章": want}, (base_tag, links)
    assert text == "簡章", (base_tag, text)  # the head stays out of the text

# read_raw passes the address after redirects on to the parser
answers = {ASKED: (PAGE.encode("utf-8"), "text/html; charset=utf-8", 200, FINAL)}
fetch.http_fetch = lambda url, data=None: answers[url]
_, _, links, info = fetch.read_raw(ASKED)
assert info["kind"] == "html", info
assert urls(links)["藝術獎簡章"] == RULES, links

# bhuntr: when the browser fails, links come from the HTML against the address after redirects
ASKED_B = "https://bhuntr.com/tw/competitions/x"
FINAL_B = "https://bhuntr.com/tw/competitions/abc123/"
BHUNTR = ('<html><head><script type="application/ld+json">{"@type": "Event", "name": "藝術獎", '
          '"description": "<p>報名至 2027 年 3 月 31 日</p>"}</script></head>'
          '<body><a href="rules.pdf">簡章</a></body></html>')
answers[ASKED_B] = (BHUNTR.encode("utf-8"), "text/html", 200, FINAL_B)


def no_browser(*_a, **_k):
    raise RuntimeError("no browser in this test")


fetch.browser_text = no_browser
_, text, links, info = fetch.read_raw(ASKED_B)
assert info["kind"] == "html-jsonld", info
assert urls(links) == {"簡章": FINAL_B + "rules.pdf"}, links

print("OK")
