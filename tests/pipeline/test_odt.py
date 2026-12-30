"""An OpenDocument text (.odt) gives its text and links, as a .docx does.

Run: uv run -q --isolated --with pymupdf --with playwright --with jsonschema python -I tests/pipeline/test_odt.py

extract.py offered .odt files to readers, but fetch.py refused them ("zip file that is neither .docx
nor .pptx"), so the readings of 2027-taipei-healthy-weight (tasks c0998-1, c0998-2, 2026-12-30) asked
for the contest's rules and never got them. Nothing is fetched: the file is made in memory. Prints OK,
or fails with an AssertionError.
"""
import io
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "pipeline"))
import fetch  # noqa: E402

CONTENT = """<?xml version="1.0" encoding="UTF-8"?>
<office:document-content><office:automatic-styles><style:style style:name="P1"/></office:automatic-styles>
<office:body><office:text><text:tracked-changes><text:p>已刪除的字</text:p></text:tracked-changes>
<text:h text:outline-level="1">活動<text:span text:style-name="T1">簡章</text:span></text:h>
<text:p text:style-name="P1">報名：116年3月2日<text:s text:c="2"/>至<text:tab/>3月12日<text:line-break/>A &amp; B</text:p>
<text:p>網址：<text:a xlink:type="simple" xlink:href="https://example.org/a?x=1&amp;y=2">報名<text:span>系統</text:span></text:a><office:annotation><text:p>註解</text:p></office:annotation></text:p>
<table:table><table:table-row><table:table-cell><text:p>高中職組</text:p></table:table-cell><table:table-cell><text:p>10 人</text:p></table:table-cell></table:table-row></table:table>
</office:text></office:body></office:document-content>"""


def package(mimetype, content):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        if mimetype:
            z.writestr("mimetype", mimetype)
        z.writestr("content.xml", content)
    return out.getvalue()


text, links, info = fetch.from_office(package("application/vnd.oasis.opendocument.text", CONTENT))
assert info == {"kind": "odt"}, info
lines = [" ".join(line.split()) for line in text.splitlines() if line.strip()]
assert lines == ["活動簡章", "報名：116年3月2日 至 3月12日", "A & B", "網址：報名系統", "高中職組", "10 人"], lines
assert links == [{"text": "報名系統", "url": "https://example.org/a?x=1&y=2"}], links

# any other zip is still refused
try:
    fetch.from_office(package(None, CONTENT))
except fetch.FetchError:
    pass
else:
    raise AssertionError("a zip that is no document was read")
print("OK")
