"""Write the generated pages and data files from data/contests/*.json.

Run: uv run -q --isolated --with jsonschema python -I pipeline/build_pages.py

Writes, replacing what was there:
  src/content/docs/index.md              home page
  src/content/docs/contests/<id>.md      one page per contest edition
  src/content/docs/deadlines/<yyyy-mm>.md   open contests by deadline month
  src/content/docs/subjects/<slug>.md       open contests by subject
  src/content/docs/archive/<yyyy-mm>.md     closed and cancelled contests (the contest pages keep their address)
  public/data/contests.json, public/data/contests/<id>.json
  data/moved.json                        old addresses of pages that now live elsewhere

A page that is gone keeps its address when it lives on elsewhere (update_moved): a contest whose
record took another id or merged into another, or a deadline month moved into the archive.
src/pages/[folder]/[old].astro writes a page there that sends the reader on. A page with no
successor (its record lost its page or left the catalogue) is gone: a 404 is the right answer. A
record set aside in data/stale/ looks for its successor on every build, until it has one.

A record with an error is left out and named on stderr; the exit code is then 1.
A record whose key facts are not checked gets no page: it is in contests.json only.
Pages show the contest: what to do, the deadline, who may enter, prizes, timeline, and a fee
only when one is charged. Attendance, AI rules and the quotes stay in the data files, which
the private daily report reads; they are not the catalogue's business.
A contest is open, closed or cancelled as validate.contest_state says: open while a new entrant can
still register; after that, or once cancelled, it moves to the archive, under the month of its deadline.
A contest with a page always has a deadline (KEY_FACTS).
There are no hand-written pages.
"""
import json
import re
import os
import shutil
import unicodedata
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
from validate import ROOT, Cache, check, contest_state, registration_full  # noqa: E402
import candidates as cq  # noqa: E402

SITE = os.environ.get("SITE_URL", "https://yuanaruru.com/tw-hs-contests").rstrip("/")
DOCS = ROOT / "src/content/docs"
DATA_OUT = ROOT / "public/data"
DATA_URL = f"{SITE}/data/contests.json"
MOVED = ROOT / "data/moved.json"
PAGE_DIRS = ("contests", "deadlines", "subjects", "archive")
TODAY = os.environ.get("BUILD_DATE") or datetime.now(timezone(timedelta(hours=8))).date().isoformat()
INDEX_CAVEAT = "截止日指新參賽者報名的最後一天，以臺灣時間計。"
ARCHIVE_CAVEAT = "下一屆的日期以主辦單位的公告為準。"

SUBJECT_SLUGS = {
    "資訊與 AI": "ai-and-computing", "自然科學": "science", "數學": "math", "語文與寫作": "language-and-writing",
    "外語": "foreign-languages", "社會人文": "humanities", "商管與行銷": "business", "創業與企劃": "entrepreneurship",
    "設計": "design", "美術": "fine-arts", "影音": "video", "音樂": "music", "表演藝術": "performing-arts",
    "體育": "sports", "技藝與技能": "skills", "餐旅": "hospitality", "工程與製造": "engineering",
    "農業與環境": "agriculture-and-environment", "醫護與照顧": "health-and-care", "其他": "other",
}
DIVISION_TEXT = {"hs_only": "只限高中職學生", "separate": "高中職自成一組", "mixed": "高中職與其他對象同組評比"}
HOW_TEXT = {"online": "線上繳交", "mail": "郵寄或親送", "onsite": "現場", "unknown": ""}
HOME_ROWS = 8  # contests in the list on the home page; more push the index links past 5,000 characters
SOON_DAYS = 14  # "closing soon" on the home page


def ystr(text) -> str:
    """A YAML double-quoted string."""
    return json.dumps(str(text), ensure_ascii=False)


def cell(text) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def frontmatter(fields: dict, sources: list) -> str:
    lines = ["---"]
    for key, value in fields.items():
        if isinstance(value, dict):
            lines.append(f"{key}:")
            lines += [f"  {k}: {ystr(v)}" for k, v in value.items()]
        else:
            lines.append(f"{key}: {value if key == 'lastVerified' else json.dumps(value) if value is True else ystr(value)}")
    lines.append("sources:")
    for s in sources:
        lines += [f"  - title: {ystr(s['title'])}", f"    url: {ystr(s['url'])}"]
    return "\n".join(lines + ["---", ""])


def deadline(rec):
    """The last day a new entrant can join, as (date, time)."""
    return contest_state(rec).deadline


def deadline_text(rec) -> str:
    return " ".join(deadline(rec)).strip()




def organizers(rec) -> str:
    hosts = [o["name"] for o in rec["organizers"] if o["role"] == "主辦"] or [rec["organizers"][0]["name"]]
    return "、".join(hosts)


def fee_text(rec) -> str:
    """A fee is shown only when one is charged."""
    f = rec["fee"]
    if f["value"] not in ("required", "deposit"):
        return ""
    label = {"required": "須繳報名費", "deposit": "須繳保證金"}[f["value"]]
    return f["amount"] or label


def levels_text(levels) -> str:
    names = list(levels)
    if "高中" in names and "高職" in names:
        names[names.index("高中")] = "高中職"
        names.remove("高職")
    return "、".join(names)


# A region named as who enters ("臺北市國小至高中職學生"), not as a subject ("以臺北市為主題").
REGION_WHO = r"(?:的|各|轄內|所屬|公私立)*(?:國小|國中|高中|高職|五專|大專|大學|學生|在學|在籍|設籍|高級中等|國民中小學|中小學|學校)"
# The same with the region last ("設籍屏東縣或就讀縣內學校者").
WHO_REGION = r"(?:設籍|就讀)(?:於|在)?"


def region_names(region) -> list:
    """A region and the shorter name an answer line may use for it: a district of a county or city
    ("高雄市美濃區") also by the district's own name ("美濃區")."""
    m = re.fullmatch(r"(.{2}[縣市])(.+[區鄉鎮市])", region)
    return [region, m.group(2)] if m else [region]


def summary_names_regions(rec) -> bool:
    """Whether the answer line limits who enters to every region, a list of them included
    ("新北市、台北市高中及國中學生")."""
    regions = rec["eligibility"]["regions"]
    one = "|".join(re.escape(n) for r in regions for n in sorted(region_names(r), key=len, reverse=True))
    named = set()
    listed = rf"(?:{one})(?:[、及與和](?:{one}))*"
    for m in re.finditer(rf"{listed}{REGION_WHO}|{WHO_REGION}{listed}", rec["summary"]):
        named.update(r for r in regions if any(n in m.group(0) for n in region_names(r)))
    return named >= set(regions)


def mixed_with(levels) -> str:
    """Who a senior-high entrant is judged with. The levels say who may enter the contest, not who is in
    one division: only a contest that no older entrant may enter says the younger pupils by name."""
    if any(lv in levels for lv in ("五專", "大專", "社會人士")):
        return "大專生或社會人士"
    younger = [lv for lv in ("國小", "國中") if lv in levels]
    return "、".join(younger) + "學生" if younger else "其他對象"


def screened_after_submission(rec) -> bool:
    """Some schools select among works already submitted by students."""
    e = rec["eligibility"]
    if e["nomination"] != "school" or any(d["kind"] == "registration_deadline" for d in rec["dates"]):
        return False
    if not any(d["kind"] == "submission_deadline" for d in rec["dates"]):
        return False
    return any(re.search(r"截稿後(?:依表訂時間)?[，,]?透過校內篩選", re.sub(r"\s+", "", ev.get("quote", "")))
               for ev in e["evidence"])


def caveat(rec) -> str:
    """The one qualifier a reader most likely misses, as a sentence that stands alone."""
    e, f = rec["eligibility"], rec["fee"]
    state = contest_state(rec).name
    if state == "cancelled":
        main = "這一屆已停辦。"
    elif registration_full(rec):
        main = "高中職組與大專組皆已額滿，僅限報名成功者繳交作品。"
    elif state == "closed":
        action = "投稿" if screened_after_submission(rec) else "報名"
        main = f"{action}已於 {deadline_text(rec)} 截止。"
    elif screened_after_submission(rec):
        main = "學生先投稿，學校在截稿後篩選作品。"
    elif e["nomination"] == "school":
        main = "須由學校推薦或薦送，學生不能自行報名。"
    elif e["regions"] and e["regions"] != ["全國"] and not summary_names_regions(rec):
        # an answer line that limits who enters to the regions already says it; the next qualifier is the caveat
        main = f"只限{'、'.join(e['regions'])}的學生參加。"
    elif e["division"] == "mixed":
        main = f"高中職學生與{mixed_with(e['levels'])}同組評比。"
    elif f["value"] in ("required", "deposit"):
        main = f"報名須繳費：{f['amount']}。" if f["amount"] else "報名須繳費。"
    elif rec.get("conflict"):
        return rec["conflict"]
    else:
        main = "日期與時間都是臺灣時間。"
    return main + (rec.get("conflict") or "")


def source_titles(rec) -> dict:
    titles = {}
    for f in rec["found_via"]:
        if f["url"]:
            titles.setdefault(f["url"], f"轉發公告：{f['name']}")
    for link in rec["links"]["rules"]:
        titles[link["url"]] = link["title"]
    if rec["links"]["registration"]:
        titles[rec["links"]["registration"]] = "作品繳交與詢問" if registration_full(rec) else "報名頁面"
    if rec["links"]["official"]:
        titles[rec["links"]["official"]] = "官方頁面"
    # A cached page may be the official page under a longer address (index.html); another page
    # under the official address is a source of its own and keeps its path.
    official = rec["links"]["official"]
    for fact in facts_of(rec):
        for ev in fact["evidence"]:
            if ev["url"] not in titles:
                rest = ev["url"][len(official):].strip("/") if official and ev["url"].startswith(official) else None
                if rest in ("", "index.html", "index.htm", "index.php"):
                    titles[ev["url"]] = "官方頁面"
                elif rest is not None:
                    titles[ev["url"]] = "官方網站其他頁面"
                else:
                    titles[ev["url"]] = urlparse(ev["url"]).netloc
    return titles


def facts_of(rec):
    return [rec["eligibility"], *rec["dates"], rec["attendance"], rec["fee"], rec["prizes"], rec["ai_policy"]]


def contest_sources(rec) -> list:
    titles = source_titles(rec)
    seen, out = set(), []
    order = [rec["links"]["official"], rec["links"]["registration"], *(l["url"] for l in rec["links"]["rules"])]
    order += [ev["url"] for fact in facts_of(rec) for ev in fact["evidence"]]
    order += [f["url"] for f in rec["found_via"]]
    for url in order:
        if url and url not in seen and not (titles[url] == "官方頁面" and any(s["title"] == "官方頁面" for s in out)):
            seen.add(url)
            out.append({"title": titles[url], "url": url})
    return out


def shared_titles(records) -> set:
    """Names that more than one contest page would carry: one contest in two editions. Each page
    needs a title of its own (scripts/check-found.mjs), so those pages add the edition."""
    names = [r["title"] for r in records]
    return {name for name in names if names.count(name) > 1}


def contest_page(rec, linked_subjects=frozenset(SUBJECT_SLUGS), shared=frozenset()) -> str:
    """`linked_subjects`: subjects that have a page (a subject page lists open contests only)."""
    e = rec["eligibility"]
    who = levels_text(e["levels"])
    if e["division"] in DIVISION_TEXT:
        who += f"；{DIVISION_TEXT[e['division']]}"
    parts = []
    if e["team_min"] and e["team_max"]:
        parts.append(f"{e['team_min']} 人" if e["team_min"] == e["team_max"] else f"{e['team_min']} 至 {e['team_max']} 人")
    teacher = {"required": "須有指導老師", "optional": "可有指導老師", "none": "不設指導老師", "unknown": ""}[e["teacher"]]
    if teacher:
        parts.append(teacher)
    # The row gives the date only: a built page does not change when the deadline passes (../AGENTS.md,
    # Research and provenance). The caveat names the deadline of a contest closed at build time.
    # A cancelled contest takes no entries: the first row says so in place of the deadline.
    cancelled = contest_state(rec).name == "cancelled"
    screened = screened_after_submission(rec)
    full = not cancelled and registration_full(rec)
    if cancelled:
        entry = ("辦理情形", "已停辦")
    elif full:
        entry = ("高中職組報名", f"已額滿（原訂 {deadline_text(rec)} 截止），僅限報名成功者繳交作品")
    else:
        entry = ("投稿截止" if screened else "報名截止", deadline_text(rec))
    rows = [
        entry,
        ("參賽對象", who),
        ("地區", "、".join(e["regions"])),
        ("報名方式", "須由學校推薦或薦送" if e["nomination"] == "school" and not screened else ""),
        ("隊伍", "；".join(parts)),
        ("費用", fee_text(rec)),
        ("主辦", organizers(rec)),
        ("類別", "、".join(f"[{c}](/subjects/{SUBJECT_SLUGS[c]}/)" if c in linked_subjects else c for c in rec["categories"])),
    ]
    rows = [(k, v) for k, v in rows if v]
    body = ["## 重點", "", "| 項目 | 內容 |", "| --- | --- |"]
    body += [f"| {k} | {cell(v)} |" for k, v in rows]

    # A deliverable the answer line names already, with no way of handing it in, adds nothing: one fact appears once.
    deliverables = [x for x in rec["deliverables"] if x["how"] != "unknown" or x["what"] not in rec["summary"]]
    if deliverables:
        body += ["", "## 要交什麼", ""]
        for x in deliverables:
            how = f"（{HOW_TEXT[x['how']]}）" if HOW_TEXT[x["how"]] else ""
            body.append(f"- {x['stage']}：{x['what']}{how}")

    if rec["prizes"]["text"]:
        body += ["", "## 獎項", "", rec["prizes"]["text"]]

    dated = sorted((d for d in rec["dates"] if d["date"]), key=lambda d: (d["date"], d["time"] or ""))
    if dated:
        # A conflict between the organizer's documents is in the caveat (page notes); one fact appears once.
        body += ["", "## 時程", "", "| 日期 | 事項 |", "| --- | --- |"]
        for d in dated:
            label = d["label"]
            if full and d["kind"] == "registration_deadline":
                label += "（原訂，已額滿）"
            body.append(f"| {d['date']} {d['time'] or ''} | {cell(label)} |".replace("  |", " |"))

    fields = {
        "title": f"{rec['title']}（{rec['edition']}）" if rec["title"] in shared else rec["title"],
        "description": rec["summary"],
        "appliesTo": f"{rec['edition']} 這一屆",
        "caveat": caveat(rec),
        "lastVerified": rec["verification"]["last_verified"] or rec["updated"],
        "kind": "contest",
    }
    if cancelled:
        fields["cancelled"] = True  # the announcement text for class groups (src/components/Footer.astro)
    elif not full:
        fields["deadline"] = deadline(rec)[0]
    return frontmatter(fields, contest_sources(rec)) + "\n" + "\n".join(body) + "\n"


def contest_table(items, short=False) -> list:
    """Rows sorted by deadline; a cancelled contest shows 已停辦 in its place. A full list has three
    columns (deadline, contest with its summary, who may enter): the only tables of three columns,
    which the skin (src/styles/site.css) styles by that. A short list (home page) has two."""
    rows = ["| 截止日 | 比賽 |", "| --- | --- |"] if short else ["| 截止日 | 比賽 | 參賽對象 |", "| --- | --- | --- |"]
    for rec in sorted(items, key=lambda r: (deadline(r), r["id"])):
        link = f"[{cell(rec['title'])}](/contests/{rec['id']}/)"
        if short:
            rows.append(f"| {deadline_text(rec)} | {link} |")
        else:
            if contest_state(rec).name == "cancelled":
                due = "已停辦"
            elif registration_full(rec):
                due = "報名已額滿"
            else:
                due = deadline_text(rec)
            rows.append(f"| {due} | {link} {cell(rec['summary'])} | {cell(levels_text(rec['eligibility']['levels']))} |")
    return rows


def first_last(items, which: str) -> str:
    """The answer line of an index page: how many, and the earliest or latest deadline."""
    dates = sorted(deadline_text(r) for r in items)
    return f"{len(items)} 則，{which}在 {dates[0] if which == '最早' else dates[-1]} 截止。"


def archive_answer(name: str, items) -> str:
    """The answer line of an archive month, `name`. A contest called off before its deadline is not 「已截止」."""
    closed = [r for r in items if contest_state(r).name == "closed"]
    off = len(items) - len(closed)
    if not closed:
        return f"原訂 {name}截止的比賽 {off} 則已停辦。"
    full = sum(registration_full(r) for r in closed)
    if full:
        text = f"{name}有 {len(closed)} 則比賽停止受理報名，其中 {full} 則名額已滿。"
    else:
        text = f"{name}已截止的比賽 " + first_last(closed, "最晚")
    return f"{text.removesuffix('。')}；另有 {off} 則已停辦。" if off else text


def last_checked(items) -> str:
    return max(r["verification"]["last_verified"] or r["updated"] for r in items)


def index_page(title, label, description, applies, items, caveat_text=INDEX_CAVEAT) -> str:
    fields = {"title": title, "description": description, "appliesTo": applies, "caveat": caveat_text,
              "lastVerified": last_checked(items), "kind": "index", "sidebar": {"label": label}}
    body = contest_table(items)
    return frontmatter(fields, [{"title": "所有比賽的完整資料", "url": DATA_URL}]) + "\n" + "\n".join(body) + "\n"


def home_page(records, months, subjects, archive) -> str:
    live = [r for r in records if contest_state(r).name == "open"]
    soon_end = (datetime.fromisoformat(TODAY) + timedelta(days=SOON_DAYS)).date().isoformat()
    soon = [r for r in live if deadline(r)[0] <= soon_end]
    # Days without an update keep this page as it is, so it gives dates, never 「現在」 or 「14 天內」
    fields = {
        "title": "高中職競賽目錄",
        "description": f"截至 {TODAY}，臺灣高中職學生可以報名的比賽有 {len(live)} 則，其中 {len(soon)} 則在 {soon_end} 以前截止。",
        "appliesTo": f"資料更新至 {last_checked(records)}",
        "caveat": "日期皆為臺灣時間 (UTC+8)；截止日是新參賽者報名的最後一天。",
        "lastVerified": last_checked(records),
        "kind": "page",
    }
    body = [f"## {TODAY} 至 {soon_end} 截止", ""]
    # The home lists are short (date and name): the home page must reach every other page within the
    # first 5,000 characters an agent's fetch returns (scripts/check-dist.mjs). Columns go before pages.
    body += contest_table(soon[:HOME_ROWS], short=True) if soon else [f"{soon_end} 之前沒有截止的比賽。"]
    body += ["", "## 截止月份", ""]
    body += [f"- [{m[:4]} 年 {int(m[5:])} 月](/deadlines/{m}/)：{len(items)} 則" for m, items in sorted(months.items())]
    body += ["", "## 類別", ""]
    body += [f"- [{name}](/subjects/{SUBJECT_SLUGS[name]}/)：{len(items)} 則" for name, items in subjects.items()]
    if archive:
        body += ["", "## 封存", ""]
        body += [f"- [{m[:4]} 年 {int(m[5:])} 月截止](/archive/{m}/)：{len(items)} 則" for m, items in sorted(archive.items(), reverse=True)]
    return frontmatter(fields, [{"title": "所有比賽的完整資料", "url": DATA_URL}]) + "\n" + "\n".join(body) + "\n"


def page_links(text: str) -> set:
    """The source links in a written page's frontmatter, in the form used for matching."""
    head = text.split("\n---\n", 1)[0]
    return {cq.same_url(json.loads(u)) for u in re.findall(r"^    url: (.+)$", head, re.M)}


def successor(path: str, links: set, written: set, queue) -> str | None:
    """Where a page that is gone now lives, or None. `links`: the source links the page had.

    A contest page: the candidates that share a link with it name the record they now read into.
    Exactly one record other than its own, with a page, is its successor (a renamed or merged
    record); its own id means no successor. Several or none (a contest whose links another contest
    shares): the one record with a page that was judged the same contest (`pnpm daily same`), else
    no successor. A deadline month: its archive month."""
    folder, name = path.split("/", 1)
    if folder == "deadlines":
        return f"archive/{name}" if f"archive/{name}" in written else None
    if folder != "contests":
        return None
    records = {c.get("record") for c in queue if {cq.same_url(u["url"]) for u in c["urls"]} & links}
    records.discard(None)
    if name in records:
        return None
    pages = {f"contests/{r}" for r in records} & written
    if len(records) == 1 and len(pages) == 1:
        return pages.pop()
    import extract  # noqa: PLC0415  as in update_moved
    pairs, same, grown = extract.load_judged()["same"], {name}, True
    while grown:  # judgements join through each other, as in extract.merge_duplicates
        grown = {x for p in pairs if same & set(p) for x in p} - same
        same |= grown
    pages = {f"contests/{r}" for r in same} & written
    return pages.pop() if len(pages) == 1 else None


def edition_overlaps(extract, a, b) -> bool:
    """The same ordinal, or (with no ordinal on one side, or none on both) a year in common."""
    ea, eb = (re.sub(r"\s+", "", unicodedata.normalize("NFKC", r.get("edition") or "")) for r in (a, b))
    oa, ob = extract.ordinal(ea), extract.ordinal(eb)
    if oa is not None and ob is not None:
        return oa == ob
    return bool(extract.years(ea) & extract.years(eb))


def update_moved(before: dict, written: set) -> dict:
    """Record in data/moved.json the pages that are gone and live on elsewhere. Returns the old
    addresses that get a page now, each with the page it sends the reader to.

    `moves` keeps every move as found, so that a page whose new address loses its own page for a
    while gets its redirect back when that page returns; an old address that is a page again
    leaves it. `live` is what the build writes: moves of moves followed to a page that exists.

    A record can lose its page before its successor has one: set aside in data/stale/, its reading
    again became a record of its own (another edition string, a `-2` id). Every build looks again
    for the successor of each record of data/stale/ that has no page and no move, from the record's
    links; one that is the same contest (extract.same_contest_by_title: the same title and organizer)
    in the same edition by a looser test than same_edition (the same ordinal, or a year in common:
    「2027」 and 「2026-2027」) becomes its move, so that its address, and any older address that moved
    to it, lead there once it has a page. Another edition of the contest is never its successor."""
    import extract  # noqa: PLC0415  only here: build_pages runs without it otherwise
    data = json.loads(MOVED.read_text(encoding="utf-8")) if MOVED.exists() else {}
    moves = data.get("moves", {})
    queue = cq.load()
    for path, text in before.items():
        if path not in written and (to := successor(path, page_links(text), written, queue)):
            moves[path] = to
    for stale in sorted((ROOT / "data/stale").glob("*.json")):
        path = f"contests/{stale.stem}"
        if path in written or path in moves:
            continue
        rec = json.loads(stale.read_text(encoding="utf-8"))
        to = successor(path, {cq.same_url(u) for u in cq.record_urls(rec)}, written, queue)
        new = ROOT / "data/contests" / f"{to.split('/', 1)[1]}.json" if to else None
        if new and new.exists():
            other = json.loads(new.read_text(encoding="utf-8"))
            if extract.same_contest_by_title(rec, other) and edition_overlaps(extract, rec, other):
                moves[path] = to
    moves = {old: to for old, to in moves.items() if old not in written}
    live = {}
    for old, to in moves.items():
        seen = {old}
        while to not in written and to in moves and to not in seen:
            seen.add(to)
            to = moves[to]
        if to in written:
            live[old] = to
    data = {"moves": dict(sorted(moves.items())), "live": dict(sorted(live.items()))}
    MOVED.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return live


def write(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def main():
    cache = Cache()
    records, rejected = [], []
    for path in sorted((ROOT / "data/contests").glob("*.json")):
        errors, _, level = check(path, cache)
        if errors:
            rejected.append((path.name, errors))
            continue
        rec = json.loads(path.read_text(encoding="utf-8"))
        # Every document a fact rests on is in the page's sources (../AGENTS.md, Content contract).
        listed = {s["url"] for s in contest_sources(rec)}
        missing = sorted({ev["url"] for fact in facts_of(rec) for ev in fact["evidence"]} - listed)
        if missing:
            rejected.append((path.name, [f"evidence not in the page's sources: {missing[0]}"]))
            continue
        rec["_level"] = level
        records.append(rec)
    if not records:
        sys.exit("no record passed the checks; nothing written")

    # The pages of the last run, to keep the addresses of those that live on elsewhere (update_moved).
    before = {f"{folder}/{p.stem}": p.read_text(encoding="utf-8") for folder in PAGE_DIRS for p in (DOCS / folder).glob("*.md")}
    for folder in PAGE_DIRS:
        shutil.rmtree(DOCS / folder, ignore_errors=True)
    shutil.rmtree(DATA_OUT, ignore_errors=True)

    months, subjects, archive = {}, {}, {}
    public = []
    paged = []
    for rec in records:
        level = rec.pop("_level")
        if level == "unverified":
            out = {**rec, "level": level, "url": None, "markdown": None}
            public.append(out)
            write(DATA_OUT / "contests" / f"{rec['id']}.json", json.dumps(out, ensure_ascii=False, indent=2) + "\n")
            continue
        paged.append(rec)
        state, d = contest_state(rec)
        if state != "open":
            archive.setdefault(d[0][:7], []).append(rec)
        else:
            months.setdefault(d[0][:7], []).append(rec)
            for c in rec["categories"]:
                subjects.setdefault(c, []).append(rec)
        out = {**rec, "level": level, "url": f"{SITE}/contests/{rec['id']}/", "markdown": f"{SITE}/contests/{rec['id']}.md"}
        public.append(out)
        write(DATA_OUT / "contests" / f"{rec['id']}.json", json.dumps(out, ensure_ascii=False, indent=2) + "\n")
    subjects = {name: subjects[name] for name in SUBJECT_SLUGS if name in subjects}
    shared = shared_titles(paged)
    for rec in paged:
        write(DOCS / "contests" / f"{rec['id']}.md", contest_page(rec, set(subjects), shared))

    for m, items in months.items():
        name = f"{m[:4]} 年 {int(m[5:])} 月"
        write(DOCS / "deadlines" / f"{m}.md",
              index_page(f"{name}截止的比賽", name, f"{name}截止的比賽 " + first_last(items, "最早"),
                         f"資料更新至 {last_checked(items)}", items))
    for m, items in archive.items():
        name = f"{m[:4]} 年 {int(m[5:])} 月"
        write(DOCS / "archive" / f"{m}.md",
              index_page(f"{name}截止的比賽（封存）", f"{name}截止", archive_answer(name, items),
                         f"資料更新至 {last_checked(items)}", items, ARCHIVE_CAVEAT))
    for name, items in subjects.items():
        write(DOCS / "subjects" / f"{SUBJECT_SLUGS[name]}.md",
              index_page(f"類別：{name}", name, f"{name}類的比賽 " + first_last(items, "最早"),
                         f"資料更新至 {last_checked(items)}", items))
    write(DOCS / "index.md", home_page(paged, months, subjects, archive))
    write(DATA_OUT / "contests.json", json.dumps(
        {"site": SITE, "generated": TODAY, "timezone": "Asia/Taipei", "count": len(public), "contests": public},
        ensure_ascii=False, indent=2) + "\n")

    written = {f"{folder}/{p.stem}" for folder in PAGE_DIRS for p in (DOCS / folder).glob("*.md")}
    moved = update_moved(before, written)

    print(f"{len(paged)} contest pages ({len(records) - len(paged)} records without a page), {len(months)} deadline pages, "
          f"{len(subjects)} subject pages, {len(archive)} archive pages written; {len(moved)} old addresses kept")
    for name, errors in rejected:
        print(f"left out: {name}: {errors[0]}", file=sys.stderr)
    sys.exit(1 if rejected else 0)


if __name__ == "__main__":
    main()
