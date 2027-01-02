// The page's own search and notice. The assistant calls the same functions as the form.
import { ContestData } from "./contest-data.js";
import { CATEGORIES, LEVELS, REGIONS } from "./contest-tools.js";

const PAGE_SIZE = 20;
// What the assistant gets back of a list it put on the page.
const ANSWER_SIZE = 5;
const FIELDS = ["keyword", "category", "level", "region", "dueBy"];

class ContestPage {
  constructor() {
    this.form = document.querySelector("#search");
    this.inputs = Object.fromEntries(FIELDS.map((name) => [name, document.querySelector(`#f-${name}`)]));
    this.count = document.querySelector("#count");
    this.list = document.querySelector("#results");
    this.more = document.querySelector("#more");
    this.notice = document.querySelector("#notice");
    this.noticeTitle = document.querySelector("#notice-title");
    this.noticeText = document.querySelector("#notice-text");
    this.copied = document.querySelector("#copied");
    for (const [name, values] of [["category", CATEGORIES], ["level", LEVELS], ["region", REGIONS]]) {
      this.inputs[name].append(...values.map((value) => new Option(value, value)));
    }
    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      void this.searchFromForm();
    });
    for (const name of ["category", "level", "region", "dueBy"]) {
      this.inputs[name].addEventListener("change", () => void this.searchFromForm());
    }
    this.more.addEventListener("click", () => void this.showMore());
    document.querySelector("#copy").addEventListener("click", () => void this.copy());
  }

  /** Show matching contests on the page and put the same conditions in the form. */
  async show(filters) {
    const result = (await ContestData.load()).find({ ...filters, limit: PAGE_SIZE });
    if (!result.ok) return result;
    this.filters = { ...filters, dueBy: result.dueBy ?? "" };
    for (const name of FIELDS) this.inputs[name].value = this.filters[name] ?? "";
    this.count.textContent = result.total ? `${result.total} 項還能報名` : "沒有符合的比賽";
    this.render(result);
    return { ...result, contests: result.contests.slice(0, ANSWER_SIZE) };
  }

  render({ total, contests }) {
    this.list.replaceChildren(...contests.map((c) => this.row(c)));
    this.more.hidden = contests.length >= total;
  }

  /** Lengthen the list, and move focus to the first contest it adds. */
  async showMore() {
    const before = this.list.children.length;
    this.render((await ContestData.load()).find({ ...this.filters, limit: before + PAGE_SIZE }));
    this.list.children[before]?.querySelector("a")?.focus();
  }

  row(c) {
    const item = document.createElement("li");
    const date = document.createElement("span");
    date.className = "due";
    date.textContent = c.deadlineTime ? `${c.deadline} ${c.deadlineTime}` : c.deadline;
    const link = document.createElement("a");
    link.href = c.url;
    link.textContent = c.title;
    const summary = document.createElement("p");
    summary.textContent = c.summary;
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = "轉給學生";
    button.setAttribute("aria-label", `轉給學生：${c.title}`);
    button.addEventListener("click", async () => {
      await this.showNotice({ id: c.id });
      this.noticeTitle.focus();
    });
    item.append(date, link, summary, button);
    return item;
  }

  /** Show the notice for one contest, ready to copy. */
  async showNotice({ id }) {
    const message = (await ContestData.load()).studentMessage({ id });
    if (!message.ok) return message;
    this.noticeText.textContent = message.text;
    this.copied.textContent = "";
    this.notice.hidden = false;
    return message;
  }

  async searchFromForm() {
    try {
      const filters = Object.fromEntries(FIELDS.map((name) => [name, this.inputs[name].value.trim()]));
      const result = await this.show(filters);
      if (!result.ok) this.count.textContent = result.reason;
    } catch (error) {
      console.error(error);
      this.count.textContent = "比賽資料讀取失敗，請重新整理。";
    }
  }

  async copy() {
    try {
      await navigator.clipboard.writeText(this.noticeText.textContent);
      this.copied.textContent = "已複製";
    } catch {
      this.copied.textContent = "無法複製，請選取文字。";
    }
  }
}

export class App {
  static page = new ContestPage();
}

// In the browser, start with every open contest.
if (typeof window !== "undefined") void App.page.searchFromForm();
