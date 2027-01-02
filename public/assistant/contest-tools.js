// The contest catalogue's read-only look-ups, used by the page, the assistant and the bridge.
// Facts come only from the site's own /index.json (the deadline) and /data/contests.json.
// The deadline is the one the site computed (pipeline/validate.py); it is not worked out again here.

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const DEADLINE_KINDS = new Set(["registration_deadline", "submission_deadline"]);

/** Counties and cities, as the records write them. */
export const REGIONS = [
  "臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市", "基隆市", "新竹市", "新竹縣", "苗栗縣", "彰化縣",
  "南投縣", "雲林縣", "嘉義市", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣", "臺東縣", "澎湖縣", "金門縣", "連江縣",
];
export const LEVELS = ["高中", "高職", "五專", "國中", "國小", "大專", "社會人士"];
export const CATEGORIES = [
  "資訊與 AI", "工程與製造", "自然科學", "數學", "語文與寫作", "外語", "社會人文", "美術", "設計", "影音", "音樂",
  "表演藝術", "商管與行銷", "創業與企劃", "農業與環境", "餐旅", "技藝與技能", "醫護與照顧", "體育", "其他",
];

/** Now in Taiwan time. */
export function taiwanNow(now = new Date()) {
  const part = (options) => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Taipei", hourCycle: "h23", ...options }).format(now);
  return {
    date: part({ year: "numeric", month: "2-digit", day: "2-digit" }),
    time: part({ hour: "2-digit", minute: "2-digit" }),
    weekday: new Intl.DateTimeFormat("zh-TW", { timeZone: "Asia/Taipei", weekday: "long" }).format(now),
  };
}

/** A date with its weekday, so that a reader does not have to work it out. */
export function withWeekday(date) {
  if (!date || !DAY.test(date)) return date;
  const day = new Intl.DateTimeFormat("zh-TW", { timeZone: "UTC", weekday: "short" }).format(new Date(`${date}T00:00:00Z`));
  return `${date}（${day}）`;
}

/** The last day of a period that the visitor named, so that no one has to work it out. */
export const PERIODS = ["today", "this_week", "this_month", "next_month"];
export function periodEnd(period, date) {
  const [year, month, day] = date.split("-").map(Number);
  const end = {
    today: () => Date.UTC(year, month - 1, day),
    this_week: () => Date.UTC(year, month - 1, day + (7 - new Date(`${date}T00:00:00Z`).getUTCDay()) % 7),
    this_month: () => Date.UTC(year, month, 0),
    next_month: () => Date.UTC(year, month + 1, 0),
  }[period]();
  return new Date(end).toISOString().slice(0, 10);
}

const sameScript = (text) => text.replaceAll("台", "臺");

export class ContestTools {
  constructor(index, data, now = taiwanNow) {
    this.now = now;
    this.generated = data.generated;
    const deadlines = new Map(
      index.pages.filter((p) => p.deadline).map((p) => [p.url.replace(/\/$/, "").split("/").pop(), p.deadline]),
    );
    this.rows = data.contests.filter((c) => deadlines.has(c.id)).map((c) => {
      const deadline = deadlines.get(c.id);
      const times = new Set(c.dates.filter((d) => DEADLINE_KINDS.has(d.kind) && d.date === deadline).map((d) => d.time));
      // Two deadlines on one day can have two times. Then the page's own list of dates tells them apart.
      const [time] = times.size === 1 ? times : [null];
      return { ...c, deadline, deadlineTime: time ?? null };
    });
    this.byId = new Map(this.rows.map((c) => [c.id, c]));
  }

  state(c, now = this.now()) {
    if (c.cancelled) return "cancelled";
    if (c.deadline !== now.date) return c.deadline > now.date ? "open" : "closed";
    return c.deadlineTime && c.deadlineTime < now.time ? "closed" : "open";
  }

  /** Contests a new entrant can still register for, by deadline. */
  find({ keyword = "", category = "", level = "", region = "", dueBy = "", dueWithin = "", teamSize = 0, limit = 5 } = {}) {
    if (dueBy && (!DAY.test(dueBy) || Number.isNaN(Date.parse(dueBy)))) return { ok: false, field: "dueBy", reason: "截止日要寫成 YYYY-MM-DD。" };
    const now = this.now();
    dueBy ||= dueWithin && periodEnd(dueWithin, now.date);
    const words = sameScript(keyword).toLowerCase().split(/\s+/).filter(Boolean);
    const local = (r) => REGIONS.some((county) => r.startsWith(county));
    const hits = this.rows
      .filter((c) => this.state(c, now) === "open" && (!dueBy || c.deadline <= dueBy))
      .filter((c) => !category || c.categories.includes(category))
      .filter((c) => !level || c.eligibility.levels.includes(level))
      // A contest whose documents give no team size stays in the list, with null.
      .filter(({ eligibility: { team_min: min, team_max: max } }) => !teamSize || ((min ?? 1) <= teamSize && teamSize <= (max ?? Infinity)))
      .filter((c) => !region || c.eligibility.regions.map(sameScript)
        // An area that is no county ("第二區") stays in the list; its own words are shown.
        .some((r) => r === "全國" || r.startsWith(region) || !local(r)))
      .filter((c) => {
        const text = sameScript([c.title, c.summary, ...c.categories, ...c.organizers.map((o) => o.name)].join(" ")).toLowerCase();
        return words.every((w) => text.includes(w));
      })
      .sort((a, b) => a.deadline.localeCompare(b.deadline) || a.id.localeCompare(b.id));
    return {
      ok: true, now, dataUpdated: this.generated, dueBy: dueBy || undefined, total: hits.length,
      contests: hits.slice(0, limit).map((c) => ({
        id: c.id, title: c.title, deadline: withWeekday(c.deadline), deadlineTime: c.deadlineTime,
        closesToday: c.deadline === now.date, levels: c.eligibility.levels, regions: c.eligibility.regions,
        teamMin: c.eligibility.team_min, teamMax: c.eligibility.team_max, aiPolicy: c.ai_policy.value,
        needsSchoolNomination: c.eligibility.nomination === "school", summary: c.summary, url: c.url,
      })),
    };
  }

  /** One contest: who may enter, dates, what to hand in, AI rules; with the organizer's own sentences. */
  details({ id }) {
    const c = this.byId.get(id);
    if (!c) return { ok: false, field: "id", reason: "目錄裡沒有這項比賽，請先搜尋。" };
    const now = this.now();
    const quotes = (part) => (part.evidence ?? []).filter((e) => e.quote).map((e) => ({ quote: e.quote, source: e.url }));
    return {
      ok: true, now, dataUpdated: this.generated, id: c.id, title: c.title, url: c.url, state: this.state(c, now),
      deadline: withWeekday(c.deadline), deadlineTime: c.deadlineTime, closesToday: c.deadline === now.date,
      dates: c.dates.map((d) => ({ label: d.label, date: withWeekday(d.date), time: d.time, original: d.date ? undefined : d.original, quotes: quotes(d).slice(0, 1) })),
      eligibility: {
        levels: c.eligibility.levels, regions: c.eligibility.regions, nomination: c.eligibility.nomination,
        teamMin: c.eligibility.team_min, teamMax: c.eligibility.team_max, quotes: quotes(c.eligibility).slice(0, 6),
      },
      deliverables: c.deliverables, fee: { value: c.fee.value, amount: c.fee.amount },
      aiPolicy: { value: c.ai_policy.value, quotes: quotes(c.ai_policy).slice(0, 3) },
      official: c.links.official, lastVerified: c.verification.last_verified,
    };
  }

  /** What to hand in, one line each. With more than one stage each line names its own, because a later stage is not due by the deadline above it. */
  toHandIn(deliverables) {
    const stages = new Set(deliverables.map((x) => x.stage));
    if (stages.size < 2) return deliverables.map((x) => `要交：${x.what}`);
    return ["各階段要交：", ...deliverables.map((x) => `・${x.stage}：${x.what}`)];
  }

  /** A notice a teacher can pass on to students. It is text only; nothing is sent. */
  studentMessage({ id }) {
    const c = this.byId.get(id);
    if (!c) return { ok: false, field: "id", reason: "目錄裡沒有這項比賽，請先搜尋。" };
    const state = this.state(c);
    if (state !== "open") return { ok: false, field: "id", reason: state === "cancelled" ? "這項比賽已停辦。" : "這項比賽已截止。" };
    const { team_min: min, team_max: max, levels, regions, nomination } = c.eligibility;
    const team = max === 1 ? "個人參加" : min && max ? (min === max ? `每組 ${max} 人` : `每組 ${min} 到 ${max} 人`) : "";
    return {
      ok: true, id, title: c.title,
      text: [
        c.title,
        `截止：${withWeekday(c.deadline)}${c.deadlineTime ? ` ${c.deadlineTime}` : ""}`,
        `對象：${levels.join("、")}${regions.includes("全國") ? "" : `（${regions.join("、")}）`}${team ? `，${team}` : ""}`,
        ...(nomination === "school" ? ["須由學校推薦或統一報名"] : []),
        ...this.toHandIn(c.deliverables),
        `說明：${c.url}`,
        "報名前請再看一次主辦單位的簡章。",
      ].join("\n"),
    };
  }
}
